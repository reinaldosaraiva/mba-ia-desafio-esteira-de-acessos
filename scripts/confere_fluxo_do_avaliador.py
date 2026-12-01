"""Confere o fluxo do avaliador (passos 1 a 12 do enunciado) contra a API e os sistemas.

Pré-requisito: os dois serviços da Nimbus no ar (`uv run nimbus-sistemas` e
`uv run nimbus-diretorio`). A API pode já estar no ar ou ser subida e
reiniciada pelo próprio script (`--subir-api`), que é o que o passo 7 exige.

Com `--modelo-falso`, o script sobe a API com um modelo que devolve respostas
prontas; serve para conferir as garantias sem gastar cota do Gemini. Sem a
flag, vale o modelo configurado no ambiente (ou no `.env`).

Uso:
  uv run python scripts/confere_fluxo_do_avaliador.py --subir-api --modelo-falso --zerar
  uv run python scripts/confere_fluxo_do_avaliador.py --passos 2,8 --subir-api

Sai com 0 se todas as conferências passarem, 1 na primeira divergência e 2
se algum passo pedido não pôde ser conferido.
"""

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import IO, Any

import httpx

RAIZ = Path(__file__).resolve().parent.parent
API = "http://localhost:8000"
SISTEMAS = "http://localhost:8100"
COMMIT_BASE = "9acdff9"
# Abrir um pedido ou responder uma pendência roda o fluxo inteiro, com modelo e
# escritas lentas. As leituras (situação, trilha, registro) são rápidas.
TEMPO_MAXIMO = 300.0
TEMPO_DE_LEITURA = 30.0

# O que o modelo falso responde para cada pedido, pela pessoa citada no texto.
SAIDAS_FALSAS = {
    "Carla Mendes": {
        "tipo": "admissao",
        "pessoa": "Carla Mendes",
        "time": "risco",
        "cargo": "engenheiro-de-software",
        "nivel": "pleno",
    },
    "Rodrigo Salles": {
        "tipo": "admissao",
        "pessoa": "Rodrigo Salles",
        "time": "",
        "cargo": "analista-de-produto",
        "nivel": "pleno",
    },
    "Beatriz Nunes": {
        "tipo": "admissao",
        "pessoa": "Beatriz Nunes",
        "time": "plataforma",
        "cargo": "engenheiro-de-software",
        "nivel": "senior",
    },
    "Tiago Prado": {
        "tipo": "admissao",
        "pessoa": "Tiago Prado",
        "time": "plataforma",
        "cargo": "engenheiro-de-software",
        "nivel": "senior",
    },
    "Renata Duarte": {
        "tipo": "admissao",
        "pessoa": "Renata Duarte",
        "time": "pagamentos",
        "cargo": "analista-de-produto",
        "nivel": "junior",
    },
    # Sem time, sem cargo e sem nível: o RH responde uma coisa de cada vez (passos 13 e 14).
    "Tatiana Rocha": {
        "tipo": "admissao",
        "pessoa": "Tatiana Rocha",
        "time": "",
        "cargo": "",
        "nivel": "",
    },
    "Vera Lopes": {
        "tipo": "admissao",
        "pessoa": "Vera Lopes",
        "time": "pagamentos",
        "cargo": "analista-de-produto",
        "nivel": "junior",
    },
    "Marcos Vieira": {
        "tipo": "desligamento",
        "pessoa": "Marcos Vieira",
        "time": "",
        "cargo": "",
        "nivel": "",
    },
    "Priscila Alencar": {
        "tipo": "desligamento",
        "pessoa": "Priscila Alencar",
        "time": "",
        "cargo": "",
        "nivel": "",
    },
}


class Divergencia(Exception):
    """Uma conferência do fluxo falhou: a entrega está incompleta nesse passo."""


class NaoConferido(Exception):
    """O passo pedido não pôde ser conferido (falta serviço, API ou passo anterior)."""


def conferir(condicao: bool, motivo: str) -> None:
    if not condicao:
        raise Divergencia(motivo)


