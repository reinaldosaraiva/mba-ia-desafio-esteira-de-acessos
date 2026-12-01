"""A conferência do pedido contra o catálogo do diretório e a leitura da sessão."""

from datetime import UTC, datetime

from google.adk.events.event import Event
from google.adk.sessions.session import Session
from google.genai import types

from esteira.diretorio import Cargo, Catalogo, Time, normalizar, procurar, resolver, resolver_tipo
from esteira.pedido import pendencias_de, situacao_de, visao_de

CATALOGO = Catalogo(
    times=(
        Time("pagamentos", "Pagamentos", "Helena Braga", "helena.braga@nimbus.dev"),
        Time("risco", "Risco", "Otávio Lins", "otavio.lins@nimbus.dev"),
        Time("plataforma", "Plataforma", "Sofia Arantes", "sofia.arantes@nimbus.dev"),
        Time("dados", "Dados", "Caio Ferraz", "caio.ferraz@nimbus.dev"),
    ),
    cargos=(
        Cargo("engenheiro-de-software", "Engenheiro de software"),
        Cargo("engenheiro-de-dados", "Engenheiro de dados"),
        Cargo("analista-de-produto", "Analista de produto"),
    ),
    niveis=("junior", "pleno", "senior"),
)


def test_normalizar_tira_acentos_maiusculas_e_espacos() -> None:
    assert normalizar("  É  do Time de  DADOS ") == "e do time de dados"


def test_valor_curto_casa_com_id_nome_e_variacao_de_genero() -> None:
    assert resolver("Risco", CATALOGO.opcoes_de_time) == "risco"
    assert resolver("time de dados", CATALOGO.opcoes_de_time) == "dados"
    assert resolver("Engenheira de Software", CATALOGO.opcoes_de_cargo) == "engenheiro-de-software"
    assert resolver("analista de produto", CATALOGO.opcoes_de_cargo) == "analista-de-produto"
    assert resolver("plena", CATALOGO.opcoes_de_nivel) == "pleno"
    assert resolver("Sênior", CATALOGO.opcoes_de_nivel) == "senior"


def test_valor_curto_que_nao_e_do_catalogo_volta_como_nao_encontrado() -> None:
    # Busca solta não vale para valor curto: "engenharia de dados" não é o time Dados.
    assert resolver("Engenharia de Dados", CATALOGO.opcoes_de_time) is None
    assert resolver("Jurídico", CATALOGO.opcoes_de_time) is None
    assert resolver("", CATALOGO.opcoes_de_time) is None


def test_resposta_livre_procura_o_termo_do_catalogo() -> None:
    assert procurar("É do time de Dados", CATALOGO.opcoes_de_time) == "dados"
    assert procurar("Vai para Risco, com certeza", CATALOGO.opcoes_de_time) == "risco"
    assert procurar("É do time Jurídico", CATALOGO.opcoes_de_time) is None
    assert procurar("não sei", CATALOGO.opcoes_de_time) is None


def test_resposta_livre_ambigua_volta_como_nao_encontrada() -> None:
    assert procurar("Risco ou Dados, tanto faz", CATALOGO.opcoes_de_time) is None


def test_tipo_em_resposta_livre() -> None:
    assert resolver_tipo("É uma admissão") == "admissao"
    assert resolver_tipo("vai sair da empresa, desligamento") == "desligamento"
    assert resolver_tipo("não disse") is None


def test_catalogo_ida_e_volta_pelo_estado() -> None:
    assert Catalogo.do_estado(CATALOGO.para_estado()) == CATALOGO


def _sessao(estado: dict, eventos: list[Event]) -> Session:
    return Session(id="a" * 32, app_name="esteira", user_id="rh", state=estado, events=eventos)


def _evento(**campos) -> Event:
    return Event(timestamp=datetime.now(UTC).timestamp(), **campos)


def test_pendencias_sao_pedidos_de_entrada_sem_resposta() -> None:
    pedir = lambda id_: _evento(  # noqa: E731
        author="esteira",
        content=types.Content(
            role="model",
            parts=[
                types.Part(
                    function_call=types.FunctionCall(
                        name="adk_request_input",
                        id=id_,
                        args={"message": "Qual é o time?", "payload": {"tipo": "dado_faltante"}},
                    )
                )
            ],
        ),
        long_running_tool_ids=[id_],
    )
    responder = _evento(
        author="user",
        content=types.Content(
            role="user",
            parts=[
                types.Part(
                    function_response=types.FunctionResponse(
                        id="p1", name="adk_request_input", response={}
                    )
                )
            ],
        ),
    )
    abertas = pendencias_de(_sessao({}, [pedir("p1"), responder, pedir("p2")]))
    assert [p["id"] for p in abertas] == ["p2"]
    assert abertas[0]["mensagem"] == "Qual é o time?"


def test_visao_monta_o_objeto_do_contrato() -> None:
    saida = {
        "sistema": "github",
        "resultados": {"risco:ana.dias@nimbus.dev": "criado"},
    }
    sessao = _sessao(
        {
            "pedido": {
                "tipo": "admissao",
                "pessoa": "Ana Dias",
                "time": "risco",
                "cargo": "",
                "nivel": "",
            }
        },
        [_evento(author="esteira", output=saida, node_info={"path": "esteira@1/prover_github@1"})],
    )
    visao = visao_de(sessao.id, sessao)
    assert visao.situacao == "falhou"
    assert visao.pendencia is None
    assert visao.pedido.model_dump() == {
        "tipo": "admissao",
        "pessoa": "Ana Dias",
        "time": "risco",
        "cargo": None,
        "nivel": None,
    }
    assert visao.acessos.model_dump() == {
        "criados": ["github: risco:ana.dias@nimbus.dev"],
        "revogados": [],
    }


def test_situacao_concluido_vem_do_estado() -> None:
    assert situacao_de(_sessao({"situacao": "concluido"}, []), []) == "concluido"
    assert situacao_de(_sessao({}, []), [{"id": "p1"}]) == "aguardando_resposta"
    assert situacao_de(_sessao({}, []), []) == "falhou"
