"""Spike da mecânica do ADK 2: ramos paralelos, RequestInput, retomada e persistência.

Não é código da solução. Serve para confirmar, em cada versão do ADK, que:

1. um nó que espera resposta humana pausa só o próprio ramo;
2. na retomada, os nós irmãos já concluídos não executam de novo;
3. a pendência sobrevive a um reinício do processo (sessão em arquivo);
4. um ciclo de pergunta e resposta funciona (dado faltante, dado inválido);
5. o plugin enxerga (ou não) a saída do agente.

Cada invocação do script simula um processo da API em execução
(abrir, responder ou consultar):

  SPIKE_MODO=abrir     SPIKE_SAIDA='{...}'     spike_fluxo.py "texto do RH"
  SPIKE_MODO=responder SPIKE_RESPOSTA='{...}'  spike_fluxo.py <sessao>
  SPIKE_MODO=consultar                         spike_fluxo.py <sessao>
"""

import asyncio
import json
import os
import sys
import uuid
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

from google.genai import types
from pydantic import BaseModel

from google.adk.agents.context import Context
from google.adk.agents.llm_agent import LlmAgent
from google.adk.agents.readonly_context import ReadonlyContext
from google.adk.apps.app import App
from google.adk.events.event import Event
from google.adk.events.request_input import RequestInput
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_response import LlmResponse
from google.adk.plugins.base_plugin import BasePlugin
from google.adk.runners import Runner
from google.adk.sessions.base_session_service import BaseSessionService
from google.adk.workflow import Edge, JoinNode, RetryConfig, START, Workflow, node
from google.adk.workflow.utils._workflow_hitl_utils import (
  REQUEST_INPUT_FUNCTION_CALL_NAME,
  create_request_input_response,
)

RAIZ = Path(os.environ["SPIKE_DIR"])
RAIZ.mkdir(parents=True, exist_ok=True)
REGISTRO = RAIZ / "registro.jsonl"
TRILHA = RAIZ / "trilha.jsonl"
APP = "esteira"
USER = "rh"

ACESSOS = {
    "risco": {"github": ["risco"], "chat": ["risco"], "nuvem": ["leitura-basica", "risco-leitura"]},
    "plataforma": {
        "github": ["plataforma", "infraestrutura"],
        "chat": ["plataforma"],
        "nuvem": ["infra-leitura", "deploy-homolog"],
    },
}
SENSIVEIS = {"github": ["infraestrutura"], "nuvem": ["deploy-producao"]}
TODOS_CANais = ["geral", "avisos"]


class PedidoBruto(BaseModel):
  tipo: str | None = None
  pessoa: str | None = None
  time: str | None = None
  cargo: str | None = None
  nivel: str | None = None


class Decisao(BaseModel):
  aprovado: bool


CHAMADAS: list[int] = []


class ModeloFalso(BaseLlm):
  """Devolve sempre a mesma saída, sem rede. Substitui o Gemini só no spike."""

  model: str = "modelo-falso"

  async def generate_content_async(self, llm_request, stream: bool = False) -> AsyncGenerator[LlmResponse, None]:
    CHAMADAS.append(os.getpid())
    entrada = "".join(
        p.text or "" for c in (llm_request.contents or []) for p in (c.parts or [])
    )
    with (RAIZ / "modelo.jsonl").open("a", encoding="utf-8") as arquivo:
        arquivo.write(json.dumps({"pid": os.getpid(), "entrada": entrada}, ensure_ascii=False) + "\n")
    yield LlmResponse(
        content=types.Content(role="model", parts=[types.Part(text=os.environ.get("SPIKE_SAIDA", "{}"))])
    )


# ---------------------------------------------------------------- registro simulado


def ler_registros() -> list[dict[str, Any]]:
    if not REGISTRO.exists():
        return []
    return [json.loads(linha) for linha in REGISTRO.read_text(encoding="utf-8").splitlines() if linha]


def gravar_registros(registros: list[dict[str, Any]]) -> None:
    REGISTRO.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in registros), encoding="utf-8")


def trilha(tipo: str, **detalhe: Any) -> None:
    with TRILHA.open("a", encoding="utf-8") as arquivo:
        arquivo.write(json.dumps({"tipo": tipo, "pid": os.getpid(), **detalhe}, ensure_ascii=False) + "\n")


