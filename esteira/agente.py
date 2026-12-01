"""O agente que lê o pedido do RH.

Ele só extrai: transforma o texto livre em tipo, pessoa, time, cargo e nível.
Não escolhe acesso, não consulta o diretório e não corrige o que o RH
escreveu.

Por que ele não tem ferramentas: na versão 2.2.0 do ADK, esquema de saída com
ferramentas no Gemini via AI Studio desliga o JSON nativo do modelo e troca por
uma ferramenta a mais (`set_model_response`). Isso custa mais rodadas e abre
espaço para resposta vazia depois de uma chamada de ferramenta. Sem ferramentas
o modelo responde uma vez, já no esquema.

O catálogo do diretório entra na instrução: o nó anterior busca por MCP e
guarda no estado. Com ele o modelo consegue devolver o id quando o pedido usa
um nome do catálogo; quando usa outra forma, o código resolve, e quando o dado
não existe o RH é perguntado.
"""

import json
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

from google.adk.agents.llm_agent import LlmAgent
from google.adk.agents.readonly_context import ReadonlyContext
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types

from .configuracao import MODELO_FALSO, Configuracao
from .diretorio import Catalogo, normalizar
from .estado import PedidoBruto

NOME_DO_AGENTE = "leitor_de_pedidos"

# Cada item da lista é uma linha do texto que o modelo recebe.
_INSTRUCAO = "\n".join(
    [
        "Você lê pedidos do RH da Nimbus e responde apenas um JSON com cinco campos de texto.",
        "",
        "Regras:",
        '1. tipo: "admissao" ou "desligamento", conforme o pedido.',
        "2. pessoa: o nome completo da pessoa, como está escrito no pedido. Só o nome: sem cargo,",
        'sem data e sem as palavras "do" ou "da" que vêm antes dele.',
        "3. time, cargo e nivel: copie do pedido. Se o pedido usar um nome do catálogo abaixo,",
        "responda o id correspondente. Se usar outra forma, copie como está. Se o pedido não",
        'mencionar o dado, responda "".',
        "4. Não invente dado, não complete por suposição e não troque cargo com nivel. Data de",
        "início, último dia e outras observações não entram na resposta.",
        "",
        "Catálogo do diretório da Nimbus:",
        "{catalogo}",
        "",
        'Exemplo de pedido: "Admissão da Carla Mendes, engenheira de software plena no time de',
        'Risco, início em 10/03."',
        'Exemplo de resposta: {{"tipo": "admissao", "pessoa": "Carla Mendes", "time": "risco",',
        '"cargo": "engenheiro-de-software", "nivel": "pleno"}}',
    ]
)


class ModeloFalso(BaseLlm):
    """Fica no lugar do Gemini quando `GEMINI_MODEL=falso`.

    Devolve a saída da tabela cuja chave aparece no texto do pedido. Serve para
    conferir a esteira toda sem gastar cota e sem depender de rede; por isso
    falha alto quando nenhum pedido da tabela corresponde.
    """

    model: str = MODELO_FALSO
    tabela: dict[str, dict[str, str]]

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        ultimo_usuario = next(
            (
                conteudo
                for conteudo in reversed(llm_request.contents or [])
                if conteudo.role == "user"
            ),
            None,
        )
        entrada = (
            "".join(parte.text or "" for parte in (ultimo_usuario.parts or []))
            if ultimo_usuario
            else ""
        )
        for chave, saida in self.tabela.items():
            if normalizar(chave) in normalizar(entrada):
                yield _resposta_de_texto(json.dumps(saida, ensure_ascii=False))
                return
        raise LookupError(f"o modelo falso não tem saída para o pedido: {entrada[:120]!r}")


def _resposta_de_texto(texto: str) -> LlmResponse:
    return LlmResponse(
        content=types.Content(role="model", parts=[types.Part(text=texto)]),
        usage_metadata=types.GenerateContentResponseUsageMetadata(total_token_count=0),
    )


def _carregar_tabela(caminho: Path) -> dict[str, dict[str, str]]:
    with caminho.open(encoding="utf-8") as arquivo:
        tabela = json.load(arquivo)
    if not isinstance(tabela, dict) or not all(
        isinstance(saida, dict) for saida in tabela.values()
    ):
        raise ValueError(
            f"{caminho} precisa ser um JSON de objeto em objeto: trecho do pedido e saída"
        )
    return tabela


def _descrever_catalogo(catalogo: Catalogo) -> str:
    times = "; ".join(f"{time.id} ({time.nome})" for time in catalogo.times)
    cargos = "; ".join(f"{cargo.id} ({cargo.nome})" for cargo in catalogo.cargos)
    return f"- times: {times}\n- cargos: {cargos}\n- niveis: {', '.join(catalogo.niveis)}"


def instrucao(ctx: ReadonlyContext) -> str:
    """A instrução do agente, com o catálogo que o nó anterior buscou por MCP."""
    catalogo = Catalogo.do_estado(ctx.state.get("catalogo") or {})
    return _INSTRUCAO.format(catalogo=_descrever_catalogo(catalogo))


def _modelo(configuracao: Configuracao) -> str | BaseLlm:
    if not configuracao.usa_modelo_falso:
        return configuracao.modelo
    if configuracao.saidas_falsas is None:
        raise ValueError(
            "GEMINI_MODEL=falso exige GEMINI_SAIDAS_FALSAS com o caminho da tabela JSON"
        )
    return ModeloFalso(tabela=_carregar_tabela(configuracao.saidas_falsas))


def criar_agente(configuracao: Configuracao) -> LlmAgent:
    """O agente leitor. É um nó do grafo: uma rodada por execução, saída no estado.

    Com o modelo real, temperatura zero e o nível de raciocínio pedido deixam
    a extração o mais determinística que o modelo permite.
    """
    raciocinio: dict[str, Any] = {}
    if not configuracao.usa_modelo_falso:
        raciocinio = {
            "thinking_config": types.ThinkingConfig(thinking_level=configuracao.raciocinio)
        }
    return LlmAgent(
        name=NOME_DO_AGENTE,
        model=_modelo(configuracao),
        instruction=instrucao,
        output_schema=PedidoBruto,
        output_key="pedido_bruto",
        generate_content_config=types.GenerateContentConfig(temperature=0, **raciocinio),
    )
