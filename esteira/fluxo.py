"""O grafo da esteira: cada nó é código, menos o que lê o pedido.

START → consultar_catalogo → leitor_de_pedidos → completar_pedido → calcular_acessos

Na admissão, `calcular_acessos` abre cinco ramos ao mesmo tempo: os quatro
sistemas com os acessos que não exigem aprovação e a espera do gestor. Da
espera saem os ramos dos acessos sensíveis. No desligamento os mesmos nós dos
sistemas revogam. Tudo entra numa junção e termina em `concluir`.

Um nó que espera resposta humana (`RequestInput`) pausa só o próprio ramo: os
irmãos seguem até o fim. Por isso os acessos não sensíveis ficam prontos
enquanto o gestor ainda não respondeu. Para a junção disparar em qualquer
caminho, ela só tem como predecessores nós que sempre concluem.
"""

import re
import uuid
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from typing import Any

from google.adk.agents.context import Context
from google.adk.events.request_input import RequestInput
from google.adk.workflow import START, Edge, JoinNode, RetryConfig, Workflow, node
from google.genai import types

from .agente import NOME_DO_AGENTE, criar_agente
from .configuracao import Configuracao
from .diretorio import Catalogo, Diretorio, resolver_tipo
from .estado import DecisaoDoGestor, EstadoDaEsteira
from .pedido import CONCLUIDO, resumir_acessos
from .politica import SISTEMAS, Politica, email_de
from .provisionamento import Sistemas
from .trilha import Trilha

NOME_DO_FLUXO = "esteira"
CAMPOS_DO_PEDIDO = ("tipo", "pessoa", "time", "cargo", "nivel")
SISTEMAS_COM_SENSIVEIS = ("github", "chat", "nuvem")

ADMISSAO = "admissao"
DESLIGAMENTO = "desligamento"
SEM_SENSIVEIS = "sem_sensiveis"
APROVADO = "aprovado"
RECUSADO = "recusado"

# Erro passageiro do modelo (limite de chamadas, indisponibilidade) merece
# outra tentativa; saída fora do esquema também, porque o modelo pode acertar
# na próxima. "Uma chamada pode levar minutos", avisa o enunciado: quatro
# minutos é o teto de cada tentativa.
_TENTATIVAS_DO_AGENTE = 3
_TEMPO_POR_TENTATIVA = 240.0


_INTRODUCAO = re.compile(
    r"^(?:é\s+)?(?:d[oa]s?\s+)?(?:o\s+)?(?:time|cargo|n[ií]vel)\s+(?:d[oa]s?\s+)?",
    flags=re.IGNORECASE,
)


class PedidoInvalido(Exception):
    """O pedido pede algo que a esteira não trata, e nenhuma pergunta ao RH resolve.

    O pedido termina como falhou, com o motivo na trilha.
    """


@dataclass(frozen=True)
class Servicos:
    """O que os nós usam numa execução. A API abre e fecha em volta do Runner."""

    diretorio: Diretorio
    sistemas: Sistemas
    trilha: Trilha
    politica: Politica
    configuracao: Configuracao


def _texto_do_rh(node_input: Any) -> str:
    if isinstance(node_input, types.Content):
        return "".join(parte.text or "" for parte in node_input.parts or []).strip()
    return str(node_input or "").strip()


def _catalogo_do(ctx: Context) -> Catalogo:
    return Catalogo.do_estado(ctx.state.get("catalogo") or {})


def _texto_da_resposta(resposta: Any) -> str:
    if isinstance(resposta, dict) and isinstance(resposta.get("texto"), str):
        return resposta["texto"].strip()
    return str(resposta).strip()


def _resolver_resposta(campo: str, texto: str, catalogo: Catalogo) -> str:
    """Troca a resposta do RH pelo id do catálogo quando ela nomeia um.

    Quando não nomeia, o texto fica como veio: a conferência vai dizer que o
    dado não existe e o RH será perguntado de novo, com o valor na mensagem.
    """
    if campo == "tipo":
        return resolver_tipo(texto) or texto
    if campo == "time":
        return catalogo.time_em(texto) or texto
    if campo == "cargo":
        return catalogo.cargo_em(texto) or texto
    if campo == "nivel":
        return catalogo.nivel_em(texto) or texto
    return texto


def _nomes(opcoes: list[str]) -> str:
    return ", ".join(opcoes)


def _citavel(valor: str) -> str:
    """O que a mensagem cita de uma resposta que não foi reconhecida.

    "É do time Jurídico" vira "Jurídico": as palavras que só introduzem o
    valor saem, para a pergunta seguinte ir direto ao ponto.
    """
    return _INTRODUCAO.sub("", valor.strip(), count=1) or valor.strip()


