"""Configuração da esteira, lida do ambiente e do arquivo `.env`.

Toda variável tem padrão explícito, para a API subir com os serviços da Nimbus
na configuração padrão. A chave do Gemini chega por `GEMINI_API_KEY`, que é o
nome que o Google AI Studio usa; o ADK lê `GOOGLE_API_KEY`, então uma é
repassada para a outra quando a segunda não existe.
"""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parent.parent
DIRETORIO_DADOS = RAIZ / "dados"
DIRETORIO_VAR = RAIZ / "var"

MODELO_PADRAO = "gemini-4-hydrogen"
RACIOCINIO_PADRAO = "low"
MODELO_FALSO = "falso"
TENTATIVAS_PADRAO = 12
TENTATIVAS_PADRAO_DESLIGAMENTO = 60
# O modo `lento` dos sistemas soma milissegundos à espera de cada escrita. Um
# timeout curto transformaria lentidão em falso erro, então cada chamada pode
# durar até um minuto.
TIMEOUT_POR_TENTATIVA = 60.0


@dataclass(frozen=True)
class Configuracao:
    """Tudo o que a esteira precisa para rodar. Imutável: quem recebe, confia.

    `tentativas_max` limita as escritas por acesso numa admissão;
    `tentativas_max_desligamento` é o limite maior com que o desligamento
    insiste, porque acesso de quem saiu é o que mais custa ficar para trás.
    """

    modelo: str
    raciocinio: str
    saidas_falsas: Path | None
    url_sistemas: str
    url_diretorio: str
    tentativas_max: int
    tentativas_max_desligamento: int
    timeout_por_tentativa: float
    caminho_politica: Path
    caminho_sessoes: Path
    diretorio_trilha: Path

    @property
    def usa_modelo_falso(self) -> bool:
        return self.modelo == MODELO_FALSO


def carregar() -> Configuracao:
    """Lê o `.env` da raiz e o ambiente e devolve a configuração validada.

    Repassar a chave do Gemini ao ADK é efeito colateral deliberado: o ADK lê
    a variável direto do ambiente e não aceita a chave por parâmetro.
    """
    load_dotenv(RAIZ / ".env")
    chave = os.environ.get("GEMINI_API_KEY")
    if chave:
        os.environ.setdefault("GOOGLE_API_KEY", chave)

    saidas_falsas = os.environ.get("GEMINI_SAIDAS_FALSAS")
    return Configuracao(
        modelo=os.environ.get("GEMINI_MODEL", MODELO_PADRAO),
        raciocinio=os.environ.get("GEMINI_RACIOCINIO", RACIOCINIO_PADRAO),
        saidas_falsas=Path(saidas_falsas).resolve() if saidas_falsas else None,
        url_sistemas=os.environ.get("NIMBUS_SISTEMAS_URL", "http://localhost:8100"),
        url_diretorio=os.environ.get("NIMBUS_DIRETORIO_URL", "http://localhost:8765/mcp"),
        tentativas_max=_inteiro("NIMBUS_TENTATIVAS_MAX", TENTATIVAS_PADRAO),
        tentativas_max_desligamento=_inteiro(
            "NIMBUS_TENTATIVAS_DESLIGAMENTO", TENTATIVAS_PADRAO_DESLIGAMENTO
        ),
        timeout_por_tentativa=TIMEOUT_POR_TENTATIVA,
        caminho_politica=DIRETORIO_DADOS / "politica.json",
        caminho_sessoes=DIRETORIO_VAR / "sessoes.db",
        diretorio_trilha=DIRETORIO_VAR / "trilha",
    )


def _inteiro(nome: str, padrao: int) -> int:
    """Lê um inteiro positivo do ambiente; valor inválido é erro de configuração."""
    bruto = os.environ.get(nome)
    if bruto is None:
        return padrao
    try:
        valor = int(bruto)
    except ValueError as erro:
        raise ValueError(f"{nome} precisa ser um inteiro, veio {bruto!r}") from erro
    if valor < 1:
        raise ValueError(f"{nome} precisa ser pelo menos 1, veio {valor}")
    return valor
