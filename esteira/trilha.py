"""Trilha de auditoria: cada pedido se explica depois.

Um arquivo por pedido, em `var/trilha/`, com uma linha JSON por evento, na
ordem em que aconteceu. Escrevem aqui três fontes, e nenhuma delas sozinha
bastaria:

- o plugin do ADK, para o que o framework emite (perguntas, resposta do
  agente, erros, saída dos nós) e para o que chega de fora (respostas do RH e
  decisão do gestor);
- o cliente dos sistemas, para cada chamada, com status, efeito e tentativa;
- os nós de código, para o pedido estruturado e o resultado da política.

O arquivo é só acrescentado. Isso basta para sobreviver a um reinício da API:
nada precisa estar em memória para a trilha ser lida de novo.
"""

import asyncio
import json
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from google.adk.events.event import Event
from google.adk.plugins.base_plugin import BasePlugin

# Nome da chamada de função com que o ADK pede uma resposta humana.
NOME_DA_SOLICITACAO = "adk_request_input"

Registro = Callable[[str, dict[str, Any]], Awaitable[None]]

_ID_DO_PEDIDO = re.compile(r"[0-9a-f]{32}")


def agora() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


class Trilha:
    """As linhas de todos os pedidos, uma trava por pedido para não intercalar."""

    def __init__(self, diretorio: Path) -> None:
        self._diretorio = diretorio
        self._travas: dict[str, asyncio.Lock] = {}

    def _arquivo(self, pedido_id: str) -> Path:
        # O id nasce do servidor, mas o caminho é montado com ele: só aceita a
        # forma que a própria esteira gera.
        if not _ID_DO_PEDIDO.fullmatch(pedido_id):
            raise ValueError(f"id de pedido fora da forma esperada: {pedido_id!r}")
        return self._diretorio / f"{pedido_id}.jsonl"

    async def registrar(self, pedido_id: str, etapa: str, detalhe: dict[str, Any]) -> None:
        """Acrescenta um evento ao arquivo do pedido. Um evento por linha."""
        trava = self._travas.setdefault(pedido_id, asyncio.Lock())
        linha = json.dumps(
            {"horario": agora(), "etapa": etapa, "detalhe": detalhe},
            ensure_ascii=False,
            default=str,
        )
        async with trava:
            self._diretorio.mkdir(parents=True, exist_ok=True)
            with self._arquivo(pedido_id).open("a", encoding="utf-8") as arquivo:
                arquivo.write(linha + "\n")

    def ler(self, pedido_id: str) -> list[dict[str, Any]]:
        """Os eventos do pedido, na ordem em que foram escritos."""
        caminho = self._arquivo(pedido_id)
        if not caminho.exists():
            return []
        with caminho.open(encoding="utf-8") as arquivo:
            return [json.loads(linha) for linha in arquivo if linha.strip()]


def _texto_do_modelo(evento: Event) -> str:
    if not evento.content or not evento.content.parts:
        return ""
    return "".join(
        parte.text for parte in evento.content.parts if parte.text and not parte.thought
    ).strip()


class PluginTrilha(BasePlugin):
    """Copia para a trilha o que o ADK emite durante uma execução.

    A resposta do agente não chega aqui como saída de nó: na versão 2.2.0 o
    Runner zera `event.output` antes dos plugins quando a mensagem do modelo é
    a saída do nó. Por isso a resposta é lida do texto, e o pedido estruturado
    é gravado de novo pelo nó de código que o valida.
    """

    def __init__(self, nome: str, trilha: Trilha, nome_do_agente: str) -> None:
        super().__init__(nome)
        self._trilha = trilha
        self._nome_do_agente = nome_do_agente

    async def on_event_callback(self, *, invocation_context: Any, event: Event) -> None:
        if event.partial:
            return None
        pedido_id = invocation_context.session.id
        caminho_do_no = event.node_info.path or ""
        chamadas = event.get_function_calls() or []

        for chamada in chamadas:
            if chamada.name != NOME_DA_SOLICITACAO:
                continue
            carga = chamada.args or {}
            carga_util = carga.get("payload") or {}
            etapa = (
                "solicitacao_de_aprovacao"
                if carga_util.get("tipo") == "aprovacao"
                else "pergunta_ao_rh"
            )
            await self._trilha.registrar(
                pedido_id,
                etapa,
                {"pendencia_id": chamada.id, "mensagem": carga.get("message"), **carga_util},
            )

        if event.error_code:
            await self._trilha.registrar(
                pedido_id,
                "erro",
                {
                    "codigo": event.error_code,
                    "mensagem": event.error_message,
                    "caminho_do_no": caminho_do_no,
                },
            )

        texto = _texto_do_modelo(event)
        if texto and not chamadas and event.author == self._nome_do_agente:
            await self._trilha.registrar(pedido_id, "resposta_do_agente", {"texto": texto})
        elif event.output is not None and not chamadas:
            await self._trilha.registrar(
                pedido_id, "no_concluido", {"caminho_do_no": caminho_do_no, "saida": event.output}
            )
        return None

    async def on_user_message_callback(self, *, invocation_context: Any, user_message: Any) -> None:
        """Grava o que chega de fora: a resposta do RH e a decisão do gestor.

        Essas mensagens são guardadas direto no serviço de sessão, sem passar
        por `on_event_callback`; esta é a única callback que as vê.
        """
        pedido_id = invocation_context.session.id
        for parte in user_message.parts or []:
            resposta = parte.function_response
            if resposta is None:
                continue
            decisao = isinstance(resposta.response, dict) and "aprovado" in resposta.response
            etapa = "decisao_do_gestor" if decisao else "resposta_do_rh"
            await self._trilha.registrar(
                pedido_id, etapa, {"pendencia_id": resposta.id, "resposta": resposta.response}
            )
        return None