async def garantir(chave: str) -> str:
    """Lê antes de escrever: só escreve se o registro ainda não existe."""
    await asyncio.sleep(0.05)
    if any(r["chave"] == chave for r in ler_registros()):
        return "ja_existia"
    await asyncio.sleep(0.3)  # simula a escrita lenta
    registros = ler_registros()
    registros.append({"chave": chave, "pid": os.getpid()})
    gravar_registros(registros)
    return "criado"


async def revogar(chave: str) -> str:
    await asyncio.sleep(0.05)
    registros = ler_registros()
    if not any(r["chave"] == chave for r in registros):
        return "nao_encontrado"
    await asyncio.sleep(0.3)
    gravar_registros([r for r in registros if r["chave"] != chave])
    return "removido"


class TrilhaPlugin(BasePlugin):
  def __init__(self) -> None:
    super().__init__(name="trilha")

  async def on_event_callback(self, *, invocation_context, event: Event):
    if event.partial:
      return None
    chamadas = event.get_function_calls() or []
    tipo = "evento"
    if any(fc.name == REQUEST_INPUT_FUNCTION_CALL_NAME for fc in chamadas):
      tipo = "pergunta"
    elif event.author == "user" and event.get_function_responses():
      tipo = "resposta"
    elif event.node_info.message_as_output:
      tipo = "saida_do_agente"
    texto = None
    if event.content and event.content.parts and event.content.parts[0].text:
      texto = event.content.parts[0].text
    trilha(tipo, autor=event.author, no=event.node_info.path, output=event.output, texto=texto, sessao=invocation_context.session.id)
    return None

  async def on_user_message_callback(self, *, invocation_context, user_message):
    respostas = [
        {"id": p.function_response.id, "resposta": p.function_response.response}
        for p in (user_message.parts or [])
        if p.function_response
    ]
    if respostas:
      trilha("resposta", respostas=respostas, sessao=invocation_context.session.id)
    return None


# ---------------------------------------------------------------- nós


@node
async def catalogo(ctx: Context) -> dict[str, Any]:
    ctx.state["times"] = ["risco", "plataforma"]
    return {"times": ctx.state["times"]}


def instrucao(ctx: ReadonlyContext) -> str:
    return f"Times conhecidos: {ctx.state.get('times')}. Devolva JSON conforme o esquema."


leitor = node(
    LlmAgent(
        name="leitor",
        model=ModeloFalso(),
        instruction=instrucao,
        output_schema=PedidoBruto,
        output_key="pedido_bruto",
    ),
    retry_config=RetryConfig(max_attempts=2, initial_delay=0.1, max_delay=0.2),
)


def problemas_do(pedido: dict[str, Any]) -> list[tuple[str, str]]:
    problemas = []
    if pedido.get("tipo") not in ("admissao", "desligamento"):
        problemas.append(("tipo", "Isso é uma admissão ou um desligamento?"))
    if not pedido.get("pessoa") or len(pedido["pessoa"].split()) < 2:
        problemas.append(("pessoa", "Qual é o nome completo da pessoa?"))
    if pedido.get("tipo") == "admissao":
        if pedido.get("time") not in ACESSOS:
            problemas.append(("time", f"Qual é o time de {pedido.get('pessoa')}?"))
        if pedido.get("nivel") not in ("junior", "pleno", "senior"):
            problemas.append(("nivel", "Qual é o nível (júnior, pleno ou sênior)?"))
    return problemas


@node(rerun_on_resume=True)
async def completar(ctx: Context, node_input) -> AsyncGenerator[Any, None]:
    pedido = dict(ctx.state.get("pedido_bruto") or {})
    perguntas = [dict(p) for p in ctx.state.get("perguntas") or []]
    for pergunta in perguntas:
        if pergunta["resposta"] is None and pergunta["id"] in ctx.resume_inputs:
            pergunta["resposta"] = ctx.resume_inputs[pergunta["id"]]["texto"]
            pedido[pergunta["campo"]] = pergunta["resposta"]
    ctx.state["pedido"] = pedido
    problemas = problemas_do(pedido)
    if not problemas:
        ctx.state["perguntas"] = perguntas
        yield {"ok": True, "perguntas": len(perguntas)}
        return
    campo, mensagem = problemas[0]
    pendente = next((p for p in perguntas if p["resposta"] is None), None)
    if pendente is None:
        pendente = {"id": uuid.uuid4().hex, "campo": campo, "mensagem": mensagem, "resposta": None}
        perguntas.append(pendente)
        ctx.state["perguntas"] = perguntas
    yield RequestInput(interrupt_id=pendente["id"], message=pendente["mensagem"], payload={"campo": campo})