async def _conferir(
    pedido: dict[str, str], catalogo: Catalogo, diretorio: Diretorio
) -> tuple[dict[str, Any], list[tuple[str, str]]]:
    """Confere o pedido contra o diretório, na ordem em que o RH deve responder.

    Devolve o pedido com o que deu para completar (e-mail e gestor) e os
    problemas `(campo, mensagem)`. Um problema por vez: pergunta que depende
    da resposta da anterior fica para a próxima rodada.
    """
    tipo, pessoa = pedido["tipo"], pedido["pessoa"]
    if tipo not in (ADMISSAO, DESLIGAMENTO):
        return pedido, [("tipo", "O pedido é uma admissão ou um desligamento?")]
    if len(pessoa.split()) < 2:
        return pedido, [("pessoa", "Qual é o nome completo da pessoa do pedido?")]

    if tipo == DESLIGAMENTO:
        quem_sai = await diretorio.consultar_colaborador(pessoa)
        if quem_sai is None:
            return pedido, [
                (
                    "pessoa",
                    f"Não encontrei '{pessoa}' no diretório. Qual é o nome completo ou o e-mail "
                    "de quem sai?",
                )
            ]
        return pedido | {"email": quem_sai.email}, []

    # Admissão
    ja_existe = await diretorio.consultar_colaborador(pessoa)
    if ja_existe is not None and ja_existe.situacao == "ativo":
        raise PedidoInvalido(
            f"{pessoa} já está ativo no diretório ({ja_existe.email}). "
            "Admitir quem já está ativo está fora do escopo da esteira."
        )
    completado: dict[str, Any] = pedido | {"email": email_de(pessoa)}

    time = pedido["time"]
    times = _nomes([t.nome for t in catalogo.times])
    if not time:
        return completado, [("time", f"Qual é o time de {pessoa}?")]
    if catalogo.time_por_id(time) is None:
        return completado, [
            (
                "time",
                f"Não encontrei o time '{_citavel(time)}' no diretório. Qual é o time de {pessoa}? "
                f"Times: {times}.",
            )
        ]

    cargo = pedido["cargo"]
    cargos = _nomes([c.nome for c in catalogo.cargos])
    if not cargo:
        return completado, [("cargo", f"Qual é o cargo de {pessoa}? Cargos: {cargos}.")]
    if catalogo.cargo_por_id(cargo) is None:
        return completado, [
            (
                "cargo",
                f"Não encontrei o cargo '{_citavel(cargo)}' no diretório. "
                f"Qual é o cargo de {pessoa}? Cargos: {cargos}.",
            )
        ]

    nivel = pedido["nivel"]
    niveis = _nomes(list(catalogo.niveis))
    if not nivel:
        return completado, [("nivel", f"Qual é o nível de {pessoa}? Níveis: {niveis}.")]
    if nivel not in catalogo.niveis:
        return completado, [
            (
                "nivel",
                f"Não encontrei o nível '{_citavel(nivel)}' no diretório. "
                f"Qual é o nível de {pessoa}? Níveis: {niveis}.",
            )
        ]

    do_diretorio = await diretorio.consultar_time(time)
    if do_diretorio is None:
        # O catálogo acabou de dizer que o time existe; se o diretório mudou no
        # meio, parar é mais seguro do que seguir sem gestor.
        raise PedidoInvalido(f"o time '{time}' sumiu do diretório no meio do pedido")
    return completado | {
        "gestor": {"nome": do_diretorio.gestor_nome, "email": do_diretorio.gestor_email}
    }, []


def _listar_sensiveis(sensiveis: dict[str, list[str]]) -> list[str]:
    """Os acessos sensíveis em forma de texto, um por linha: "github: infraestrutura"."""
    return [f"{sistema}: {item}" for sistema, itens in sensiveis.items() for item in itens]


def _aprovado(ctx: Context) -> bool:
    resposta = (ctx.state.get("aprovacao") or {}).get("resposta") or {}
    return bool(resposta.get("aprovado"))


