"""Diretório da empresa, consultado só pelo servidor MCP.

`dados/diretorio.json` nunca é lido daqui: o diretório é um sistema externo,
com as ferramentas `listar_times`, `consultar_time`, `listar_cargos` e
`consultar_colaborador`. Cada chamada fica registrada pelo próprio servidor em
`var/diretorio-consultas.log`.

A conferência dos dados do pedido contra o diretório também está aqui, em
código: o modelo não decide o que existe.
"""

import json
import re
import unicodedata
from collections.abc import Sequence
from contextlib import AsyncExitStack
from dataclasses import dataclass
from typing import Any

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


class DiretorioIndisponivel(RuntimeError):
    """O servidor MCP do diretório não atendeu. Sem ele não há como conferir nada."""


@dataclass(frozen=True)
class Time:
    id: str
    nome: str
    gestor_nome: str
    gestor_email: str


@dataclass(frozen=True)
class Cargo:
    id: str
    nome: str


@dataclass(frozen=True)
class Colaborador:
    id: str
    nome: str
    email: str
    time: str
    cargo: str
    nivel: str
    situacao: str


@dataclass(frozen=True)
class Catalogo:
    """O que o diretório conhece: times, cargos e níveis."""

    times: tuple[Time, ...]
    cargos: tuple[Cargo, ...]
    niveis: tuple[str, ...]

    def para_estado(self) -> dict[str, Any]:
        """A forma guardada na sessão, para a retomada não depender de consultar de novo."""
        return {
            "times": [
                {
                    "id": time.id,
                    "nome": time.nome,
                    "gestor_nome": time.gestor_nome,
                    "gestor_email": time.gestor_email,
                }
                for time in self.times
            ],
            "cargos": [{"id": cargo.id, "nome": cargo.nome} for cargo in self.cargos],
            "niveis": list(self.niveis),
        }

    @classmethod
    def do_estado(cls, estado: dict[str, Any]) -> "Catalogo":
        return cls(
            times=tuple(
                Time(
                    id=time["id"],
                    nome=time["nome"],
                    gestor_nome=time["gestor_nome"],
                    gestor_email=time["gestor_email"],
                )
                for time in estado.get("times", [])
            ),
            cargos=tuple(
                Cargo(id=cargo["id"], nome=cargo["nome"]) for cargo in estado.get("cargos", [])
            ),
            niveis=tuple(estado.get("niveis", [])),
        )

    @property
    def opcoes_de_time(self) -> tuple[tuple[str, str], ...]:
        return tuple((time.id, time.nome) for time in self.times)

    @property
    def opcoes_de_cargo(self) -> tuple[tuple[str, str], ...]:
        return tuple((cargo.id, cargo.nome) for cargo in self.cargos)

    @property
    def opcoes_de_nivel(self) -> tuple[tuple[str, str], ...]:
        return tuple((nivel, nivel) for nivel in self.niveis)

    def time_por_id(self, id_: str) -> Time | None:
        return next((time for time in self.times if time.id == id_), None)

    def cargo_por_id(self, id_: str) -> Cargo | None:
        return next((cargo for cargo in self.cargos if cargo.id == id_), None)

    def time_por(self, termo: str) -> str | None:
        """Resolve um valor curto vindo do pedido: id, nome, ou nada."""
        return resolver(termo, self.opcoes_de_time)

    def cargo_por(self, termo: str) -> str | None:
        return resolver(termo, self.opcoes_de_cargo)

    def nivel_por(self, termo: str) -> str | None:
        return resolver(termo, self.opcoes_de_nivel)

    def time_em(self, texto: str) -> str | None:
        """Procura um time dentro de uma resposta livre do RH."""
        return procurar(texto, self.opcoes_de_time)

    def cargo_em(self, texto: str) -> str | None:
        return procurar(texto, self.opcoes_de_cargo)

    def nivel_em(self, texto: str) -> str | None:
        return procurar(texto, self.opcoes_de_nivel)


