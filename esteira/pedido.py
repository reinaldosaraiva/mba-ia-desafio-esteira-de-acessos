"""A visão do pedido que a API devolve, montada a partir da sessão do ADK.

Nada aqui é guardado à parte: a sessão é a fonte. Por isso a consulta devolve a
mesma resposta antes e depois de um reinício da API.

A pendência aberta é a interrupção do ADK que ainda não recebeu resposta: o
framework grava cada pedido de entrada como uma chamada de função
(`adk_request_input`) e cada resposta como a resposta de função correspondente.
"""

from collections.abc import Iterable
from typing import Any

from google.adk.sessions.session import Session
from pydantic import BaseModel

from .provisionamento import CRIADO, REMOVIDO

NOME_DA_SOLICITACAO = "adk_request_input"

AGUARDANDO = "aguardando_resposta"
CONCLUIDO = "concluido"
FALHOU = "falhou"

DADO_FALTANTE = "dado_faltante"
APROVACAO = "aprovacao"


class Pendencia(BaseModel):
    """O que o pedido espera de uma pessoa.

    Em aprovação vêm também `gestor` (nome e e-mail de quem decide) e
    `acessos_sensiveis` (o que está em jogo).
    """

    id: str
    tipo: str
    mensagem: str
    gestor: dict[str, str] | None = None
    acessos_sensiveis: list[str] | None = None


class DadosDoPedido(BaseModel):
    """O pedido estruturado, com `None` para o que ainda não se sabe."""

    tipo: str | None = None
    pessoa: str | None = None
    time: str | None = None
    cargo: str | None = None
    nivel: str | None = None


class Acessos(BaseModel):
    criados: list[str]
    revogados: list[str]


class VisaoDoPedido(BaseModel):
    """O objeto único que as três rotas de pedido devolvem."""

    pedido_id: str
    situacao: str
    pendencia: Pendencia | None
    pedido: DadosDoPedido
    acessos: Acessos


class ItemDaTrilha(BaseModel):
    horario: str
    etapa: str
    detalhe: dict[str, Any]


def pendencias_de(sessao: Session) -> list[dict[str, Any]]:
    """Pedidos de entrada ainda sem resposta, na ordem em que foram feitos."""
    respondidos: set[str] = set()
    for evento in sessao.events:
        for parte in evento.content.parts if evento.content and evento.content.parts else []:
            resposta = parte.function_response
            if resposta and resposta.id:
                respondidos.add(resposta.id)

    pendentes = []
    for evento in sessao.events:
        for chamada in evento.get_function_calls() or []:
            if chamada.name != NOME_DA_SOLICITACAO or chamada.id in respondidos:
                continue
            carga = chamada.args or {}
            pendentes.append(
                {
                    "id": chamada.id,
                    "mensagem": str(carga.get("message") or ""),
                    "payload": carga.get("payload") or {},
                }
            )
    return pendentes


def situacao_de(sessao: Session, pendencias: list[dict[str, Any]]) -> str:
    """Concluído quando o último nó gravou isso; esperando resposta se algo pediu; senão falhou."""
    if sessao.state.get("situacao") == CONCLUIDO:
        return CONCLUIDO
    if pendencias:
        return AGUARDANDO
    return FALHOU


def resumir_acessos(saidas: Iterable[Any]) -> tuple[list[str], list[str]]:
    """Separa as saídas dos nós provedores em criados e revogados.

    Cada item identifica o sistema e o recurso. Só entra o que mudou de fato:
    acesso que já estava lá não é "criado", e lugar onde a pessoa nunca esteve
    não é "revogado".
    """
    criados: list[str] = []
    revogados: list[str] = []
    for saida in saidas:
        if not isinstance(saida, dict):
            continue
        sistema = saida.get("sistema", "?")
        for alvo, situacao in (saida.get("resultados") or {}).items():
            if situacao == CRIADO:
                criados.append(f"{sistema}: {alvo}")
            elif situacao == REMOVIDO:
                revogados.append(f"{sistema}: {alvo}")
    return criados, revogados


def acessos_ate_agora(sessao: Session) -> tuple[list[str], list[str]]:
    """O que os provedores já fizeram, lido das saídas que gravaram na sessão.

    Serve tanto para pedido concluído quanto para o que espera uma resposta:
    enquanto o gestor decide, os acessos que não dependem dele já aparecem.
    """
    return resumir_acessos(
        evento.output
        for evento in sessao.events
        if isinstance(evento.output, dict) and "resultados" in evento.output
    )


def _pendencia(bruta: dict[str, Any], estado: dict[str, Any]) -> Pendencia:
    carga: dict[str, Any] = bruta["payload"]
    tipo = str(carga.get("tipo") or DADO_FALTANTE)
    visao = Pendencia(id=bruta["id"], tipo=tipo, mensagem=bruta["mensagem"])
    if tipo == APROVACAO:
        solicitacao = estado.get("aprovacao") or {}
        visao.gestor = solicitacao.get("gestor") or carga.get("gestor") or {}
        visao.acessos_sensiveis = list(
            solicitacao.get("acessos") or carga.get("acessos_sensiveis") or []
        )
    return visao


def visao_de(pedido_id: str, sessao: Session) -> VisaoDoPedido:
    """Monta a resposta das rotas de pedido a partir da sessão."""
    estado = sessao.state
    pendencias = pendencias_de(sessao)
    conhecido = estado.get("pedido") or estado.get("pedido_bruto") or {}
    dados = DadosDoPedido(
        **{
            campo: conhecido.get(campo) or None
            for campo in ("tipo", "pessoa", "time", "cargo", "nivel")
        }
    )
    criados, revogados = acessos_ate_agora(sessao)
    return VisaoDoPedido(
        pedido_id=pedido_id,
        situacao=situacao_de(sessao, pendencias),
        pendencia=_pendencia(pendencias[0], estado) if pendencias else None,
        pedido=dados,
        acessos=Acessos(criados=criados, revogados=revogados),
    )