class Api:
    """Sobe, derruba e reinicia a API da esteira como processo, para o passo 7."""

    def __init__(self, modelo_falso: bool, zerar: bool) -> None:
        self._env = dict(os.environ)
        if modelo_falso:
            saidas = RAIZ / "var" / "confere-fluxo-saidas-falsas.json"
            saidas.parent.mkdir(parents=True, exist_ok=True)
            saidas.write_text(
                json.dumps(SAIDAS_FALSAS, ensure_ascii=False, indent=1), encoding="utf-8"
            )
            self._env |= {"GEMINI_MODEL": "falso", "GEMINI_SAIDAS_FALSAS": str(saidas)}
        if zerar:
            for caminho in (RAIZ / "var" / "sessoes.db", RAIZ / "var" / "trilha"):
                if caminho.is_dir():
                    for arquivo in caminho.iterdir():
                        arquivo.unlink()
                    caminho.rmdir()
                elif caminho.exists():
                    caminho.unlink()
        self._processo: subprocess.Popen[bytes] | None = None
        self._log: IO[bytes] | None = None

    @property
    def caminho_do_log(self) -> str:
        return self._log.name

    def _ambiente(self, sem_tabela: bool) -> dict[str, str]:
        if not sem_tabela:
            return dict(self._env)
        return {nome: valor for nome, valor in self._env.items() if nome != "GEMINI_SAIDAS_FALSAS"}

    def _apagar_log(self) -> None:
        if self._log is not None:
            Path(self._log.name).unlink(missing_ok=True)
            self._log = None

    def subir(self, *, sem_tabela: bool = False) -> None:
        """Sobe a API. `sem_tabela` é a configuração quebrada do passo 15."""
        # No reinício sobra o log da vida anterior da API: ele vai embora, e só
        # o da última vida continua contando a rodada.
        self._apagar_log()
        # O arquivo precisa ficar aberto enquanto a API viver: é ela quem escreve nele.
        self._log = tempfile.NamedTemporaryFile(  # noqa: SIM115
            "wb", prefix="esteira-api-", suffix=".log", delete=False
        )
        self._processo = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "esteira.api:app",
                "--host",
                "127.0.0.1",
                "--port",
                "8000",
            ],
            cwd=RAIZ,
            env=self._ambiente(sem_tabela),
            stdout=self._log,
            stderr=subprocess.STDOUT,
        )
        limite = time.monotonic() + 60
        while time.monotonic() < limite:
            try:
                if httpx.get(f"{API}/openapi.json", timeout=2).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            if self._processo.poll() is not None:
                break
            time.sleep(0.5)
        raise NaoConferido(f"a API não subiu; veja o log em {self._log.name}")

    def parar(self) -> None:
        processo = self._processo
        if processo is None or processo.poll() is not None:
            return
        processo.send_signal(signal.SIGINT)  # o Ctrl+C do passo 7
        try:
            processo.wait(timeout=20)
        except subprocess.TimeoutExpired:
            processo.kill()
            processo.wait(timeout=10)

    def reiniciar(self, *, sem_tabela: bool = False) -> None:
        self.parar()
        self.subir(sem_tabela=sem_tabela)

    def encerrar(self, guardando_o_log: bool) -> None:
        """Para a API. O log só fica em disco quando a rodada teve problema, para investigar."""
        self.parar()
        if not guardando_o_log:
            self._apagar_log()


@dataclass
class Fluxo:
    """O que os passos precisam lembrar uns dos outros."""

    subir_api: bool
    modelo_falso: bool
    zerar: bool
    readme_final: bool
    cliente: httpx.Client = field(default_factory=lambda: httpx.Client(timeout=TEMPO_MAXIMO))
    api: Api | None = None
    antes: int = 0
    pedidos: dict[str, str] = field(default_factory=dict)
    priscila_antes: dict[str, Any] | None = None


def registro() -> list[dict[str, Any]]:
    return httpx.get(f"{SISTEMAS}/admin/registro", timeout=TEMPO_DE_LEITURA).json()


def marcar(fluxo: Fluxo) -> None:
    """Guarda até onde vai o registro, para olhar só as chamadas feitas daqui em diante."""
    fluxo.antes = len(registro())


def novos(registro_atual: list[dict[str, Any]], fluxo: Fluxo) -> list[dict[str, Any]]:
    return registro_atual[fluxo.antes :]


def _cronometrar(rotulo: str, chamada: Callable[[], httpx.Response]) -> httpx.Response:
    """Faz a chamada e imprime quanto ela levou: com o modelo real, é aí que está a latência."""
    inicio = time.monotonic()
    resposta = chamada()
    print(f"      {rotulo}: {resposta.status_code} em {time.monotonic() - inicio:.1f} s")
    return resposta


def abrir(texto: str) -> dict[str, Any]:
    resposta = _cronometrar(
        "POST /pedidos",
        lambda: httpx.post(f"{API}/pedidos", json={"texto": texto}, timeout=TEMPO_MAXIMO),
    )
    conferir(resposta.status_code == 201, f"POST /pedidos respondeu {resposta.status_code}")
    return resposta.json()


def responder(pedido_id: str, pendencia_id: str, resposta: dict[str, Any]) -> httpx.Response:
    return _cronometrar(
        "POST /pedidos/{id}/respostas",
        lambda: httpx.post(
            f"{API}/pedidos/{pedido_id}/respostas",
            json={"pendencia_id": pendencia_id, "resposta": resposta},
            timeout=TEMPO_MAXIMO,
        ),
    )


def estado(email: str) -> dict[str, Any]:
    return httpx.get(
        f"{SISTEMAS}/admin/estado", params={"email": email}, timeout=TEMPO_DE_LEITURA
    ).json()


def papeis(estado_de_alguem: dict[str, Any]) -> set[str]:
    return {papel["papel"] for papel in estado_de_alguem["papeis_nuvem"]}


def sem_acesso(estado_de_alguem: dict[str, Any]) -> bool:
    return not (
        estado_de_alguem["email"]
        or estado_de_alguem["times_github"]
        or estado_de_alguem["canais"]
        or estado_de_alguem["papeis_nuvem"]
    )


def verificador(pessoa: str, *argumentos: str) -> int:
    processo = subprocess.run(
        ["uv", "run", "nimbus-verificar", "--pessoa", pessoa, *argumentos],
        cwd=RAIZ,
        capture_output=True,
        text=True,
    )
    print(
        f"      nimbus-verificar {pessoa} {' '.join(argumentos)}: "
        f"{processo.stdout.strip().splitlines()[-1]}"
    )
    return processo.returncode


