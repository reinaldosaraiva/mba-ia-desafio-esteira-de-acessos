"""A API da esteira: as quatro rotas do contrato, em `http://localhost:8000`.

Cada chamada devolve quando o pedido conclui ou quando ele para esperando a
resposta de uma pessoa. O Runner do ADK roda numa tarefa protegida: se quem
chamou fecha a conexão no meio, o provisionamento continua, porque interromper
uma escrita no meio deixa o pedido pela metade.

A sessão do ADK é a única fonte sobre o pedido: quem chama pergunta, e a
resposta é montada a partir dela. Não há nada só em memória para perder num
reinício.

Sobe com `uv run nimbus-api`.
"""

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import partial
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from google.adk.apps.app import App
from google.adk.runners import Runner
from google.adk.sessions.base_session_service import BaseSessionService
from google.adk.sessions.database_session_service import DatabaseSessionService
from google.adk.sessions.session import Session
from google.genai import types
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .agente import NOME_DO_AGENTE
from .configuracao import Configuracao, carregar
from .diretorio import Diretorio
from .estado import DecisaoDoGestor
from .fluxo import Servicos, montar_fluxo
from .pedido import (
    APROVACAO,
    NOME_DA_SOLICITACAO,
    ItemDaTrilha,
    pendencias_de,
    visao_de,
)
from .politica import Politica
from .provisionamento import Sistemas
from .trilha import PluginTrilha, Trilha

logger = logging.getLogger("esteira")

NOME_DO_APP = "esteira"
USUARIO = "rh"
HOST = "127.0.0.1"
PORTA = 8000
# O texto do RH vai para o modelo, para a sessão e para a trilha. Um teto
# comum ao pedido e à resposta evita que um corpo gigante vire memória e disco.
TAMANHO_MAXIMO_DO_TEXTO = 4000


class PedidoDoRH(BaseModel):
    """Corpo de `POST /pedidos`."""

    texto: str = Field(min_length=3, max_length=TAMANHO_MAXIMO_DO_TEXTO)


class RespostaDoRH(BaseModel):
    """Corpo de `POST /pedidos/{pedido_id}/respostas`."""

    pendencia_id: str = Field(min_length=1)
    resposta: dict[str, Any]


class RespostaDeTexto(BaseModel):
    """Forma da resposta a uma pendência de dado faltante."""

    model_config = ConfigDict(extra="forbid")

    texto: str = Field(min_length=1, max_length=TAMANHO_MAXIMO_DO_TEXTO)


def criar_servico_de_sessoes(configuracao: Configuracao) -> BaseSessionService:
    """Sessões em arquivo SQLite, para o pedido sobreviver ao reinício da API."""
    configuracao.caminho_sessoes.parent.mkdir(parents=True, exist_ok=True)
    url = f"sqlite+aiosqlite:///{configuracao.caminho_sessoes}"
    return DatabaseSessionService(db_url=url)


@asynccontextmanager
async def abrir_servicos(
    configuracao: Configuracao, trilha: Trilha, pedido_id: str
) -> AsyncIterator[Servicos]:
    """Abre a sessão MCP do diretório e o cliente HTTP dos sistemas pelo tempo de uma execução."""
    registro = partial(trilha.registrar, pedido_id)
    async with (
        Diretorio(configuracao.url_diretorio) as diretorio,
        Sistemas(
            configuracao.url_sistemas,
            registro=registro,
            tentativas_max=configuracao.tentativas_max,
            tentativas_max_desligamento=configuracao.tentativas_max_desligamento,
            timeout=configuracao.timeout_por_tentativa,
        ) as sistemas,
    ):
        yield Servicos(
            diretorio=diretorio,
            sistemas=sistemas,
            trilha=trilha,
            politica=Politica.carregar(configuracao.caminho_politica),
            configuracao=configuracao,
        )


async def dirigir(
    configuracao: Configuracao,
    sessoes: BaseSessionService,
    trilha: Trilha,
    pedido_id: str,
    mensagem: types.Content,
) -> None:
    """Roda o grafo uma vez. Erro vira trilha e situação `falhou`, nunca exceção para a rota."""
    try:
        async with abrir_servicos(configuracao, trilha, pedido_id) as servicos:
            app_adk = App(
                name=NOME_DO_APP,
                root_agent=montar_fluxo(servicos),
                plugins=[PluginTrilha("trilha", trilha, NOME_DO_AGENTE)],
            )
            corredor = Runner(app=app_adk, session_service=sessoes)
            async for _evento in corredor.run_async(
                user_id=USUARIO, session_id=pedido_id, new_message=mensagem
            ):
                pass
    except Exception as erro:
        logger.exception("o pedido %s falhou", pedido_id)
        await trilha.registrar(pedido_id, "falha", {"erro": f"{type(erro).__name__}: {erro}"})


async def executar(
    configuracao: Configuracao,
    sessoes: BaseSessionService,
    trilha: Trilha,
    pedido_id: str,
    mensagem: types.Content,
) -> None:
    """Dirige o grafo em uma tarefa que sobrevive ao fechamento da conexão de quem chamou."""
    tarefa = asyncio.create_task(dirigir(configuracao, sessoes, trilha, pedido_id, mensagem))
    try:
        await asyncio.shield(tarefa)
    except asyncio.CancelledError:
        logger.warning(
            "quem chamou o pedido %s fechou a conexão; a execução segue até o fim", pedido_id
        )
        raise


