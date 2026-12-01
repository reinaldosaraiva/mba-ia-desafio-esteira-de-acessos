"""A conferência do pedido contra o diretório: o que pergunta, o que recusa e o que completa."""

import asyncio
from typing import Any

import pytest
from google.genai import types

from esteira.diretorio import Cargo, Catalogo, Colaborador, Time
from esteira.fluxo import PedidoInvalido, _conferir, _resolver_resposta, _texto_do_rh

CATALOGO = Catalogo(
    times=(Time("plataforma", "Plataforma", "Sofia Arantes", "sofia.arantes@nimbus.dev"),),
    cargos=(Cargo("engenheiro-de-software", "Engenheiro de software"),),
    niveis=("junior", "pleno", "senior"),
)


class DiretorioFalso:
    """Só o que `_conferir` usa do diretório: as duas consultas."""

    def __init__(self, colaboradores: dict[str, Colaborador], times: dict[str, Time]) -> None:
        self.colaboradores = colaboradores
        self.times = times

    async def consultar_colaborador(self, nome_ou_email: str) -> Colaborador | None:
        return self.colaboradores.get(nome_ou_email)

    async def consultar_time(self, nome_ou_id: str) -> Time | None:
        return self.times.get(nome_ou_id)


ATIVO = Colaborador(
    "c1", "Marcos Vieira", "marcos.vieira@nimbus.dev", "pagamentos", "x", "senior", "ativo"
)


def conferir(pedido: dict[str, str], diretorio: DiretorioFalso | None = None) -> tuple[dict, list]:
    return asyncio.run(
        _conferir(
            pedido, CATALOGO, diretorio or DiretorioFalso({}, {"plataforma": CATALOGO.times[0]})
        )
    )


def test_admissao_completa_devolve_pedido_com_email_e_gestor() -> None:
    completado, problemas = conferir(
        {
            "tipo": "admissao",
            "pessoa": "Ana Dias",
            "time": "plataforma",
            "cargo": "engenheiro-de-software",
            "nivel": "pleno",
        }
    )
    assert problemas == []
    assert completado["email"] == "ana.dias@nimbus.dev"
    assert completado["gestor"] == {"nome": "Sofia Arantes", "email": "sofia.arantes@nimbus.dev"}


def test_dado_faltante_gera_pergunta_na_ordem_time_cargo_nivel() -> None:
    base = {"tipo": "admissao", "pessoa": "Ana Dias", "time": "", "cargo": "", "nivel": ""}
    completado, problemas = conferir(base)
    assert problemas == [("time", "Qual é o time de Ana Dias?")]
    assert completado["email"] == "ana.dias@nimbus.dev"
    _, problemas = conferir(base | {"time": "plataforma"})
    assert problemas == [("cargo", "Qual é o cargo de Ana Dias? Cargos: Engenheiro de software.")]
    _, problemas = conferir(base | {"time": "plataforma", "cargo": "engenheiro-de-software"})
    assert problemas == [("nivel", "Qual é o nível de Ana Dias? Níveis: junior, pleno, senior.")]


def test_dado_que_nao_existe_gera_pergunta_citando_o_valor() -> None:
    _, problemas = conferir(
        {
            "tipo": "admissao",
            "pessoa": "Ana Dias",
            "time": "É do time Jurídico",
            "cargo": "",
            "nivel": "",
        }
    )
    assert problemas[0][0] == "time"
    assert "'Jurídico'" in problemas[0][1] and "Plataforma" in problemas[0][1]
    _, problemas = conferir(
        {
            "tipo": "admissao",
            "pessoa": "Ana Dias",
            "time": "plataforma",
            "cargo": "engenharia",
            "nivel": "x",
        }
    )
    assert problemas[0][0] == "cargo" and "'engenharia'" in problemas[0][1]


def test_admitir_quem_ja_esta_ativo_e_recusado() -> None:
    with pytest.raises(PedidoInvalido, match="já está ativo"):
        conferir(
            {
                "tipo": "admissao",
                "pessoa": "Marcos Vieira",
                "time": "plataforma",
                "cargo": "engenheiro-de-software",
                "nivel": "pleno",
            },
            DiretorioFalso({"Marcos Vieira": ATIVO}, {"plataforma": CATALOGO.times[0]}),
        )


def test_desligamento_precisa_achar_a_pessoa_e_usa_o_email_do_diretorio() -> None:
    completado, problemas = conferir(
        {"tipo": "desligamento", "pessoa": "Marcos Vieira", "time": "", "cargo": "", "nivel": ""},
        DiretorioFalso({"Marcos Vieira": ATIVO}, {}),
    )
    assert problemas == []
    assert completado["email"] == "marcos.vieira@nimbus.dev"
    _, problemas = conferir(
        {"tipo": "desligamento", "pessoa": "Fulana Beltrana", "time": "", "cargo": "", "nivel": ""}
    )
    assert problemas[0][0] == "pessoa" and "Fulana Beltrana" in problemas[0][1]


def test_nome_sem_sobrenome_e_tipo_desconhecido_sao_perguntados() -> None:
    _, problemas = conferir(
        {"tipo": "admissao", "pessoa": "Rodrigo", "time": "", "cargo": "", "nivel": ""}
    )
    assert problemas[0][0] == "pessoa"
    _, problemas = conferir(
        {"tipo": "", "pessoa": "Rodrigo Salles", "time": "", "cargo": "", "nivel": ""}
    )
    assert problemas[0][0] == "tipo"


def test_resposta_do_rh_vira_id_do_catalogo_quando_nomeia_um() -> None:
    assert _resolver_resposta("time", "É do time de Plataforma", CATALOGO) == "plataforma"
    assert (
        _resolver_resposta("cargo", "engenheira de software", CATALOGO) == "engenheiro-de-software"
    )
    assert _resolver_resposta("nivel", "Sênior", CATALOGO) == "senior"
    assert _resolver_resposta("tipo", "é uma admissão", CATALOGO) == "admissao"
    # O que não nomeia nada fica como veio, para a conferência dizer que não existe.
    assert _resolver_resposta("time", "É do time Jurídico", CATALOGO) == "É do time Jurídico"
    assert _resolver_resposta("pessoa", "Ana Dias", CATALOGO) == "Ana Dias"


def test_texto_do_rh_sai_da_mensagem_ou_do_texto_puro() -> None:
    conteudo = types.Content(
        role="user", parts=[types.Part(text="Admissão da "), types.Part(text="Ana Dias")]
    )
    assert _texto_do_rh(conteudo) == "Admissão da Ana Dias"
    assert _texto_do_rh("Admissão da Ana Dias") == "Admissão da Ana Dias"
    assert _texto_do_rh(None) == ""


def test_conferir_nao_mexe_no_dicionario_recebido() -> None:
    pedido: dict[str, Any] = {
        "tipo": "admissao",
        "pessoa": "Ana Dias",
        "time": "plataforma",
        "cargo": "engenheiro-de-software",
        "nivel": "pleno",
    }
    conferir(dict(pedido))
    assert "email" not in pedido and "gestor" not in pedido
