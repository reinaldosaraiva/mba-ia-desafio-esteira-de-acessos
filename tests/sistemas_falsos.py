"""Os quatro sistemas da Nimbus em memória, com falhas programadas, para os testes.

Imita o que importa de `nimbus/sistemas.py`: e-mail recusa duplicado com 409,
GitHub responde 200 sempre, chat cria registro novo a cada chamada (a menos
que receba `Idempotency-Key`) e nuvem cria atribuição nova a cada chamada. As
falhas seguem o mesmo contrato: `indisponivel` responde 503 sem efeito e
`grava_e_falha` aplica o efeito e responde 504.
"""

import itertools
import json
from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import unquote, urlsplit

import httpx


class SistemasFalsos:
    def __init__(self) -> None:
        self.contas: set[str] = set()
        self.times: dict[str, set[str]] = defaultdict(set)
        self.canais: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.chaves_do_chat: dict[tuple[str, str], dict[str, Any]] = {}
        self.papeis: list[dict[str, Any]] = []
        # systema -> status que as próximas escritas devolvem (503 ou 504)
        self.falhas: dict[str, list[int]] = defaultdict(list)
        # cada escrita que chegou, na ordem
        self.escritas: list[dict[str, Any]] = []
        self._ids = itertools.count(1)

    def transporte(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.atender)

    def escritas_de(self, sistema: str) -> list[dict[str, Any]]:
        return [escrita for escrita in self.escritas if escrita["sistema"] == sistema]

    def atender(self, requisicao: httpx.Request) -> httpx.Response:
        url = urlsplit(str(requisicao.url))
        partes = [unquote(parte) for parte in url.path.split("/") if parte]
        sistema = partes[0]
        if requisicao.method == "GET":
            return self._ler(sistema, partes, httpx.QueryParams(url.query))
        corpo = json.loads(requisicao.content or b"{}")
        chave = requisicao.headers.get("idempotency-key")
        self.escritas.append(
            {"sistema": sistema, "metodo": requisicao.method, "caminho": url.path, "chave": chave}
        )
        if self.falhas.get(sistema):
            falha = self.falhas[sistema].pop(0)
            if falha == 503:
                return httpx.Response(503, json={"erro": "sistema indisponível"})
            self._escrever(requisicao.method, sistema, partes, corpo, chave)
            return httpx.Response(504, json={"erro": "tempo de resposta esgotado"})
        return self._escrever(requisicao.method, sistema, partes, corpo, chave)

    def _ler(self, sistema: str, partes: list[str], consulta: httpx.QueryParams) -> httpx.Response:
        if sistema == "email":
            return httpx.Response(200, json={"contas": sorted(self.contas)})
        if sistema == "github":
            return httpx.Response(200, json={"membros": sorted(self.times[partes[2]])})
        if sistema == "chat":
            return httpx.Response(200, json={"registros": list(self.canais[partes[2]])})
        email = consulta.get("email")
        return httpx.Response(
            200,
            json={"atribuicoes": [a for a in self.papeis if email is None or a["email"] == email]},
        )

    def _escrever(
        self,
        metodo: str,
        sistema: str,
        partes: list[str],
        corpo: dict[str, Any],
        chave: str | None,
    ) -> httpx.Response:
        if sistema == "email":
            if metodo == "POST":
                if corpo["email"] in self.contas:
                    return httpx.Response(409, json={"erro": "conta já existe"})
                self.contas.add(corpo["email"])
                return httpx.Response(201, json={"email": corpo["email"]})
            self.contas.discard(partes[2])
            return httpx.Response(204)
        if sistema == "github":
            membros = self.times[partes[2]]
            if metodo == "PUT":
                ja_estava = partes[4] in membros
                membros.add(partes[4])
                return httpx.Response(200, json={"ja_era_membro": ja_estava})
            membros.discard(partes[4])
            return httpx.Response(204)
        if sistema == "chat":
            canal = partes[2]
            if metodo == "POST":
                if chave is not None and (canal, chave) in self.chaves_do_chat:
                    return httpx.Response(200, json=self.chaves_do_chat[(canal, chave)])
                registro = {
                    "id": f"chat-{next(self._ids)}",
                    "canal": canal,
                    "email": corpo["email"],
                }
                self.canais[canal].append(registro)
                if chave is not None:
                    self.chaves_do_chat[(canal, chave)] = registro
                return httpx.Response(201, json=registro)
            self.canais[canal] = [r for r in self.canais[canal] if r["email"] != partes[4]]
            return httpx.Response(204)
        if sistema == "nuvem":
            if metodo == "POST":
                atribuicao = {
                    "id": f"atr-{next(self._ids)}",
                    "email": corpo["email"],
                    "papel": corpo["papel"],
                }
                self.papeis.append(atribuicao)
                return httpx.Response(201, json=atribuicao)
            for atribuicao in self.papeis:
                if atribuicao["id"] == partes[2]:
                    self.papeis.remove(atribuicao)
                    return httpx.Response(204)
            return httpx.Response(404, json={"erro": "atribuição não encontrada"})
        raise AssertionError(f"sistema desconhecido: {sistema}")


def sem_espera() -> Callable[[float], Awaitable[None]]:
    """No lugar do `asyncio.sleep`, para o teste não esperar o recuo entre escritas."""

    async def dormir(_: float) -> None:
        return None

    return dormir


async def registro_nulo(etapa: str, detalhe: dict[str, Any]) -> None:
    """No lugar da trilha, nos testes que só olham o cliente dos sistemas."""
