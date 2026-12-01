"""Política de acessos: o único lugar que decide o que cada pessoa recebe.

A lista de cada pessoa sai de `dados/politica.json`, aplicada em código ao time
e ao nível. Quem lê o pedido não participa: não acrescenta e não remove.
A regra do endereço de e-mail mora aqui pelo mesmo motivo: é regra de negócio,
escrita em código, e não uma escolha de modelo.
"""

import json
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SISTEMAS = ("email", "github", "chat", "nuvem")
CONTA = "conta"
DOMINIO = "@nimbus.dev"

# Nome de cada lista de acessos no arquivo da política, por sistema.
CHAVES_POR_SISTEMA = {
    "email": "email",
    "github": "times_github",
    "chat": "canais",
    "nuvem": "papeis_nuvem",
}


def _sem_repetir(itens: Iterable[str]) -> list[str]:
    """Preserva a ordem de leitura e remove repetições."""
    return list(dict.fromkeys(itens))


def calcular_acessos(politica: dict[str, Any], time: str, nivel: str) -> dict[str, Any]:
    """Soma os três blocos da política para um time e um nível.

    `todos` vale para qualquer pessoa, `por_time[time]` para o time e
    `por_nivel[nivel]` para o nível. O cargo não entra: a política não tem
    bloco por cargo.
    """
    camadas = (
        politica.get("todos", {}),
        politica.get("por_time", {}).get(time, {}),
        politica.get("por_nivel", {}).get(nivel, {}),
    )
    return {
        "email": any(camada.get("email", False) for camada in camadas),
        "times_github": _sem_repetir(
            t for camada in camadas for t in camada.get("times_github", [])
        ),
        "canais": _sem_repetir(c for camada in camadas for c in camada.get("canais", [])),
        "papeis_nuvem": _sem_repetir(
            p for camada in camadas for p in camada.get("papeis_nuvem", [])
        ),
    }


def _por_sistema(acessos: dict[str, Any]) -> dict[str, list[str]]:
    """A mesma lista, com uma chave por sistema e sempre em forma de lista.

    No e-mail a lista guarda a palavra `conta` quando a pessoa recebe conta.
    Assim o restante do código não trata o e-mail como caso especial.
    """
    return {
        "email": [CONTA] if acessos["email"] else [],
        "github": list(acessos["times_github"]),
        "chat": list(acessos["canais"]),
        "nuvem": list(acessos["papeis_nuvem"]),
    }


@dataclass(frozen=True)
class Politica:
    """A política carregada, pronta para responder quem recebe o quê."""

    bruto: dict[str, Any]

    @classmethod
    def carregar(cls, caminho: Path) -> "Politica":
        with caminho.open(encoding="utf-8") as arquivo:
            return cls(bruto=json.load(arquivo))

    def acessos_de(self, time: str, nivel: str) -> dict[str, list[str]]:
        """Acessos por sistema para quem entra num time num nível."""
        return _por_sistema(calcular_acessos(self.bruto, time, nivel))

    def separar_sensiveis(
        self, acessos: dict[str, list[str]]
    ) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
        """Divide os acessos em dois grupos: os que exigem aprovação e os demais.

        Devolve `(normais, sensiveis)` com as mesmas chaves de `acessos`.
        """
        marcados = self.bruto.get("sensiveis", {})
        normais: dict[str, list[str]] = {}
        sensiveis: dict[str, list[str]] = {}
        for sistema, itens in acessos.items():
            if sistema == "email":
                exigem = {CONTA} if marcados.get("email") else set()
            else:
                exigem = set(marcados.get(CHAVES_POR_SISTEMA[sistema], []))
            sensiveis[sistema] = [item for item in itens if item in exigem]
            normais[sistema] = [item for item in itens if item not in exigem]
        return normais, sensiveis

    def onde_pode_estar(self) -> dict[str, list[str]]:
        """Todos os lugares em que a política coloca alguém.

        É o conjunto a revogar num desligamento: qualquer pessoa pode estar em
        qualquer time ou canal que a política mencione, e não só nos do time
        atual dela. Na nuvem a lista é vazia porque lá a revogação parte das
        atribuições que existem, descobertas consultando o sistema.
        """
        por_time = self.bruto.get("por_time", {}).values()
        return {
            "email": [CONTA],
            "github": _sem_repetir(t for bloco in por_time for t in bloco.get("times_github", [])),
            "chat": _sem_repetir(
                c
                for bloco in (self.bruto.get("todos", {}), *por_time)
                for c in bloco.get("canais", [])
            ),
            "nuvem": [],
        }


def email_de(nome: str) -> str:
    """Endereço institucional: primeiro nome e último sobrenome, sem acentos.

    "Otávio Lins" vira "otavio.lins@nimbus.dev". As partículas só caem quando
    estão no meio do nome: "Maria da Silva Souza" vira "maria.souza". O hífen e
    os demais caracteres ficam como estão.
    """
    partes = nome.split()
    if len(partes) < 2:
        raise ValueError(f"para montar o e-mail é preciso nome e sobrenome, veio {nome!r}")
    return f"{_sem_acentos(partes[0])}.{_sem_acentos(partes[-1])}{DOMINIO}"


def _sem_acentos(texto: str) -> str:
    decomposto = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(caractere for caractere in decomposto if not unicodedata.combining(caractere))
