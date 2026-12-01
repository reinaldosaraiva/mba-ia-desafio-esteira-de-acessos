"""O esquema de saída do agente precisa ser aceito pela API do Gemini."""

from typing import get_args

from esteira.estado import DecisaoDoGestor, PedidoBruto

CAMPOS = ("tipo", "pessoa", "time", "cargo", "nivel")


def test_esquema_de_saida_nao_gera_additional_properties() -> None:
    """O `google-genai` 2.34 manda `additionalProperties` como `additional_properties`.

    A API do Gemini responde 400 `Unknown name "additional_properties"`, e o
    pedido falha. Por isso o esquema não pode ter `extra="forbid"`.
    """
    esquema = PedidoBruto.model_json_schema()
    assert "additionalProperties" not in esquema
    # O mesmo vale para cada campo: só o subconjunto simples de strings.
    assert all("additionalProperties" not in p for p in esquema["properties"].values())


def test_esquema_de_saida_so_tem_string_e_enum() -> None:
    """Cinco textos: o `tipo` é um enum e o resto é string, sem anulável nem união.

    É o subconjunto mais seguro da saída estruturada do Gemini; dado ausente
    vem como texto vazio.
    """
    esquema = PedidoBruto.model_json_schema()
    assert list(esquema["properties"]) == list(CAMPOS)
    for campo, propriedade in esquema["properties"].items():
        assert propriedade["type"] == "string", (campo, propriedade)
        assert "anyOf" not in propriedade and "nullable" not in propriedade
    assert esquema["properties"]["tipo"]["enum"] == ["admissao", "desligamento"]
    assert esquema["required"] == ["tipo"]


def test_dado_ausente_entra_como_texto_vazio() -> None:
    """Se o modelo omite um campo, a validação preenche com vazio em vez de falhar."""
    pedido = PedidoBruto.model_validate({"tipo": "desligamento", "pessoa": "Marcos Vieira"})
    assert pedido.model_dump() == {
        "tipo": "desligamento",
        "pessoa": "Marcos Vieira",
        "time": "",
        "cargo": "",
        "nivel": "",
    }


def test_decisao_do_gestor_exige_booleano() -> None:
    assert DecisaoDoGestor.model_validate({"aprovado": False}).aprovado is False


def test_tipo_e_literal_com_os_dois_valores() -> None:
    args = get_args(PedidoBruto.model_fields["tipo"].annotation)
    assert set(args) == {"admissao", "desligamento"}