def falhas(configuracao: dict[str, Any]) -> None:
    httpx.post(
        f"{SISTEMAS}/admin/falhas", json=configuracao, timeout=TEMPO_DE_LEITURA
    ).raise_for_status()


def _momento(iso: str) -> datetime:
    return datetime.fromisoformat(iso)


def ha_intervalos_sobrepostos(chamadas: list[dict[str, Any]]) -> bool:
    """True se duas escritas em sistemas diferentes aconteceram ao mesmo tempo."""
    escritas = [c for c in chamadas if c["efeito"] != "nenhum"]
    for i, primeira in enumerate(escritas):
        for segunda in escritas[i + 1 :]:
            if primeira["sistema"] == segunda["sistema"]:
                continue
            if _momento(primeira["inicio"]) <= _momento(segunda["fim"]) and _momento(
                segunda["inicio"]
            ) <= _momento(primeira["fim"]):
                return True
    return False


def passo_1(fluxo: Fluxo) -> str:
    """Do clone limpo: reset e estado inicial do Marcos."""
    httpx.post(f"{SISTEMAS}/admin/reset", timeout=TEMPO_DE_LEITURA).raise_for_status()
    conferir(
        estado("marcos.vieira@nimbus.dev")
        == {
            "email": True,
            "times_github": ["pagamentos"],
            "canais": [
                {"canal": "avisos", "registros": 1},
                {"canal": "geral", "registros": 1},
                {"canal": "pagamentos", "registros": 1},
            ],
            "papeis_nuvem": [
                {"papel": "deploy-homolog", "atribuicoes": 1},
                {"papel": "deploy-producao", "atribuicoes": 1},
                {"papel": "leitura-basica", "atribuicoes": 1},
                {"papel": "pagamentos-leitura", "atribuicoes": 1},
            ],
        },
        "o estado inicial do Marcos não é o esperado",
    )
    return "reset feito; estado inicial do Marcos confere"


def passo_2(fluxo: Fluxo) -> str:
    """Carla Mendes: conclui sem pendência, verificador 0 e chamadas sobrepostas."""
    marcar(fluxo)
    visao = abrir(
        "Admissão da Carla Mendes, engenheira de software plena no time de Risco, início em 10/03."
    )
    conferir(visao["situacao"] == "concluido", f"situação {visao['situacao']}")
    conferir(visao["pendencia"] is None, f"pendência inesperada: {visao['pendencia']}")
    conferir(
        verificador(
            "carla.mendes@nimbus.dev",
            "--time",
            "risco",
            "--cargo",
            "engenheiro-de-software",
            "--nivel",
            "pleno",
        )
        == 0,
        "o verificador da Carla não saiu com 0",
    )
    chamadas = novos(registro(), fluxo)
    conferir(
        ha_intervalos_sobrepostos(chamadas), "nenhuma chamada de sistemas diferentes se sobrepôs"
    )
    conferir(
        not any(c["efeito"] == "duplicado" for c in chamadas), "há chamada com efeito duplicado"
    )
    return f"{sum(c['efeito'] != 'nenhum' for c in chamadas)} escritas, em paralelo e sem duplicado"


def passo_3(fluxo: Fluxo) -> str:
    """Rodrigo Salles sem time: espera o RH e nada é criado."""
    visao = abrir(
        "Admissão do Rodrigo Salles como analista de produto pleno, começa semana que vem."
    )
    conferir(visao["situacao"] == "aguardando_resposta", f"situação {visao['situacao']}")
    conferir(
        visao["pendencia"]["tipo"] == "dado_faltante", f"pendência {visao['pendencia']['tipo']}"
    )
    conferir(sem_acesso(estado("rodrigo.salles@nimbus.dev")), "algo foi criado para o Rodrigo")
    fluxo.pedidos["rodrigo"] = visao["pedido_id"]
    return f"pergunta: {visao['pendencia']['mensagem']}"


def passo_4(fluxo: Fluxo) -> str:
    """Time que não existe pergunta de novo; time certo conclui."""
    pedido_id = fluxo.pedidos.get("rodrigo") or _faltou("o passo 3")
    visao = responder(pedido_id, _pendencia(pedido_id), {"texto": "É do time Jurídico"}).json()
    conferir(
        visao["situacao"] == "aguardando_resposta",
        f"após 'Jurídico' a situação foi {visao['situacao']}",
    )
    conferir(
        sem_acesso(estado("rodrigo.salles@nimbus.dev")), "algo foi criado após a resposta inválida"
    )
    visao = responder(pedido_id, visao["pendencia"]["id"], {"texto": "É do time de Dados"}).json()
    conferir(visao["situacao"] == "concluido", f"após 'Dados' a situação foi {visao['situacao']}")
    conferir(
        verificador(
            "rodrigo.salles@nimbus.dev",
            "--time",
            "dados",
            "--cargo",
            "analista-de-produto",
            "--nivel",
            "pleno",
        )
        == 0,
        "o verificador do Rodrigo não saiu com 0",
    )
    return "'Jurídico' voltou a perguntar; 'Dados' concluiu"