def normalizar(texto: str) -> str:
    """Minúsculas, sem acentos e com espaços únicos: é assim que nomes se comparam."""
    decomposto = unicodedata.normalize("NFKD", texto.strip().casefold())
    sem_acentos = "".join(c for c in decomposto if not unicodedata.combining(c))
    return " ".join(sem_acentos.split())


def _sem_genero(token: str) -> str:
    """Troca o feminino pelo masculino no fim da palavra: "plena" vira "pleno".

    O diretório guarda os nomes no masculino ("Engenheiro de software") e o RH
    escreve no feminino ("engenheira de software"). A troca vale para os dois
    lados da comparação, então "analista" também passa a "analisto" nos dois.
    Palavras curtas ficam como estão, para não adulterar "da", "de" e artigos.
    """
    if len(token) > 3 and token.endswith("a"):
        return token[:-1] + "o"
    return token


def _neutro(texto: str) -> str:
    return " ".join(_sem_genero(token) for token in normalizar(texto).split())


# O que o RH escreve antes do nome propriamente dito.
_PREFIXOS = (
    "time de ",
    "time do ",
    "time da ",
    "time ",
    "cargo de ",
    "cargo ",
    "nível de ",
    "nivel de ",
    "nivel ",
    "de ",
    "do ",
    "da ",
)


def resolver(termo: str, opcoes: Sequence[tuple[str, str]]) -> str | None:
    """Devolve o id de `opcoes` que o `termo` nomeia, ou `None`.

    Serve para valor curto, como o que vem do pedido: casa com o id ou com o
    nome do catálogo, com ou sem um prefixo ("time de dados"). Não faz busca
    solta dentro do texto: valor que não é do catálogo tem de voltar como não
    encontrado, para o RH ser perguntado em vez de o código adivinhar.
    """
    alvo = _neutro(termo)
    for prefixo in _PREFIXOS:
        if alvo.startswith(prefixo):
            alvo = alvo[len(prefixo) :]
            break
    for id_, nome in opcoes:
        if alvo in (_neutro(id_), _neutro(nome)):
            return id_
    return None


def procurar(texto: str, opcoes: Sequence[tuple[str, str]]) -> str | None:
    """Devolve o único id de `opcoes` que aparece em `texto`, ou `None`.

    Serve para resposta livre do RH ("É do time de Dados"). O termo do
    catálogo precisa aparecer inteiro, delimitado por caracteres que não sejam
    de palavra. Se nenhum aparecer, ou se mais de um aparecer, o texto é
    ambíguo e volta como não encontrado.
    """
    alvo = _neutro(texto)
    achados = set()
    for id_, nome in opcoes:
        for variante in {_neutro(id_), _neutro(nome)}:
            if re.search(rf"(?<![a-z0-9]){re.escape(variante)}(?![a-z0-9])", alvo):
                achados.add(id_)
                break
    return achados.pop() if len(achados) == 1 else None


_SINONIMOS_DE_TIPO = {
    "admissao": ("admiss", "contrata", "entrada", "nov"),
    "desligamento": ("deslig", "saída", "saida", "demiss", "encerrament"),
}


def resolver_tipo(texto: str) -> str | None:
    """Reconhece "admissão" ou "desligamento" em uma resposta livre do RH."""
    alvo = normalizar(texto)
    achados = {
        tipo for tipo, radicais in _SINONIMOS_DE_TIPO.items() if any(r in alvo for r in radicais)
    }
    return achados.pop() if len(achados) == 1 else None


def _time(dados: dict[str, Any]) -> Time:
    gestor = dados.get("gestor") or {}
    return Time(
        id=dados["id"],
        nome=dados["nome"],
        gestor_nome=gestor.get("nome", ""),
        gestor_email=gestor.get("email", ""),
    )


