"""A convergência "ler, conferir, escrever" do cliente dos sistemas."""

import asyncio

import httpx
import pytest

from esteira.provisionamento import (
    CRIADO,
    JA_ESTAVA_SEM,
    JA_EXISTIA,
    REMOVIDO,
    Espera,
    Sistemas,
    TentativasEsgotadas,
    efeito_estimado,
)
from tests.sistemas_falsos import SistemasFalsos, registro_nulo, sem_espera

EMAIL = "ana.dias@nimbus.dev"


def rodar(corotina):
    return asyncio.run(corotina)


async def cliente(falsos: SistemasFalsos, *, tentativas: int = 5) -> Sistemas:
    sistemas = Sistemas(
        "http://sistemas.test",
        registro=registro_nulo,
        tentativas_max=tentativas,
        tentativas_max_desligamento=tentativas,
        espera=Espera(inicial=0, maxima=0),
        dormir=sem_espera(),
        transporte=falsos.transporte(),
    )
    return await sistemas.__aenter__()


def test_sistema_indisponivel_repete_ate_conseguir() -> None:
    """503 não tem efeito: a próxima leitura vê o acesso em falta e a escrita se repete."""
    falsos = SistemasFalsos()
    falsos.falhas["email"] = [503, 503]

    async def cenario() -> None:
        async with await cliente(falsos) as sistemas:
            resultado = await sistemas.garantir_conta(EMAIL)
        assert (resultado.situacao, resultado.escritas) == (CRIADO, 3)
        assert EMAIL in falsos.contas
        assert len(falsos.escritas_de("email")) == 3

    rodar(cenario())


def test_gravou_antes_de_falhar_nao_escreve_de_novo() -> None:
    """504 com efeito aplicado.

    A leitura seguinte encontra o acesso e nenhuma segunda escrita acontece.
    """
    falsos = SistemasFalsos()
    falsos.falhas["nuvem"] = [504]

    async def cenario() -> None:
        async with await cliente(falsos) as sistemas:
            resultado = await sistemas.garantir_papel(EMAIL, "deploy-producao")
        assert (resultado.situacao, resultado.escritas) == (CRIADO, 1)
        assert [(a["papel"]) for a in falsos.papeis] == ["deploy-producao"]

    rodar(cenario())


def test_acesso_que_ja_existe_nao_recebe_escrita() -> None:
    falsos = SistemasFalsos()
    falsos.contas.add(EMAIL)

    async def cenario() -> None:
        async with await cliente(falsos) as sistemas:
            resultado = await sistemas.garantir_conta(EMAIL)
        assert (resultado.situacao, resultado.escritas) == (JA_EXISTIA, 0)
        assert falsos.escritas == []

    rodar(cenario())


def test_esgota_as_tentativas_e_diz_o_que_ficou_pendente() -> None:
    falsos = SistemasFalsos()
    falsos.falhas["email"] = [503] * 10

    async def cenario() -> None:
        async with await cliente(falsos, tentativas=3) as sistemas:
            with pytest.raises(TentativasEsgotadas) as erro:
                await sistemas.garantir_conta(EMAIL)
        assert (erro.value.sistema, erro.value.alvo, erro.value.escritas) == ("email", EMAIL, 3)

    rodar(cenario())


def test_chat_repete_com_a_mesma_chave_e_nao_dobra_registro() -> None:
    """A chave estável faz a repetição devolver o registro anterior em vez de criar outro."""
    falsos = SistemasFalsos()
    falsos.falhas["chat"] = [503]

    async def cenario() -> None:
        async with await cliente(falsos) as sistemas:
            primeiro = await sistemas.garantir_membro_do_chat(
                "geral", EMAIL, "pedido-1:geral:" + EMAIL
            )
            segundo = await sistemas.garantir_membro_do_chat(
                "geral", EMAIL, "pedido-1:geral:" + EMAIL
            )
        assert (primeiro.situacao, primeiro.escritas, segundo.situacao) == (CRIADO, 2, JA_EXISTIA)
        chaves = {escrita["chave"] for escrita in falsos.escritas_de("chat")}
        assert chaves == {"pedido-1:geral:" + EMAIL}
        assert len(falsos.canais["geral"]) == 1

    rodar(cenario())


def test_chat_repetido_pela_chave_reconhece_o_registro_anterior() -> None:
    """Quando o servidor já gravou com a chave, a repetição responde 200 e não cria registro."""
    falsos = SistemasFalsos()
    falsos.falhas["chat"] = [504]
    chave = "pedido-2:avisos:" + EMAIL

    async def cenario() -> None:
        async with await cliente(falsos) as sistemas:
            await sistemas.garantir_membro_do_chat("avisos", EMAIL, chave)
            await sistemas.garantir_membro_do_chat("avisos", EMAIL, chave)
        assert len(falsos.canais["avisos"]) == 1

    rodar(cenario())


