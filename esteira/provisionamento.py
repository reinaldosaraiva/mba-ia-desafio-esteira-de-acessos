"""Cliente dos quatro sistemas da Nimbus, com a garantia de uma vez só.

Cada sistema trata a chamada repetida de um jeito: o e-mail recusa com 409, o
GitHub já é idempotente, o chat duplica a menos que receba `Idempotency-Key` e
a nuvem duplica sempre. Em vez de uma regra por sistema, toda escrita segue a
mesma disciplina, em um único lugar (`_convergir`): ler o estado, só escrever
se ele ainda não é o alvo e, diante de erro, repetir a leitura antes de tentar
de novo. Assim um 503 (sem efeito), um 504 (com efeito) e uma resposta perdida
acabam no mesmo lugar: sem acesso faltando e sem acesso dobrado.

O registro em `GET /admin/registro` é quem diz o efeito real de cada chamada.
O rótulo gravado na trilha é o que dá para deduzir da resposta.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx

logger = logging.getLogger("esteira")

CRIADO = "criado"
JA_EXISTIA = "ja_existia"
REMOVIDO = "removido"
JA_ESTAVA_SEM = "ja_estava_sem"

# Nome que o registro dos sistemas dá à consulta de cada um.
CONSULTA_POR_SISTEMA = {
    "email": "listar_contas",
    "github": "listar_membros",
    "chat": "listar_membros",
    "nuvem": "listar_atribuicoes",
}


class LeituraFalhou(RuntimeError):
    """Uma consulta aos sistemas não respondeu como esperado.

    As falhas simuladas não atingem consultas, então isso é inesperado. Sem
    ler não é seguro escrever, e o pedido para em vez de chutar.
    """


class TentativasEsgotadas(RuntimeError):
    """As escritas permitidas acabaram sem o sistema chegar ao estado alvo.

    Carrega o sistema e o alvo pendentes, para a trilha e a mensagem de erro
    dizerem o que ficou faltando.
    """

    def __init__(self, sistema: str, alvo: str, escritas: int) -> None:
        super().__init__(
            f"{sistema} não chegou ao estado pedido para {alvo!r} em {escritas} escrita(s)"
        )
        self.sistema = sistema
        self.alvo = alvo
        self.escritas = escritas


@dataclass(frozen=True)
class Resultado:
    """O que aconteceu com um alvo depois da convergência.

    `situacao` é `criado` ou `ja_existia` para o que passou a existir, e
    `removido` ou `ja_estava_sem` para o que deixou de existir. A diferença é
    o ponto de partida: `ja_existia` e `ja_estava_sem` significam que a
    primeira leitura já encontrou o alvo. `escritas` conta as chamadas de
    escrita feitas; na convergência limpa é 0 ou 1.
    """

    sistema: str
    alvo: str
    situacao: str
    escritas: int


@dataclass(frozen=True)
class Acesso:
    """Um acesso num sistema: como conferir e como escrever.

    O estado alvo é o acesso presente numa criação e ausente numa revogação;
    `esta_no_alvo` responde, a partir do JSON da consulta, se ele já vale.
    """

    sistema: str
    operacao: str
    alvo: str
    consulta: str
    argumentos: dict[str, str]
    esta_no_alvo: Callable[[dict[str, Any]], bool]
    metodo: str
    caminho: str
    sucesso: tuple[int, ...]
    corpo: dict[str, Any] | None = None
    cabecalhos: dict[str, str] | None = None


@dataclass(frozen=True)
class Espera:
    """Recuo exponencial entre escritas: curto, porque cada erro já custou uma chamada lenta."""

    inicial: float = 0.2
    maxima: float = 2.0

    def ate(self, tentativa: int) -> float:
        return min(self.inicial * 2 ** (tentativa - 1), self.maxima)


def efeito_estimado(resposta: httpx.Response) -> str:
    """O efeito que dá para deduzir da resposta, sem consultar o registro dos sistemas.

    Um 503 é "sem efeito" e um 504 é "efeito desconhecido": o sistema pode ter
    gravado antes de responder erro. Quem diz se valeu foi a leitura de antes e
    a de depois, não este rótulo.
    """
    status = resposta.status_code
    if status == 503:
        return "sem_efeito"
    if status >= 500:
        return "efeito_desconhecido"
    if status == 404:
        return "nao_encontrado"
    if status == 409:
        return JA_EXISTIA
    if status == 204:
        return REMOVIDO
    try:
        corpo = resposta.json()
    except ValueError:
        corpo = None
    if isinstance(corpo, dict) and "ja_era_membro" in corpo:
        return JA_EXISTIA if corpo["ja_era_membro"] is True else CRIADO
    if status == 201:
        return CRIADO
    if status == 200:
        # Só o chat com Idempotency-Key responde 200 a uma criação: registro anterior.
        return JA_EXISTIA
    return "resposta_inesperada"


def _codificar(valor: str) -> str:
    return quote(valor, safe="")


def _ms(desde: float) -> int:
    return round((time.perf_counter() - desde) * 1000)


def _no_chat(email: str) -> Callable[[dict[str, Any]], bool]:
    return lambda dados: any(
        registro.get("email") == email for registro in dados.get("registros", [])
    )


def _tem_papel(email: str, papel: str) -> Callable[[dict[str, Any]], bool]:
    return lambda dados: any(
        atribuicao.get("email") == email and atribuicao.get("papel") == papel
        for atribuicao in dados.get("atribuicoes", [])
    )


async def _reunir(chamadas: Sequence[Awaitable[Resultado]]) -> list[Resultado]:
    """Espera todas as corrotinas e só então levanta o primeiro erro que houver.

    Reunir com `return_exceptions` evita que um erro cancele os irmãos no meio
    de uma escrita; cada acesso tem o direito de terminar a sua convergência.
    """
    resultados = await asyncio.gather(*chamadas, return_exceptions=True)
    erros = [item for item in resultados if isinstance(item, BaseException)]
    if erros:
        raise erros[0]
    return list(resultados)


class Sistemas:
    """Cliente HTTP dos quatro sistemas. Aberto em `async with`, um por execução.

    `registro` recebe cada chamada feita, de leitura ou de escrita, para a
    trilha. `dormir` existe para o teste não esperar de verdade.
    """

    def __init__(
        self,
        url: str,
        *,
        registro: Callable[[str, dict[str, Any]], Awaitable[None]],
        tentativas_max: int,
        tentativas_max_desligamento: int,
        timeout: float = 60.0,
        espera: Espera | None = None,
        dormir: Callable[[float], Awaitable[None]] | None = None,
        transporte: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._url = url.rstrip("/")
        self._registro = registro
        self._tentativas_max = tentativas_max
        self._tentativas_max_desligamento = tentativas_max_desligamento
        self._espera = espera or Espera()
        self._dormir = dormir or asyncio.sleep
        self._cliente = httpx.AsyncClient(base_url=self._url, timeout=timeout, transport=transporte)

    async def __aenter__(self) -> "Sistemas":
        return self

    async def __aexit__(self, *detalhes: object) -> None:
        await self._cliente.aclose()

    # ------------------------------------------------------- o que o fluxo chama

    async def garantir(
        self, sistema: str, email: str, alvos: Sequence[str], *, chave: str
    ) -> list[Resultado]:
        """Cria, em paralelo, os acessos de um sistema que ainda não existem.

        `chave` é a base da `Idempotency-Key` do chat: um valor estável por
        pedido, canal e e-mail, para a chamada repetida devolver o registro
        anterior em vez de criar outro.
        """
        if sistema == "email":
            chamadas = [self.garantir_conta(email)] if alvos else []
        elif sistema == "github":
            chamadas = [self.garantir_membro_do_github(time, email) for time in alvos]
        elif sistema == "chat":
            chamadas = [
                self.garantir_membro_do_chat(canal, email, f"{chave}:{canal}:{email}")
                for canal in alvos
            ]
        elif sistema == "nuvem":
            chamadas = [self.garantir_papel(email, papel) for papel in alvos]
        else:
            raise ValueError(f"sistema desconhecido: {sistema!r}")
        return await _reunir(chamadas)

    async def revogar(self, sistema: str, email: str, alvos: Sequence[str]) -> list[Resultado]:
        """Remove, em paralelo, os acessos de uma pessoa.

        Na nuvem a lista de alvos é descoberta consultando as atribuições que
        estão no nome dela.
        """
        if sistema == "email":
            chamadas = [self.remover_conta(email)]
        elif sistema == "github":
            chamadas = [self.remover_membro_do_github(time, email) for time in alvos]
        elif sistema == "chat":
            chamadas = [self.remover_membro_do_chat(canal, email) for canal in alvos]
        elif sistema == "nuvem":
            chamadas = [
                self._remover_atribuicao(email, a["id"], a["papel"])
                for a in await self.atribuicoes(email)
            ]
        else:
            raise ValueError(f"sistema desconhecido: {sistema!r}")
        return await _reunir(chamadas)

    # ------------------------------------------------------- e-mail

    async def garantir_conta(self, email: str) -> Resultado:
        """Cria a conta de e-mail se ainda não existe. Um 409 conta como existir."""
        return await self._convergir(
            Acesso(
                sistema="email",
                operacao="criar_conta",
                alvo=email,
                consulta="/email/contas",
                argumentos={},
                esta_no_alvo=lambda dados: email in dados.get("contas", []),
                metodo="POST",
                caminho="/email/contas",
                sucesso=(201, 409),
                corpo={"email": email},
            ),
            se_escreveu=CRIADO,
            se_ja_valia=JA_EXISTIA,
            limite=self._tentativas_max,
        )

    async def remover_conta(self, email: str) -> Resultado:
        """Remove a conta de e-mail. Um 404 conta como já removida."""
        return await self._convergir(
            Acesso(
                sistema="email",
                operacao="remover_conta",
                alvo=email,
                consulta="/email/contas",
                argumentos={},
                esta_no_alvo=lambda dados: email not in dados.get("contas", []),
                metodo="DELETE",
                caminho=f"/email/contas/{_codificar(email)}",
                sucesso=(204, 404),
            ),
            se_escreveu=REMOVIDO,
            se_ja_valia=JA_ESTAVA_SEM,
            limite=self._tentativas_max_desligamento,
        )

    # ------------------------------------------------------- GitHub

    async def garantir_membro_do_github(self, time: str, email: str) -> Resultado:
        """Põe a pessoa no time do GitHub. O PUT é idempotente por natureza."""
        return await self._convergir(
            Acesso(
                sistema="github",
                operacao="adicionar_membro",
                alvo=f"{time}:{email}",
                consulta=f"/github/times/{_codificar(time)}/membros",
                argumentos={},
                esta_no_alvo=lambda dados: email in dados.get("membros", []),
                metodo="PUT",
                caminho=f"/github/times/{_codificar(time)}/membros/{_codificar(email)}",
                sucesso=(200,),
            ),
            se_escreveu=CRIADO,
            se_ja_valia=JA_EXISTIA,
            limite=self._tentativas_max,
        )

    async def remover_membro_do_github(self, time: str, email: str) -> Resultado:
        """Tira a pessoa do time do GitHub. O DELETE responde 204 mesmo se ela já não estava."""
        return await self._convergir(
            Acesso(
                sistema="github",
                operacao="remover_membro",
                alvo=f"{time}:{email}",
                consulta=f"/github/times/{_codificar(time)}/membros",
                argumentos={},
                esta_no_alvo=lambda dados: email not in dados.get("membros", []),
                metodo="DELETE",
                caminho=f"/github/times/{_codificar(time)}/membros/{_codificar(email)}",
                sucesso=(204,),
            ),
            se_escreveu=REMOVIDO,
            se_ja_valia=JA_ESTAVA_SEM,
            limite=self._tentativas_max_desligamento,
        )

    # ------------------------------------------------------- chat

    async def garantir_membro_do_chat(self, canal: str, email: str, chave: str) -> Resultado:
        """Põe a pessoa no canal do chat com a `Idempotency-Key` estável."""
        return await self._convergir(
            Acesso(
                sistema="chat",
                operacao="adicionar_membro",
                alvo=f"{canal}:{email}",
                consulta=f"/chat/canais/{_codificar(canal)}/membros",
                argumentos={},
                esta_no_alvo=_no_chat(email),
                metodo="POST",
                caminho=f"/chat/canais/{_codificar(canal)}/membros",
                sucesso=(201, 200),
                corpo={"email": email},
                cabecalhos={"Idempotency-Key": chave},
            ),
            se_escreveu=CRIADO,
            se_ja_valia=JA_EXISTIA,
            limite=self._tentativas_max,
        )

    async def remover_membro_do_chat(self, canal: str, email: str) -> Resultado:
        """Tira a pessoa do canal, inclusive os registros repetidos que porventura existam."""
        return await self._convergir(
            Acesso(
                sistema="chat",
                operacao="remover_membro",
                alvo=f"{canal}:{email}",
                consulta=f"/chat/canais/{_codificar(canal)}/membros",
                argumentos={},
                esta_no_alvo=lambda dados: not _no_chat(email)(dados),
                metodo="DELETE",
                caminho=f"/chat/canais/{_codificar(canal)}/membros/{_codificar(email)}",
                sucesso=(204,),
            ),
            se_escreveu=REMOVIDO,
            se_ja_valia=JA_ESTAVA_SEM,
            limite=self._tentativas_max_desligamento,
        )

    # ------------------------------------------------------- nuvem

    async def garantir_papel(self, email: str, papel: str) -> Resultado:
        """Atribui o papel na nuvem. Sem chave de idempotência: a leitura é a única defesa."""
        return await self._convergir(
            Acesso(
                sistema="nuvem",
                operacao="atribuir_papel",
                alvo=f"{email}:{papel}",
                consulta="/nuvem/papeis",
                argumentos={"email": email},
                esta_no_alvo=_tem_papel(email, papel),
                metodo="POST",
                caminho="/nuvem/papeis",
                sucesso=(201,),
                corpo={"email": email, "papel": papel},
            ),
            se_escreveu=CRIADO,
            se_ja_valia=JA_EXISTIA,
            limite=self._tentativas_max,
        )

    async def _remover_atribuicao(self, email: str, id_: str, papel: str) -> Resultado:
        """Remove uma atribuição pelo id. Um 404 conta como já removida."""
        return await self._convergir(
            Acesso(
                sistema="nuvem",
                operacao="remover_atribuicao",
                alvo=f"{email}:{papel}",
                consulta="/nuvem/papeis",
                argumentos={"email": email},
                esta_no_alvo=lambda dados: (
                    id_ not in {a.get("id") for a in dados.get("atribuicoes", [])}
                ),
                metodo="DELETE",
                caminho=f"/nuvem/papeis/{_codificar(id_)}",
                sucesso=(204, 404),
            ),
            se_escreveu=REMOVIDO,
            se_ja_valia=JA_ESTAVA_SEM,
            limite=self._tentativas_max_desligamento,
        )

    async def atribuicoes(self, email: str) -> list[dict[str, Any]]:
        """As atribuições que estão no nome da pessoa, como a nuvem as devolve."""
        dados = await self._ler(
            Acesso(
                sistema="nuvem",
                operacao="remover_atribuicao",
                alvo=email,
                consulta="/nuvem/papeis",
                argumentos={"email": email},
                esta_no_alvo=lambda _: True,
                metodo="GET",
                caminho="/nuvem/papeis",
                sucesso=(200,),
            )
        )
        return list(dados.get("atribuicoes", []))

    # ------------------------------------------------------- o laço de convergência

    async def _convergir(
        self,
        acesso: Acesso,
        *,
        se_escreveu: str,
        se_ja_valia: str,
        limite: int,
    ) -> Resultado:
        """Leva o sistema ao estado alvo: ler, escrever se precisar, ler de novo antes de repetir.

        Depois de `limite` escritas sem o sistema confirmar o alvo, levanta
        `TentativasEsgotadas`. Uma escrita seguida de erro que acabou valendo
        (o 504 que gravou antes de falhar) é reconhecida pela leitura seguinte.
        """
        escritas = 0
        while True:
            if acesso.esta_no_alvo(await self._ler(acesso)):
                return Resultado(
                    acesso.sistema,
                    acesso.alvo,
                    se_ja_valia if escritas == 0 else se_escreveu,
                    escritas,
                )
            if escritas >= limite:
                raise TentativasEsgotadas(acesso.sistema, acesso.alvo, escritas)
            escritas += 1
            resposta = await self._escrever(acesso, escritas)
            if resposta is not None and resposta.status_code in acesso.sucesso:
                # A leitura de antes disse que faltava; se ainda assim a resposta
                # diz que já valia (409, `ja_era_membro`, chat com chave
                # repetida), foi outra escrita que criou, e o relato segue a resposta.
                situacao = se_ja_valia if efeito_estimado(resposta) == JA_EXISTIA else se_escreveu
                return Resultado(acesso.sistema, acesso.alvo, situacao, escritas)
            logger.warning(
                "%s: escrita %d de %d para %r não confirmou o alvo (status %s); "
                "voltando a consultar antes de repetir",
                acesso.sistema,
                escritas,
                limite,
                acesso.alvo,
                None if resposta is None else resposta.status_code,
            )
            await self._dormir(self._espera.ate(escritas))

    async def _ler(self, acesso: Acesso) -> dict[str, Any]:
        """Consulta o sistema e devolve o JSON. Consulta que falha para o pedido."""
        try:
            resposta = await self._chamar(
                "GET", acesso.consulta, acesso, 0, params=acesso.argumentos
            )
        except httpx.HTTPError as erro:
            raise LeituraFalhou(
                f"{acesso.sistema} não respondeu à consulta em {acesso.consulta}: "
                f"{type(erro).__name__}: {erro}"
            ) from erro
        if resposta.status_code != 200:
            raise LeituraFalhou(
                f"{acesso.sistema} respondeu {resposta.status_code} à consulta em {acesso.consulta}"
            )
        dados = resposta.json()
        if not isinstance(dados, dict):
            raise LeituraFalhou(f"{acesso.sistema} devolveu JSON inesperado em {acesso.consulta}")
        return dados

    async def _escrever(self, acesso: Acesso, tentativa: int) -> httpx.Response | None:
        """Faz uma escrita.

        Resposta perdida devolve `None`, que o laço trata como não confirmada.
        """
        try:
            return await self._chamar(
                acesso.metodo,
                acesso.caminho,
                acesso,
                tentativa,
                json=acesso.corpo,
                headers=acesso.cabecalhos,
            )
        except httpx.HTTPError as erro:
            logger.warning(
                "%s: %s em %s sem resposta (%s: %s)",
                acesso.sistema,
                acesso.metodo,
                acesso.caminho,
                type(erro).__name__,
                erro,
            )
            return None

    async def _chamar(
        self,
        metodo: str,
        caminho: str,
        acesso: Acesso,
        tentativa: int,
        **opcoes: Any,
    ) -> httpx.Response:
        """Faz uma chamada HTTP e deixa cada uma na trilha, com status, efeito e duração.

        Erro de transporte também fica na trilha e segue para cima, para quem
        chamou decidir se é erro de leitura ou de escrita.
        """
        consulta = metodo == "GET"
        inicio = time.perf_counter()
        detalhe: dict[str, Any] = {
            "sistema": acesso.sistema,
            "operacao": CONSULTA_POR_SISTEMA[acesso.sistema] if consulta else acesso.operacao,
            "alvo": acesso.alvo,
            "tentativa": tentativa,
        }
        try:
            resposta = await self._cliente.request(metodo, caminho, **opcoes)
        except httpx.HTTPError as erro:
            detalhe.update(
                status=None, efeito="sem_resposta", erro=f"{type(erro).__name__}: {erro}"
            )
            await self._registro("chamada_ao_sistema", detalhe | {"duracao_ms": _ms(inicio)})
            raise
        detalhe.update(
            status=resposta.status_code, efeito="nenhum" if consulta else efeito_estimado(resposta)
        )
        await self._registro("chamada_ao_sistema", detalhe | {"duracao_ms": _ms(inicio)})
        return resposta