def _colaborador(dados: dict[str, Any]) -> Colaborador:
    return Colaborador(
        id=dados["id"],
        nome=dados["nome"],
        email=dados["email"],
        time=dados.get("time", ""),
        cargo=dados.get("cargo", ""),
        nivel=dados.get("nivel", ""),
        situacao=dados.get("situacao", ""),
    )


def _texto_de(resultado: Any) -> str:
    return "".join(
        parte.text for parte in (resultado.content or []) if getattr(parte, "text", None)
    )


def _descrever(erro: BaseException) -> str:
    folhas = getattr(erro, "exceptions", None)
    if folhas:
        return "; ".join(f"{type(folha).__name__}: {folha}" for folha in folhas)
    return f"{type(erro).__name__}: {erro}"


class Diretorio:
    """Sessão MCP com o diretório. Abre na entrada do `async with` e fecha na saída."""

    def __init__(self, url: str, timeout: float = 15.0) -> None:
        self._url = url
        self._timeout = timeout
        self._pilha: AsyncExitStack | None = None
        self._sessao: ClientSession | None = None

    async def __aenter__(self) -> "Diretorio":
        pilha = AsyncExitStack()
        try:
            leitura, escrita, _ = await pilha.enter_async_context(
                streamablehttp_client(self._url, timeout=self._timeout)
            )
            self._sessao = await pilha.enter_async_context(ClientSession(leitura, escrita))
            await self._sessao.initialize()
        except (Exception, BaseExceptionGroup) as erro:
            await pilha.aclose()
            raise DiretorioIndisponivel(
                f"o diretório em {self._url} não atendeu: {_descrever(erro)}"
            ) from erro
        self._pilha = pilha
        return self

    async def __aexit__(self, *detalhes: object) -> None:
        if self._pilha is not None:
            try:
                await self._pilha.aclose()
            finally:
                self._pilha = None
                self._sessao = None

    async def catalogo(self) -> Catalogo:
        """Times e cargos do diretório, mais os níveis válidos."""
        times = await self._chamar("listar_times", {})
        cargos = await self._chamar("listar_cargos", {})
        return Catalogo(
            times=tuple(_time(time) for time in times.get("times", [])),
            cargos=tuple(
                Cargo(id=cargo["id"], nome=cargo["nome"]) for cargo in cargos.get("cargos", [])
            ),
            niveis=tuple(cargos.get("niveis", [])),
        )

    async def consultar_time(self, nome_ou_id: str) -> Time | None:
        dados = await self._chamar("consultar_time", {"nome_ou_id": nome_ou_id})
        return _time(dados) if dados.get("encontrado") else None

    async def consultar_colaborador(self, nome_ou_email: str) -> Colaborador | None:
        dados = await self._chamar("consultar_colaborador", {"nome_ou_email": nome_ou_email})
        return _colaborador(dados) if dados.get("encontrado") else None

    async def _chamar(self, ferramenta: str, argumentos: dict[str, Any]) -> dict[str, Any]:
        """Chama uma ferramenta do diretório e devolve o dicionário que ela respondeu."""
        sessao = self._sessao
        if sessao is None:
            raise RuntimeError("Diretorio usado fora do `async with`")
        try:
            resultado = await sessao.call_tool(ferramenta, argumentos)
        except (Exception, BaseExceptionGroup) as erro:
            raise DiretorioIndisponivel(
                f"falha ao chamar {ferramenta} no diretório: {_descrever(erro)}"
            ) from erro
        if resultado.isError:
            raise DiretorioIndisponivel(f"{ferramenta} respondeu com erro: {_texto_de(resultado)}")
        dados = resultado.structuredContent
        if isinstance(dados, dict):
            return dados
        try:
            return json.loads(_texto_de(resultado))
        except ValueError as erro:
            raise DiretorioIndisponivel(
                f"{ferramenta} devolveu algo que não é JSON: {_texto_de(resultado)[:200]!r}"
            ) from erro