async def sessao_da(sessoes: BaseSessionService, pedido_id: str) -> Session:
    """A sessão do pedido ou 404. Rota com `{pedido_id}` responde 404 quando o pedido não existe."""
    sessao = await sessoes.get_session(app_name=NOME_DO_APP, user_id=USUARIO, session_id=pedido_id)
    if sessao is None:
        raise HTTPException(status_code=404, detail="pedido não encontrado")
    return sessao


def resposta_de_entrada(pendencia_id: str, resposta: dict[str, Any]) -> types.Part:
    """A resposta na forma com que o ADK espera de volta um pedido de entrada.

    É a resposta de função que corresponde à chamada `adk_request_input` que o
    nó fez ao pedir a resposta; é por esse id que o Runner acha a invocação
    que ficou esperando e retoma dela.
    """
    return types.Part(
        function_response=types.FunctionResponse(
            id=pendencia_id, name=NOME_DA_SOLICITACAO, response=resposta
        )
    )


def _validar_resposta(tipo: str, resposta: dict[str, Any]) -> dict[str, Any]:
    """Confere a forma da resposta conforme o tipo da pendência. Fora da forma é 422."""
    modelo = DecisaoDoGestor if tipo == APROVACAO else RespostaDeTexto
    try:
        return modelo.model_validate(resposta).model_dump()
    except ValidationError as erro:
        raise HTTPException(status_code=422, detail=erro.errors(include_url=False)) from erro


def criar_app(configuracao: Configuracao | None = None) -> FastAPI:
    """A aplicação. `configuracao` existe para o teste injetar uma configuração própria."""
    config = configuracao or carregar()

    @asynccontextmanager
    async def vida(app: FastAPI) -> AsyncIterator[None]:
        app.state.configuracao = config
        app.state.trilha = Trilha(config.diretorio_trilha)
        app.state.sessoes = criar_servico_de_sessoes(config)
        yield
        await app.state.sessoes.close()

    app = FastAPI(
        title="Esteira de acessos da Nimbus",
        description="Pedido em texto livre do RH vira exatamente os acessos previstos na política.",
        lifespan=vida,
    )

    @app.post("/pedidos", status_code=201)
    async def abrir_pedido(corpo: PedidoDoRH, request: Request) -> Any:
        """Abre um pedido de admissão ou de desligamento e roda até concluir ou esperar resposta."""
        pedido_id = uuid.uuid4().hex
        sessoes: BaseSessionService = request.app.state.sessoes
        trilha: Trilha = request.app.state.trilha
        await sessoes.create_session(app_name=NOME_DO_APP, user_id=USUARIO, session_id=pedido_id)
        await trilha.registrar(pedido_id, "pedido_do_rh", {"texto": corpo.texto})
        mensagem = types.Content(role="user", parts=[types.Part(text=corpo.texto)])
        await executar(request.app.state.configuracao, sessoes, trilha, pedido_id, mensagem)
        return visao_de(pedido_id, await sessao_da(sessoes, pedido_id))

    @app.post("/pedidos/{pedido_id}/respostas")
    async def responder(pedido_id: str, corpo: RespostaDoRH, request: Request) -> Any:
        """Responde a pendência aberta do pedido e roda até concluir ou esperar de novo."""
        sessoes: BaseSessionService = request.app.state.sessoes
        trilha: Trilha = request.app.state.trilha
        sessao = await sessao_da(sessoes, pedido_id)
        aberta = next((p for p in pendencias_de(sessao) if p["id"] == corpo.pendencia_id), None)
        if aberta is None:
            return JSONResponse(
                status_code=409,
                content={"detail": "não existe pendência aberta com esse id neste pedido"},
            )
        resposta = _validar_resposta(str(aberta["payload"].get("tipo") or ""), corpo.resposta)
        mensagem = types.Content(
            role="user", parts=[resposta_de_entrada(corpo.pendencia_id, resposta)]
        )
        await executar(request.app.state.configuracao, sessoes, trilha, pedido_id, mensagem)
        return visao_de(pedido_id, await sessao_da(sessoes, pedido_id))

    @app.get("/pedidos/{pedido_id}")
    async def consultar_pedido(pedido_id: str, request: Request) -> Any:
        """A situação do pedido, com a pendência aberta e os acessos até agora."""
        sessao = await sessao_da(request.app.state.sessoes, pedido_id)
        return visao_de(pedido_id, sessao)

    @app.get("/pedidos/{pedido_id}/trilha")
    async def consultar_trilha(pedido_id: str, request: Request) -> list[ItemDaTrilha]:
        """Os eventos do pedido, em ordem: o que se passou e com que resultado."""
        await sessao_da(request.app.state.sessoes, pedido_id)
        eventos = request.app.state.trilha.ler(pedido_id)
        return [ItemDaTrilha(**evento) for evento in eventos]

    return app


app = criar_app()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    # O ADK avisa, em nível informativo, coisas esperadas como a ausência de
    # contagem de tokens no modelo falso. O que importa dele vem em aviso.
    logging.getLogger("google_adk").setLevel(logging.WARNING)
    uvicorn.run("esteira.api:app", host=HOST, port=PORTA)