def test_resposta_que_diz_que_ja_valia_vence_a_leitura_de_antes() -> None:
    """Se a própria escrita responde que o acesso já existia, o relato não diz que criou."""
    chamadas: list[str] = []

    def atender(requisicao: httpx.Request) -> httpx.Response:
        chamadas.append(requisicao.method)
        if requisicao.method == "GET":
            return httpx.Response(200, json={"membros": []})
        return httpx.Response(200, json={"ja_era_membro": True})

    async def cenario() -> None:
        sistemas = Sistemas(
            "http://sistemas.test",
            registro=registro_nulo,
            tentativas_max=3,
            tentativas_max_desligamento=3,
            espera=Espera(inicial=0, maxima=0),
            dormir=sem_espera(),
            transporte=httpx.MockTransport(atender),
        )
        async with sistemas:
            resultado = await sistemas.garantir_membro_do_github("risco", EMAIL)
        assert (resultado.situacao, resultado.escritas) == (JA_EXISTIA, 1)
        assert chamadas == ["GET", "PUT"]

    rodar(cenario())


def test_garantir_em_paralelo_cria_todos_os_alvos() -> None:
    falsos = SistemasFalsos()

    async def cenario() -> None:
        async with await cliente(falsos) as sistemas:
            resultados = await sistemas.garantir("nuvem", EMAIL, ["a", "b", "c"], chave="p")
        assert sorted(r.alvo for r in resultados) == [f"{EMAIL}:a", f"{EMAIL}:b", f"{EMAIL}:c"]
        assert len(falsos.papeis) == 3

    rodar(cenario())


def test_revogar_tudo_da_nuvem_parte_das_atribuicoes_existem() -> None:
    falsos = SistemasFalsos()
    falsos.papeis = [
        {"id": "atr-1", "email": EMAIL, "papel": "leitura-basica"},
        {"id": "atr-2", "email": EMAIL, "papel": "deploy-producao"},
        {"id": "atr-3", "email": "outra.pessoa@nimbus.dev", "papel": "leitura-basica"},
    ]

    async def cenario() -> None:
        async with await cliente(falsos) as sistemas:
            resultados = await sistemas.revogar("nuvem", EMAIL, [])
        assert sorted(r.situacao for r in resultados) == [REMOVIDO, REMOVIDO]
        assert falsos.papeis == [
            {"id": "atr-3", "email": "outra.pessoa@nimbus.dev", "papel": "leitura-basica"}
        ]

    rodar(cenario())


def test_revogar_o_que_nao_existe_nao_chega_a_escrever() -> None:
    falsos = SistemasFalsos()

    async def cenario() -> None:
        async with await cliente(falsos) as sistemas:
            resultado = await sistemas.remover_membro_do_github("risco", EMAIL)
        assert (resultado.situacao, resultado.escritas) == (JA_ESTAVA_SEM, 0)
        assert falsos.escritas == []

    rodar(cenario())


def test_revogar_insiste_enquanto_o_sistema_esta_fora_do_ar() -> None:
    falsos = SistemasFalsos()
    falsos.contas.add(EMAIL)
    falsos.falhas["email"] = [503, 503]

    async def cenario() -> None:
        async with await cliente(falsos) as sistemas:
            resultado = await sistemas.remover_conta(EMAIL)
        assert (resultado.situacao, resultado.escritas) == (REMOVIDO, 3)
        assert EMAIL not in falsos.contas

    rodar(cenario())


def test_efeito_estimado_distingue_sem_efeito_de_efeito_desconhecido() -> None:
    assert efeito_estimado(httpx.Response(503, json={})) == "sem_efeito"
    assert efeito_estimado(httpx.Response(504, json={})) == "efeito_desconhecido"
    assert efeito_estimado(httpx.Response(201, json={})) == CRIADO
    assert efeito_estimado(httpx.Response(200, json={"ja_era_membro": False})) == CRIADO
    assert efeito_estimado(httpx.Response(200, json={"ja_era_membro": True})) == JA_EXISTIA
    assert efeito_estimado(httpx.Response(409, json={})) == JA_EXISTIA
    assert efeito_estimado(httpx.Response(204)) == REMOVIDO
    assert efeito_estimado(httpx.Response(404, json={})) == "nao_encontrado"