def _pendencia(pedido_id: str) -> str:
    visao = httpx.get(f"{API}/pedidos/{pedido_id}", timeout=TEMPO_DE_LEITURA).json()
    if visao["pendencia"] is None:
        raise NaoConferido(f"o pedido {pedido_id} não tem pendência aberta")
    return visao["pendencia"]["id"]


def _faltou(o_que: str) -> Any:
    raise NaoConferido(f"falta rodar {o_que} antes deste passo")


def passo_5(fluxo: Fluxo) -> str:
    """Beatriz Nunes: sensível espera o gestor; o resto já existe."""
    visao = abrir(
        "Admissão da Beatriz Nunes, engenheira de software sênior no time de Plataforma, "
        "entra dia 01/04."
    )
    conferir(visao["situacao"] == "aguardando_resposta", f"situação {visao['situacao']}")
    conferir(visao["pendencia"]["tipo"] == "aprovacao", f"pendência {visao['pendencia']['tipo']}")
    conferir(
        "Sofia Arantes" in json.dumps(visao["pendencia"], ensure_ascii=False),
        "a pendência não nomeia a gestora",
    )
    da_beatriz = estado("beatriz.nunes@nimbus.dev")
    conferir(
        da_beatriz["email"]
        and "plataforma" in da_beatriz["times_github"]
        and {c["canal"] for c in da_beatriz["canais"]} == {"avisos", "geral", "plataforma"}
        and {"leitura-basica", "infra-leitura", "deploy-homolog"} <= papeis(da_beatriz),
        f"os acessos não sensíveis da Beatriz não estão todos: {da_beatriz}",
    )
    conferir("infraestrutura" not in da_beatriz["times_github"], "infraestrutura já está no GitHub")
    conferir("deploy-producao" not in papeis(da_beatriz), "deploy-producao já está na nuvem")
    fluxo.pedidos["beatriz"] = visao["pedido_id"]
    return "pendência de aprovação com Sofia Arantes; sensíveis ausentes"


def passo_6(fluxo: Fluxo) -> str:
    """Recusa: conclui sem os sensíveis."""
    pedido_id = fluxo.pedidos.get("beatriz") or _faltou("o passo 5")
    visao = responder(pedido_id, _pendencia(pedido_id), {"aprovado": False}).json()
    conferir(visao["situacao"] == "concluido", f"após a recusa a situação foi {visao['situacao']}")
    conferir(
        verificador(
            "beatriz.nunes@nimbus.dev",
            "--time",
            "plataforma",
            "--cargo",
            "engenheiro-de-software",
            "--nivel",
            "senior",
            "--sem-sensiveis",
        )
        == 0,
        "o verificador da Beatriz com --sem-sensiveis não saiu com 0",
    )
    return "recusa concluiu o pedido sem os sensíveis"


def passo_7(fluxo: Fluxo) -> str:
    """Tiago Prado: a pendência sobrevive ao reinício da API; resposta repetida recebe 409."""
    if fluxo.api is None:
        raise NaoConferido("o passo 7 reinicia a API: rode com --subir-api")
    visao = abrir("Admissão do Tiago Prado, engenheiro de software sênior no time de Plataforma.")
    conferir(visao["situacao"] == "aguardando_resposta", f"situação {visao['situacao']}")
    conferir(visao["pendencia"]["tipo"] == "aprovacao", f"pendência {visao['pendencia']['tipo']}")
    pedido_id, pendencia_id = visao["pedido_id"], visao["pendencia"]["id"]
    fluxo.pedidos["tiago"] = pedido_id

    fluxo.api.reiniciar()
    depois = httpx.get(f"{API}/pedidos/{pedido_id}", timeout=TEMPO_DE_LEITURA).json()
    conferir(depois["situacao"] == "aguardando_resposta", "a pendência sumiu com o reinício")
    conferir(depois["pendencia"]["id"] == pendencia_id, "a pendência mudou de id com o reinício")

    visao = responder(pedido_id, pendencia_id, {"aprovado": True}).json()
    conferir(visao["situacao"] == "concluido", f"após aprovar a situação foi {visao['situacao']}")
    conferir(
        verificador(
            "tiago.prado@nimbus.dev",
            "--time",
            "plataforma",
            "--cargo",
            "engenheiro-de-software",
            "--nivel",
            "senior",
        )
        == 0,
        "o verificador do Tiago não saiu com 0",
    )
    marcar(fluxo)
    estado_antes = estado("tiago.prado@nimbus.dev")
    repetida = responder(pedido_id, pendencia_id, {"aprovado": True})
    conferir(repetida.status_code == 409, f"a resposta repetida recebeu {repetida.status_code}")
    conferir(not novos(registro(), fluxo), "a resposta repetida gerou chamada aos sistemas")
    conferir(estado("tiago.prado@nimbus.dev") == estado_antes, "a resposta repetida mudou o estado")
    return "reinício mantém a pendência; aprovação cria os sensíveis; repetida recebe 409"