@node
def calcular(ctx: Context) -> dict[str, Any]:
    pedido = ctx.state["pedido"]
    ctx.route = pedido["tipo"]
    if pedido["tipo"] == "desligamento":
        ctx.state["alvos"] = {
            "email": ["conta"],
            "github": sorted(ACESSOS),
            "chat": sorted({c for a in ACESSOS.values() for c in a["chat"]} | set(TODOS_CANais)),
            "nuvem": ["*"],
        }
    else:
        base = ACESSOS[pedido["time"]]
        ctx.state["acessos"] = {
            "normais": {"email": ["conta"], **{s: [a for a in base.get(s, []) if a not in SENSIVEIS.get(s, [])] for s in ("github", "chat", "nuvem")}},
            "sensiveis": {"email": [], **{s: [a for a in base.get(s, []) if a in SENSIVEIS.get(s, [])] for s in ("github", "chat", "nuvem")}},
        }
    return {"tipo": pedido["tipo"]}


def aprovado(ctx: Context) -> bool:
    return bool((ctx.state.get("aprovacao") or {}).get("resposta", {}).get("aprovado"))


def alvos_do(ctx: Context, sistema: str, sensivel: bool) -> list[str]:
    if ctx.state["pedido"]["tipo"] == "desligamento":
        return [] if sensivel else ctx.state["alvos"][sistema]
    if sensivel and not aprovado(ctx):
        return []
    return ctx.state["acessos"]["sensiveis" if sensivel else "normais"][sistema]


def fabricar_provedor(sistema: str, sensivel: bool = False):
    nome = f"prover_{sistema}" + ("_sensivel" if sensivel else "")

    async def prover(ctx: Context) -> dict[str, Any]:
        trilha("no_executado", no=nome, sessao=ctx.session.id)
        resultados = {}
        for item in alvos_do(ctx, sistema, sensivel):
            if ctx.state["pedido"]["tipo"] == "desligamento":
                resultados[item] = await revogar(f"{sistema}:{item}")
            else:
                resultados[item] = await garantir(f"{sistema}:{item}")
            trilha("chamada", chave=f"{sistema}:{item}", efeito=resultados[item], sessao=ctx.session.id)
        return {nome: resultados}

    return node(prover, name=nome)


@node(rerun_on_resume=True)
async def aprovacao(ctx: Context) -> AsyncGenerator[Any, None]:
    sensiveis = ctx.state["acessos"]["sensiveis"]
    if not any(sensiveis.values()):
        ctx.route = "sem_sensiveis"
        yield {"decisao": None}
        return
    pergunta = ctx.state.get("aprovacao")
    if pergunta is None:
        pergunta = {"id": uuid.uuid4().hex, "acessos": sensiveis, "gestor": "Sofia Arantes", "resposta": None}
        ctx.state["aprovacao"] = pergunta
        yield RequestInput(
            interrupt_id=pergunta["id"],
            message="Aprovar os acessos sensíveis?",
            payload={"tipo": "aprovacao"},
            response_schema=Decisao,
        )
        return
    resposta = ctx.resume_inputs.get(pergunta["id"])
    if resposta is None:
        yield RequestInput(interrupt_id=pergunta["id"], message="Aprovar os acessos sensíveis?", payload={"tipo": "aprovacao"})
        return
    ctx.state["aprovacao"] = {**pergunta, "resposta": resposta}
    ctx.route = "aprovado" if resposta["aprovado"] else "recusado"


normais = {s: fabricar_provedor(s) for s in ("email", "github", "chat", "nuvem")}
sensiveis = {s: fabricar_provedor(s, sensivel=True) for s in ("github", "nuvem")}
ramo_admissao = (normais["email"], normais["github"], normais["chat"], normais["nuvem"], aprovacao)
ramo_desligamento = tuple(normais.values()) + tuple(sensiveis.values())
todos_os_provedores = list(normais.values()) + list(sensiveis.values())
aprovacao_vem_depois = (aprovacao, tuple(sensiveis.values()))

juncao = JoinNode(name="juncao")


@node
def concluir(ctx: Context, node_input) -> dict[str, Any]:
    ctx.state["situacao"] = "concluido"
    return {"situacao": "concluido", "chegaram": sorted(node_input)}


