"""Forma dos dados que a esteira guarda na sessão do ADK.

O estado da sessão é o que sobrevive ao reinício da API. Por isso ele é
declarado: o workflow valida cada escrita contra `EstadoDaEsteira`, e uma
chave com nome errado vira erro na hora, não depois.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

TipoDePedido = Literal["admissao", "desligamento"]


class PedidoBruto(BaseModel):
    """Forma do que o agente devolve: só o que está no texto do RH.

    Dado ausente vem como texto vazio, para o esquema ter só strings e não
    depender de campo anulável na saída estruturada do Gemini.

    Sem `extra="forbid"` de propósito: ele acrescentaria
    `additionalProperties` ao esquema, que o `google-genai` 2.34 serializa
    em snake_case e a API do Gemini recusa com 400.
    """

    tipo: TipoDePedido = Field(description='"admissao" ou "desligamento", conforme o pedido')
    pessoa: str = Field(
        default="",
        description=(
            "nome completo da pessoa, como está escrito no pedido; vazio se o pedido não disser"
        ),
    )
    time: str = Field(
        default="",
        description=(
            "id do time do catálogo se o pedido usar um nome do catálogo, o texto como está "
            "se usar outra forma; vazio se o pedido não disser"
        ),
    )
    cargo: str = Field(
        default="",
        description=(
            "id do cargo do catálogo se o pedido usar um nome do catálogo, o texto como está "
            "se usar outra forma; vazio se o pedido não disser"
        ),
    )
    nivel: str = Field(
        default="",
        description=(
            "id do nível do catálogo se o pedido usar um nome do catálogo, o texto como está "
            "se usar outra forma; vazio se o pedido não disser"
        ),
    )


class DecisaoDoGestor(BaseModel):
    """Resposta do gestor à solicitação de aprovação."""

    model_config = ConfigDict(extra="forbid")

    aprovado: bool


class EstadoDaEsteira(BaseModel):
    """Estado da sessão de um pedido: é isso que sobrevive ao reinício da API.

    Os valores são sempre JSON puro (dicionários e listas), porque é assim que
    o serviço de sessão os guarda. `situacao` só recebe "concluido" quando o
    último nó roda; pedido que parou por erro fica sem esse valor.
    """

    texto: str = ""
    catalogo: dict[str, Any] = Field(default_factory=dict)
    pedido_bruto: dict[str, Any] | None = None
    pedido: dict[str, Any] | None = None
    perguntas: list[dict[str, Any]] = Field(default_factory=list)
    aprovacao: dict[str, Any] | None = None
    acessos: dict[str, Any] | None = None
    alvos: dict[str, Any] | None = None
    criados: list[str] = Field(default_factory=list)
    revogados: list[str] = Field(default_factory=list)
    situacao: str = ""