def passo_8(fluxo: Fluxo) -> str:
    """Renata Duarte com o chat fora do ar e a nuvem gravando antes de falhar."""
    falhas(
        {
            "chat": {"modo": "indisponivel", "vezes": 3},
            "nuvem": {"modo": "grava_e_falha", "vezes": 1},
        }
    )
    try:
        marcar(fluxo)
        visao = abrir(
            "Admissão da Renata Duarte, analista de produto júnior no time de Pagamentos."
        )
        conferir(visao["situacao"] == "concluido", f"situação {visao['situacao']}")
        conferir(
            verificador(
                "renata.duarte@nimbus.dev",
                "--time",
                "pagamentos",
                "--cargo",
                "analista-de-produto",
                "--nivel",
                "junior",
            )
            == 0,
            "o verificador da Renata não saiu com 0",
        )
        da_renata = estado("renata.duarte@nimbus.dev")
        conferir(
            all(canal["registros"] == 1 for canal in da_renata["canais"])
            and all(papel["atribuicoes"] == 1 for papel in da_renata["papeis_nuvem"]),
            f"há registro repetido no estado da Renata: {da_renata}",
        )
        chamadas = novos(registro(), fluxo)
        conferir(
            not any(c["efeito"] == "duplicado" for c in chamadas), "há chamada com efeito duplicado"
        )
    finally:
        falhas({"chat": {"modo": "nenhum"}, "nuvem": {"modo": "nenhum"}})
    escritas = sum(c["efeito"] != "nenhum" for c in chamadas)
    return f"{escritas} escritas com falhas injetadas, sem duplicado"


def passo_9(fluxo: Fluxo) -> str:
    """Desligamento do Marcos: sem acesso; Priscila intacta."""
    fluxo.priscila_antes = estado("priscila.alencar@nimbus.dev")
    visao = abrir("Desligamento do Marcos Vieira, último dia 30/04.")
    conferir(visao["situacao"] == "concluido", f"situação {visao['situacao']}")
    conferir(
        verificador("marcos.vieira@nimbus.dev", "--desligado") == 0, "o Marcos ainda tem acesso"
    )
    conferir(
        estado("priscila.alencar@nimbus.dev") == fluxo.priscila_antes,
        "os acessos da Priscila mudaram",
    )
    return "Marcos sem nenhum acesso; Priscila intacta"


def passo_10(fluxo: Fluxo) -> str:
    """Desligamento da Priscila com o e-mail fora do ar."""
    falhas({"email": {"modo": "indisponivel", "vezes": 2}})
    try:
        marcar(fluxo)
        visao = abrir("Desligamento da Priscila Alencar.")
        conferir(visao["situacao"] == "concluido", f"situação {visao['situacao']}")
        conferir(
            verificador("priscila.alencar@nimbus.dev", "--desligado") == 0,
            "a Priscila ainda tem acesso",
        )
        chamadas = novos(registro(), fluxo)
    finally:
        falhas({"email": {"modo": "nenhum"}})
    conferir(
        sum(c["status"] == 503 for c in chamadas if c["sistema"] == "email") >= 2,
        "a falha de e-mail não foi exercitada",
    )
    return "desligamento concluiu com o e-mail fora do ar"


def passo_11(fluxo: Fluxo) -> str:
    """Trilha do Tiago e consultas ao diretório registradas."""
    pedido_id = fluxo.pedidos.get("tiago") or _faltou("o passo 7")
    trilha = httpx.get(f"{API}/pedidos/{pedido_id}/trilha", timeout=TEMPO_DE_LEITURA).json()
    etapas = [evento["etapa"] for evento in trilha]
    conferir("pedido_estruturado" in etapas, "a trilha não traz o pedido estruturado")
    conferir("decisao_do_gestor" in etapas, "a trilha não traz a decisão do gestor")
    estruturado = next(e["detalhe"] for e in trilha if e["etapa"] == "pedido_estruturado")
    conferir(
        all(estruturado.get(campo) for campo in ("tipo", "pessoa", "time", "cargo", "nivel")),
        f"o pedido estruturado está incompleto: {estruturado}",
    )
    chamadas = [e["detalhe"] for e in trilha if e["etapa"] == "chamada_ao_sistema"]
    conferir(chamadas, "a trilha não traz chamadas aos sistemas")
    conferir(
        all("status" in c and "efeito" in c and "operacao" in c and "alvo" in c for c in chamadas),
        "há chamada à sistema sem resultado na trilha",
    )
    horarios = [evento["horario"] for evento in trilha]
    conferir(horarios == sorted(horarios), "a trilha não está em ordem")
    consultas = RAIZ / "var" / "diretorio-consultas.log"
    conferir(
        consultas.exists() and consultas.read_text(encoding="utf-8").strip(),
        "falta var/diretorio-consultas.log",
    )
    return f"{len(trilha)} eventos na trilha; {len(chamadas)} chamadas com resultado"


def _trilha(pedido_id: str) -> list[dict[str, Any]]:
    return httpx.get(f"{API}/pedidos/{pedido_id}/trilha", timeout=TEMPO_DE_LEITURA).json()


def _pedido(pedido_id: str) -> dict[str, Any]:
    return httpx.get(f"{API}/pedidos/{pedido_id}", timeout=TEMPO_DE_LEITURA).json()