fluxo = Workflow(
    name="esteira",
    edges=[
        (START, catalogo, leitor, completar, calcular),
        (calcular, tuple(normais.values())),
        Edge(from_node=calcular, to_node=aprovacao, route="admissao"),
        *(Edge(from_node=calcular, to_node=n, route="desligamento") for n in sensiveis.values()),
        aprovacao_vem_depois,
        (todos_os_provedores, juncao, concluir),
    ],
)


# ---------------------------------------------------------------- "API"


async def fazer_runner() -> tuple[Runner, BaseSessionService]:
    tipo = os.environ.get("SPIKE_SESSOES", "DatabaseSessionService")
    if tipo == "DatabaseSessionService":
        from google.adk.sessions.database_session_service import DatabaseSessionService

        servico: BaseSessionService = DatabaseSessionService(db_url=f"sqlite+aiosqlite:///{RAIZ / 'sessoes.db'}")
    elif tipo == "SQLiteSessionService":
        import google.adk.sessions.sqlite_session_service as modulo_sqlite

        classe = getattr(modulo_sqlite, "SqliteSessionService", None) or getattr(modulo_sqlite, "SQLiteSessionService")
        servico = classe(db_path=str(RAIZ / "sessoes.db"))
    else:
        from google.adk.sessions.in_memory_session_service import InMemorySessionService

        servico = InMemorySessionService()
    app = App(name=APP, root_agent=fluxo, plugins=[TrilhaPlugin()])
    return Runner(app=app, session_service=servico), servico


def pendencias_de(sessao) -> list[dict[str, Any]]:
    respondidos = {
        parte.function_response.id
        for evento in sessao.events
        if evento.content and evento.content.parts
        for parte in evento.content.parts
        if parte.function_response and parte.function_response.id
    }
    pendentes = []
    for evento in sessao.events:
        for fc in evento.get_function_calls() or []:
            if fc.name == REQUEST_INPUT_FUNCTION_CALL_NAME and fc.id not in respondidos:
                pendentes.append({"id": fc.id, "mensagem": fc.args.get("message"), "payload": fc.args.get("payload")})
    return pendentes


async def consultar(servico: BaseSessionService, sessao_id: str) -> dict[str, Any]:
    sessao = await servico.get_session(app_name=APP, user_id=USER, session_id=sessao_id)
    pendentes = pendencias_de(sessao)
    situacao = sessao.state.get("situacao") or ("aguardando_resposta" if pendentes else "falhou")
    return {
        "sessao": sessao_id,
        "pid": os.getpid(),
        "situacao": situacao,
        "pendencias": pendentes,
        "pedido": sessao.state.get("pedido"),
        "aprovacao": sessao.state.get("aprovacao"),
        "eventos": len(sessao.events),
        "chaves_no_registro": sorted(r["chave"] for r in ler_registros()),
        "chamadas_ao_modelo": len(CHAMADAS),
    }


async def main() -> None:
    modo = os.environ["SPIKE_MODO"]
    runner, servico = await fazer_runner()
    erro = None
    if modo == "abrir":
        sessao_id = uuid.uuid4().hex
        await servico.create_session(app_name=APP, user_id=USER, session_id=sessao_id)
        mensagem = types.Content(role="user", parts=[types.Part(text=sys.argv[1])])
    else:
        sessao_id = sys.argv[1]
        if modo == "consultar":
            print("RESULTADO", json.dumps(await consultar(servico, sessao_id), ensure_ascii=False))
            return
        atual = await consultar(servico, sessao_id)
        alvo = os.environ["SPIKE_PENDENCIA"]
        if not any(p["id"] == alvo for p in atual["pendencias"]):
            print("RESULTADO", json.dumps({"http": 409, **atual}, ensure_ascii=False))
            return
        mensagem = types.Content(role="user", parts=[create_request_input_response(alvo, json.loads(os.environ["SPIKE_RESPOSTA"]))])
    try:
        async for _evento in runner.run_async(user_id=USER, session_id=sessao_id, new_message=mensagem):
            pass
    except Exception as exc:  # spike: qualquer erro aparece na tela
        erro = f"{type(exc).__name__}: {exc}"
    resultado = await consultar(servico, sessao_id)
    resultado["pid"] = os.getpid()
    if erro:
        resultado["erro"] = erro
    print("RESULTADO", json.dumps(resultado, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