def montar_fluxo(servicos: Servicos) -> Workflow:
    """Monta o grafo com os serviços desta execução já ligados aos nós.

    O grafo é montado a cada execução porque os serviços (a sessão MCP e o
    cliente HTTP) vivem só durante ela. Os nomes dos nós nunca mudam: é por
    eles que o ADK, na retomada, reconhece o que já rodou e não roda de novo.
    """
    trilha = servicos.trilha

    async def consultar_catalogo(ctx: Context, node_input: Any) -> str:
        """Busca no diretório, por MCP, os times, cargos e níveis da instrução do agente.

        Devolve o texto do RH, que é a entrada do agente. O primeiro nó do
        grafo recebe a mensagem de quem abriu o pedido e repassa só o texto,
        para o agente não receber outra coisa no lugar.
        """
        catalogo = await servicos.diretorio.catalogo()
        ctx.state["catalogo"] = catalogo.para_estado()
        texto = _texto_do_rh(node_input)
        ctx.state["texto"] = texto
        return texto

    async def completar_pedido(ctx: Context) -> AsyncGenerator[Any, None]:
        """Confere o pedido contra o diretório e pergunta ao RH o que falta ou não existe.

        Roda de novo a cada resposta. As perguntas ficam no estado: pergunta
        sem resposta é repetida com o mesmo id, e resposta nova é aplicada ao
        campo para o qual foi feita. Nada é criado antes de este nó concluir.
        """
        catalogo = _catalogo_do(ctx)
        bruto = ctx.state.get("pedido_bruto") or {}
        perguntas = [dict(pergunta) for pergunta in ctx.state.get("perguntas") or []]

        pedido = {campo: str(bruto.get(campo) or "") for campo in CAMPOS_DO_PEDIDO}
        for pergunta in perguntas:
            recebida = ctx.resume_inputs.get(pergunta["id"])
            if pergunta["resposta"] is None and recebida is not None:
                pergunta["resposta"] = _texto_da_resposta(recebida)
            if pergunta["resposta"] is not None:
                campo = pergunta["campo"]
                pedido[campo] = _resolver_resposta(campo, pergunta["resposta"], catalogo)

        conferido, problemas = await _conferir(pedido, catalogo, servicos.diretorio)
        ctx.state["pedido"] = conferido
        ctx.state["perguntas"] = perguntas
        if not problemas:
            await trilha.registrar(ctx.session.id, "pedido_estruturado", conferido)
            yield {"ok": True}
            return

        campo, mensagem = problemas[0]
        pendente = next((pergunta for pergunta in perguntas if pergunta["resposta"] is None), None)
        if pendente is None:
            pendente = {
                "id": uuid.uuid4().hex,
                "campo": campo,
                "mensagem": mensagem,
                "resposta": None,
            }
            perguntas.append(pendente)
            ctx.state["perguntas"] = perguntas
        yield RequestInput(
            interrupt_id=pendente["id"],
            message=pendente["mensagem"],
            payload={"tipo": "dado_faltante", "campo": pendente["campo"]},
        )
        return

    async def calcular_acessos(ctx: Context) -> dict[str, Any]:
        """Aplica a política em código. É daqui que a lista de acessos sai, nunca do modelo."""
        pedido = ctx.state["pedido"]
        ctx.route = pedido["tipo"]
        if pedido["tipo"] == DESLIGAMENTO:
            alvos = servicos.politica.onde_pode_estar()
            ctx.state["alvos"] = alvos
            await trilha.registrar(
                ctx.session.id, "politica_aplicada", {"alvos_do_desligamento": alvos}
            )
            return {"tipo": DESLIGAMENTO}

        acessos = servicos.politica.acessos_de(pedido["time"], pedido["nivel"])
        normais, sensiveis = servicos.politica.separar_sensiveis(acessos)
        ctx.state["acessos"] = {"normais": normais, "sensiveis": sensiveis}
        await trilha.registrar(
            ctx.session.id, "politica_aplicada", {"normais": normais, "sensiveis": sensiveis}
        )
        return {"tipo": ADMISSAO, "normais": normais, "sensiveis": sensiveis}

    def fabricar_provedor(sistema: str, *, sensivel: bool = False) -> Any:
        nome = f"prover_{sistema}" + ("_sensivel" if sensivel else "")

        async def prover(ctx: Context) -> dict[str, Any]:
            """Cria ou revoga os acessos de um sistema, cada um com leitura antes da escrita."""
            pedido = ctx.state["pedido"]
            if pedido["tipo"] == DESLIGAMENTO:
                if sensivel:
                    # No desligamento cada sistema passa por este ramo só para a
                    # junção receber todos os predecessores; os alvos completos
                    # já foram revogados pelo nó principal.
                    resultados = []
                else:
                    resultados = await servicos.sistemas.revogar(
                        sistema, pedido["email"], ctx.state["alvos"][sistema]
                    )
            else:
                grupo = "sensiveis" if sensivel else "normais"
                alvos = ctx.state["acessos"][grupo][sistema]
                if sensivel and not _aprovado(ctx):
                    alvos = []
                resultados = await servicos.sistemas.garantir(
                    sistema, pedido["email"], alvos, chave=ctx.session.id
                )
            return {
                "sistema": sistema,
                "resultados": {resultado.alvo: resultado.situacao for resultado in resultados},
            }

        return node(prover, name=nome)

    async def aguardar_aprovacao(ctx: Context) -> AsyncGenerator[Any, None]:
        """Espera a decisão do gestor do time sobre os acessos sensíveis.

        Sem sensível, o ramo passa direto. Com sensível, o nó pede a decisão e
        pausa só este ramo. Quando a resposta chega, roda de novo com ela e
        segue pelo caminho da decisão.
        """
        sensiveis = _listar_sensiveis(ctx.state["acessos"]["sensiveis"])
        if not sensiveis:
            ctx.route = SEM_SENSIVEIS
            yield {"decisao": None}
            return

        solicitacao = ctx.state.get("aprovacao")
        if solicitacao is None:
            gestor = ctx.state["pedido"]["gestor"]
            solicitacao = {
                "id": uuid.uuid4().hex,
                "gestor": gestor,
                "acessos": sensiveis,
                "resposta": None,
            }
            ctx.state["aprovacao"] = solicitacao

        resposta = ctx.resume_inputs.get(solicitacao["id"])
        if resposta is None:
            pessoa = ctx.state["pedido"]["pessoa"]
            yield RequestInput(
                interrupt_id=solicitacao["id"],
                message=(
                    f"Aprovar os acessos sensíveis de {pessoa}? Eles dependem de você, "
                    f"{solicitacao['gestor']['nome']}. Sensíveis: {'; '.join(sensiveis)}."
                ),
                payload={
                    "tipo": "aprovacao",
                    "gestor": solicitacao["gestor"],
                    "acessos_sensiveis": sensiveis,
                },
                response_schema=DecisaoDoGestor,
            )
            return

        ctx.state["aprovacao"] = solicitacao | {"resposta": resposta}
        ctx.route = APROVADO if resposta.get("aprovado") else RECUSADO
        yield {"decisao": resposta}
        return

    async def concluir(ctx: Context, node_input: Any) -> dict[str, Any]:
        """Junta o que cada ramo fez e fecha o pedido. Só chega aqui quando todos terminaram."""
        criados, revogados = resumir_acessos((node_input or {}).values())
        ctx.state["criados"] = criados
        ctx.state["revogados"] = revogados
        ctx.state["situacao"] = CONCLUIDO
        await trilha.registrar(
            ctx.session.id, "pedido_concluido", {"criados": criados, "revogados": revogados}
        )
        return {"situacao": CONCLUIDO, "criados": criados, "revogados": revogados}

    # Cada função vira nó uma única vez: a aresta condicional (`Edge`) precisa
    # do nó, e o mesmo objeto no grafo inteiro é o que dá nome estável à
    # execução na sessão.
    no_catalogo = node(consultar_catalogo, name="consultar_catalogo")
    no_completar = node(completar_pedido, name="completar_pedido", rerun_on_resume=True)
    no_calcular = node(calcular_acessos, name="calcular_acessos")
    no_aprovacao = node(aguardar_aprovacao, name="aguardar_aprovacao", rerun_on_resume=True)
    no_concluir = node(concluir, name="concluir")

    leitor = node(
        criar_agente(servicos.configuracao),
        name=NOME_DO_AGENTE,
        retry_config=RetryConfig(
            max_attempts=_TENTATIVAS_DO_AGENTE,
            initial_delay=2.0,
            max_delay=10.0,
            backoff_factor=2.0,
            jitter=0.0,
        ),
        timeout=_TEMPO_POR_TENTATIVA,
    )
    provedores = {sistema: fabricar_provedor(sistema) for sistema in SISTEMAS}
    sensiveis = {
        sistema: fabricar_provedor(sistema, sensivel=True) for sistema in SISTEMAS_COM_SENSIVEIS
    }
    todos_os_provedores = [*provedores.values(), *sensiveis.values()]

    return Workflow(
        name=NOME_DO_FLUXO,
        state_schema=EstadoDaEsteira,
        edges=[
            (START, no_catalogo, leitor, no_completar, no_calcular),
            (no_calcular, tuple(provedores.values())),
            Edge(from_node=no_calcular, to_node=no_aprovacao, route=ADMISSAO),
            *(
                Edge(from_node=no_calcular, to_node=no_sensivel, route=DESLIGAMENTO)
                for no_sensivel in sensiveis.values()
            ),
            (no_aprovacao, tuple(sensiveis.values())),
            # Tupla aninhada = leque: todos os provedores entram na junção. Sem
            # a tupla interna o ADK leria a linha como cadeia, um nó depois do outro.
            (tuple(todos_os_provedores), JoinNode(name="juncao"), no_concluir),
        ],
    )