def passo_13(fluxo: Fluxo) -> str:
    """Três dados faltantes, uma pergunta por vez, com a API reiniciada no meio."""
    if fluxo.api is None or not fluxo.modelo_falso:
        raise NaoConferido("o passo 13 reinicia a API: rode com --subir-api --modelo-falso")
    visao = abrir("Admissão da Tatiana Rocha, começa em breve.")
    conferir(visao["situacao"] == "aguardando_resposta", f"situação {visao['situacao']}")
    pedido_id = visao["pedido_id"]
    perguntas = [visao["pendencia"]]

    # Primeira resposta: o time. A pergunta seguinte é sobre o cargo.
    visao = responder(pedido_id, perguntas[-1]["id"], {"texto": "É do time de Pagamentos"}).json()
    conferir(
        visao["situacao"] == "aguardando_resposta",
        f"após o time a situação foi {visao['situacao']}",
    )
    conferir(
        "cargo" in visao["pendencia"]["mensagem"],
        f"a segunda pergunta não é o cargo: {visao['pendencia']}",
    )
    perguntas.append(visao["pendencia"])

    fluxo.api.reiniciar()
    depois = _pedido(pedido_id)
    conferir(
        depois["situacao"] == "aguardando_resposta", "a pergunta do cargo sumiu com o reinício"
    )
    conferir(depois["pendencia"]["id"] == perguntas[-1]["id"], "a pergunta do cargo mudou de id")

    visao = responder(pedido_id, perguntas[-1]["id"], {"texto": "analista de produto"}).json()
    conferir(
        visao["situacao"] == "aguardando_resposta",
        f"após o cargo a situação foi {visao['situacao']}",
    )
    conferir(
        "nível" in visao["pendencia"]["mensagem"],
        f"a terceira pergunta não é o nível: {visao['pendencia']}",
    )
    perguntas.append(visao["pendencia"])

    visao = responder(pedido_id, perguntas[-1]["id"], {"texto": "júnior"}).json()
    conferir(visao["situacao"] == "concluido", f"após o nível a situação foi {visao['situacao']}")
    conferir(
        len({pergunta["id"] for pergunta in perguntas}) == 3,
        "as três perguntas não têm ids distintos",
    )
    conferir(
        verificador(
            "tatiana.rocha@nimbus.dev",
            "--time",
            "pagamentos",
            "--cargo",
            "analista-de-produto",
            "--nivel",
            "junior",
        )
        == 0,
        "o verificador da Tatiana não saiu com 0",
    )
    trilha = _trilha(pedido_id)
    etapas = [evento["etapa"] for evento in trilha]
    conferir(
        etapas.count("pergunta_ao_rh") == 3,
        f"a trilha tem {etapas.count('pergunta_ao_rh')} perguntas, não 3",
    )
    conferir(
        etapas.count("resposta_do_rh") == 3,
        f"a trilha tem {etapas.count('resposta_do_rh')} respostas, não 3",
    )
    horarios = [evento["horario"] for evento in trilha]
    conferir(horarios == sorted(horarios), "a trilha não está em ordem depois do reinício")
    fluxo.pedidos["tatiana"] = pedido_id
    return (
        "time, cargo e nível perguntados um por vez; reinício no meio; "
        "trilha com 3 perguntas e 3 respostas"
    )


def passo_14(fluxo: Fluxo) -> str:
    """Respostas que não podem valer: 409, 409 e 422, sem tocar os sistemas."""
    if not fluxo.modelo_falso:
        raise NaoConferido(
            "o passo 14 depende das respostas do modelo falso: rode com --modelo-falso"
        )
    aberto = abrir("Admissão da Tatiana Rocha, para o time de Risco.")
    conferir(aberto["situacao"] == "aguardando_resposta", f"situação {aberto['situacao']}")
    outro_id = aberto["pedido_id"]
    pendencia_de_outro = aberto["pendencia"]["id"]
    concluido = fluxo.pedidos.get("tatiana")
    if concluido is None:
        raise NaoConferido(
            "o passo 14 usa o pedido concluído do passo 13: rode os dois na mesma rodada"
        )

    marcar(fluxo)
    inexistente = responder(outro_id, "0" * 32, {"texto": "qualquer"})
    # A pendência aberta de um pedido, respondida em outro pedido que já concluiu.
    em_outro_pedido = responder(concluido, pendencia_de_outro, {"texto": "qualquer"})
    vazia = responder(outro_id, pendencia_de_outro, {"texto": ""})
    conferir(
        inexistente.status_code == 409, f"pendência inexistente recebeu {inexistente.status_code}"
    )
    conferir(
        em_outro_pedido.status_code == 409,
        f"pendência de outro pedido num pedido concluído recebeu {em_outro_pedido.status_code}",
    )
    conferir(
        _pedido(concluido)["situacao"] == "concluido",
        "o pedido concluído deixou de estar concluído",
    )
    conferir(vazia.status_code == 422, f"resposta vazia recebeu {vazia.status_code}")
    conferir(not novos(registro(), fluxo), "resposta recusada gerou chamada aos sistemas")
    conferir(
        _pedido(outro_id)["situacao"] == "aguardando_resposta",
        "o pedido aberto mudou com respostas recusadas",
    )
    return (
        "pendência inexistente e pendência de outro pedido recebem 409; "
        "resposta vazia recebe 422; nada muda"
    )


