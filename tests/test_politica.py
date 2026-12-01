"""A política em código e a regra do e-mail, contra o arquivo real do desafio."""

from pathlib import Path

import pytest

from esteira.politica import Politica, calcular_acessos, email_de

POLITICA = Path(__file__).resolve().parent.parent / "dados" / "politica.json"


@pytest.fixture(scope="module")
def politica() -> Politica:
    return Politica.carregar(POLITICA)


def test_soma_os_tres_blocos_sem_repetir(politica: Politica) -> None:
    acessos = calcular_acessos(politica.bruto, "risco", "pleno")
    assert acessos == {
        "email": True,
        "times_github": ["risco"],
        "canais": ["geral", "avisos", "risco"],
        "papeis_nuvem": ["leitura-basica", "risco-leitura", "deploy-homolog"],
    }


def time_inexistente_nao_recebe_nada_do_time(politica: Politica) -> None:
    acessos = calcular_acessos(politica.bruto, "juridico", "junior")
    assert acessos["times_github"] == []
    assert acessos["canais"] == ["geral", "avisos"]
    assert acessos["papeis_nuvem"] == ["leitura-basica"]


def test_acessos_por_sistema_tem_lista_para_o_email(politica: Politica) -> None:
    assert politica.acessos_de("pagamentos", "junior") == {
        "email": ["conta"],
        "github": ["pagamentos"],
        "chat": ["geral", "avisos", "pagamentos"],
        "nuvem": ["leitura-basica", "pagamentos-leitura"],
    }


def test_sensiveis_se_separam_dos_demais(politica: Politica) -> None:
    acessos = politica.acessos_de("plataforma", "senior")
    normais, sensiveis = politica.separar_sensiveis(acessos)
    assert sensiveis == {
        "email": [],
        "github": ["infraestrutura"],
        "chat": [],
        "nuvem": ["deploy-producao"],
    }
    assert normais == {
        "email": ["conta"],
        "github": ["plataforma"],
        "chat": ["geral", "avisos", "plataforma"],
        "nuvem": ["leitura-basica", "infra-leitura", "deploy-homolog"],
    }


def test_onde_pode_estar_cobre_todos_os_times_e_canais_da_politica(politica: Politica) -> None:
    assert politica.onde_pode_estar() == {
        "email": ["conta"],
        "github": ["pagamentos", "risco", "plataforma", "infraestrutura", "dados"],
        "chat": ["geral", "avisos", "pagamentos", "risco", "plataforma", "dados"],
        "nuvem": [],
    }


@pytest.mark.parametrize(
    ("nome", "email"),
    [
        ("Carla Mendes", "carla.mendes@nimbus.dev"),
        ("Otávio Lins", "otavio.lins@nimbus.dev"),
        ("Maria da Silva Souza", "maria.souza@nimbus.dev"),
        ("Ana-Beatriz Rocha", "ana-beatriz.rocha@nimbus.dev"),
        ("  Rodrigo   Salles ", "rodrigo.salles@nimbus.dev"),
    ],
)
def test_email_de(nome: str, email: str) -> None:
    assert email_de(nome) == email


def test_email_sem_sobrenome_e_erro() -> None:
    with pytest.raises(ValueError, match="nome e sobrenome"):
        email_de("Rodrigo")