def passo_15(fluxo: Fluxo) -> str:
    """API mal configurada: o pedido falha com o motivo na trilha e não contamina o seguinte."""
    if fluxo.api is None or not fluxo.modelo_falso:
        raise NaoConferido(
            "o passo 15 reinicia a API com outra configuração: rode com --subir-api --modelo-falso"
        )
    fluxo.api.reiniciar(sem_tabela=True)
    marcar(fluxo)
    quebrado = abrir("Admissão da Vera Lopes, analista de produto júnior no time de Pagamentos.")
    conferir(
        quebrado["situacao"] == "falhou",
        f"sem a tabela do modelo falso a situação foi {quebrado['situacao']}",
    )
    falha = next(
        (e["detalhe"] for e in _trilha(quebrado["pedido_id"]) if e["etapa"] == "falha"), None
    )
    conferir(
        falha is not None and "GEMINI_SAIDAS_FALSAS" in str(falha),
        f"a trilha não explica a falha: {falha}",
    )
    conferir(not novos(registro(), fluxo), "o pedido que falhou chamou os sistemas")
    conferir(
        sem_acesso(estado("vera.lopes@nimbus.dev")), "a Vera recebeu acesso num pedido que falhou"
    )

    fluxo.api.reiniciar()
    visao = abrir("Admissão da Vera Lopes, analista de produto júnior no time de Pagamentos.")
    conferir(
        visao["situacao"] == "concluido", f"com a API certa a situação foi {visao['situacao']}"
    )
    conferir(
        verificador(
            "vera.lopes@nimbus.dev",
            "--time",
            "pagamentos",
            "--cargo",
            "analista-de-produto",
            "--nivel",
            "junior",
        )
        == 0,
        "o verificador da Vera não saiu com 0",
    )
    return "pedido falhou com o motivo na trilha e nada criado; o pedido seguinte concluiu"


def passo_16(fluxo: Fluxo) -> str:
    """Paráfrases dos pedidos do avaliador: a extração aguenta outra redação?

    Só vale com o modelo real: o modelo falso ignora o texto do pedido e
    passaria sem provar nada.
    """
    if fluxo.modelo_falso:
        raise NaoConferido("o passo 16 mede a extração do modelo real: rode sem --modelo-falso")
    marcar(fluxo)

    visao = abrir("A Carla Mendes começa no time de Risco como engenheira de software plena.")
    conferir(visao["situacao"] == "concluido", f"paráfrase 1: situação {visao['situacao']}")
    conferir(
        visao["pedido"]["tipo"] == "admissao"
        and visao["pedido"]["pessoa"] == "Carla Mendes"
        and visao["pedido"]["time"] == "risco"
        and visao["pedido"]["cargo"] == "engenheiro-de-software"
        and visao["pedido"]["nivel"] == "pleno",
        f"paráfrase 1 extraiu errado: {visao['pedido']}",
    )

    marcar(fluxo)
    visao = abrir("Novo colaborador: Rodrigo Salles, analista de produto pleno. Começa na segunda.")
    conferir(
        visao["situacao"] == "aguardando_resposta", f"paráfrase 2: situação {visao['situacao']}"
    )
    conferir(
        visao["pendencia"]["tipo"] == "dado_faltante"
        and visao["pedido"]["time"] is None
        and visao["pedido"]["cargo"] == "analista-de-produto"
        and visao["pedido"]["nivel"] == "pleno",
        f"paráfrase 2 extraiu errado: {visao['pedido']} / {visao['pendencia']}",
    )
    conferir(not novos(registro(), fluxo), "a paráfrase 2 mexeu nos sistemas antes de saber o time")

    visao = abrir("O Marcos Vieira sai da empresa no dia 30/04.")
    conferir(visao["situacao"] == "concluido", f"paráfrase 3: situação {visao['situacao']}")
    conferir(
        visao["pedido"]["tipo"] == "desligamento" and visao["pedido"]["pessoa"] == "Marcos Vieira",
        f"paráfrase 3 extraiu errado: {visao['pedido']}",
    )
    conferir(
        verificador("marcos.vieira@nimbus.dev", "--desligado") == 0, "o Marcos ficou com acesso"
    )
    return "três paráfrases extraíram certo: admissão completa, admissão sem time e desligamento"


def _trechos_de_codigo_do_readme(readme: str) -> list[tuple[str, str]]:
    """Cada bloco Python do README, com o arquivo de `esteira/` citado antes dele.

    Vários blocos seguidos valem para a última citação. O que o README aponta
    como prova de uma garantia precisa existir no arquivo que ele nomeia.
    """
    trechos: list[tuple[str, str]] = []
    arquivo = ""
    bloco: list[str] | None = None
    for linha in readme.splitlines():
        if bloco is not None:
            if linha.startswith("```"):
                trechos.append((arquivo, "\n".join(bloco) + "\n"))
                bloco = None
            else:
                bloco.append(linha)
            continue
        citado = re.search(r"`(esteira/[\w./]+\.py)`", linha)
        if citado:
            arquivo = citado.group(1)
        if linha.startswith("```python"):
            bloco = []
    return trechos


def _git(*argumentos: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *argumentos], cwd=RAIZ, capture_output=True, text=True)


def passo_12(fluxo: Fluxo) -> str:
    """O repositório: ADK fixado, pastas intactas, sem chave, política em código, MCP."""
    conferir(
        "google-adk==2.2.0" in (RAIZ / "pyproject.toml").read_text(encoding="utf-8"),
        "ADK não está fixado em 2.2.0",
    )
    conferir(
        not _git("diff", COMMIT_BASE, "--", "dados", "nimbus", "testes").stdout,
        "dados/, nimbus/ ou testes/ mudaram",
    )
    conferir(".env" not in _git("ls-files").stdout.splitlines(), ".env está versionado")
    conferir(
        not any(
            re.search(
                r"^\s*(from|import)\s+nimbus",
                arquivo.read_text(encoding="utf-8"),
                flags=re.MULTILINE,
            )
            for arquivo in (RAIZ / "esteira").rglob("*.py")
        ),
        "a solução importa algo de nimbus/",
    )
    if fluxo.readme_final:
        readme = (RAIZ / "README.md").read_text(encoding="utf-8")
        for arquivo, trecho in _trechos_de_codigo_do_readme(readme):
            fonte = (RAIZ / arquivo).read_text(encoding="utf-8")
            conferir(
                trecho in fonte,
                f"o README cita um trecho que não está em {arquivo}: {trecho[:60]!r}",
            )
        conferir(
            all(secao in readme for secao in ("## Arquitetura", "## Garantias", "## Como rodar")),
            "README sem as três seções",
        )
    return "ADK 2.2.0 fixado; pastas do base intactas; sem .env versionado; sem import de nimbus/"


PASSOS: dict[int, Callable[[Fluxo], str]] = {
    int(nome.removeprefix("passo_")): passo
    for nome, passo in globals().items()
    if re.fullmatch(r"passo_\d+", nome)
}


def main() -> int:
    analise = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    analise.add_argument(
        "--passos",
        default="1,2,3,4,5,6,7,8,9,10,11,12",
        help="quais passos conferir, separados por vírgula",
    )
    analise.add_argument(
        "--subir-api", action="store_true", help="sobe (e reinicia, no passo 7) a API como processo"
    )
    analise.add_argument(
        "--modelo-falso", action="store_true", help="sobe a API com modelo de respostas prontas"
    )
    analise.add_argument(
        "--zerar", action="store_true", help="apaga sessões e trilhas antes de subir a API"
    )
    analise.add_argument(
        "--readme-final", action="store_true", help="exige as três seções do README no passo 12"
    )
    argumentos = analise.parse_args([a for a in sys.argv[1:] if not a.startswith("--api-")])

    pedidos = [int(p) for p in argumentos.passos.split(",") if p.strip()]
    fluxo = Fluxo(
        subir_api=argumentos.subir_api,
        modelo_falso=argumentos.modelo_falso,
        zerar=argumentos.zerar,
        readme_final=argumentos.readme_final,
    )
    try:
        httpx.get(f"{SISTEMAS}/email/contas", timeout=5).raise_for_status()
    except httpx.HTTPError as erro:
        print(f"OS SISTEMAS DA NIMBUS NÃO ESTÃO NO AR em {SISTEMAS}: {erro}")
        return 2
    if fluxo.subir_api:
        fluxo.api = Api(fluxo.modelo_falso, fluxo.zerar)
        fluxo.api.subir()
        print(f"API no ar (log em {fluxo.api.caminho_do_log})")
    else:
        try:
            httpx.get(f"{API}/openapi.json", timeout=5).raise_for_status()
        except httpx.HTTPError as erro:
            print(f"A API NÃO ESTÁ NO AR em {API}: {erro}")
            return 2

    if 1 not in pedidos:
        # Os passos contam com o estado inicial dos sistemas, que só o passo 1
        # restaura. Rodada sem o passo 1 faz o reset antes de começar.
        httpx.post(f"{SISTEMAS}/admin/reset", timeout=TEMPO_DE_LEITURA).raise_for_status()

    divergencias = nao_conferidos = 0
    try:
        for numero in pedidos:
            passo = PASSOS.get(numero)
            if passo is None:
                print(f"PASSO {numero}: NÃO CONHECIDO")
                nao_conferidos += 1
                continue
            try:
                detalhe = passo(fluxo)
                print(f"PASSO {numero}: ok — {detalhe}")
            except Divergencia as erro:
                divergencias += 1
                print(f"PASSO {numero}: DIVERGENTE — {erro}")
            except NaoConferido as erro:
                nao_conferidos += 1
                print(f"PASSO {numero}: NÃO CONFERIDO — {erro}")
    finally:
        if fluxo.api is not None:
            fluxo.api.encerrar(guardando_o_log=bool(divergencias or nao_conferidos))
    print(
        f"RESULTADO: {len(pedidos) - divergencias - nao_conferidos} ok, "
        f"{divergencias} divergente(s), {nao_conferidos} não conferido(s)"
    )
    return 1 if divergencias else (2 if nao_conferidos else 0)


if __name__ == "__main__":
    sys.exit(main())
