# Acesso na medida: a esteira de acessos da Nimbus

O RH manda um pedido em texto livre. Um agente Gemini lê o pedido, a política de acessos decide o que a pessoa recebe, e o código garante que cada acesso acontece uma vez só. Acesso sensível só entra depois que o gestor do time aprova, e cada pedido deixa uma trilha que se explica depois.

Em uma frase: **o modelo lê o pedido, a política decide o acesso e o código garante que ele aconteça uma vez só.**

## Arquitetura

### Visão geral

```
RH ──POST /pedidos──▶ API (FastAPI, :8000)
                        │  abre uma sessão no ADK e dirige o Runner
                        ▼
                   Workflow (Google ADK 2.2.0)
                        │
   ┌────────────────────┼──────────────────────────────┐
   │ nós de código      │ agente Gemini                 │ espera humana
   │ política, diretório│ só extrai tipo, pessoa,       │ RequestInput para o RH
   │ por MCP, sistemas  │ time, cargo e nível           │ e para o gestor
   └────────────────────┴──────────────────────────────┘
                        │
        e-mail · GitHub · chat · nuvem (em paralelo, leitura antes da escrita)
                        │
                   trilha de auditoria (var/trilha/<pedido>.jsonl)
```

### O grafo do workflow

O grafo fica em `esteira/fluxo.py`, na função `montar_fluxo`. Ele é montado a cada execução com os serviços daquela execução já ligados aos nós; os **nomes dos nós nunca mudam**, porque é por eles que o ADK, na retomada, reconhece o que já rodou.

```
START → consultar_catalogo → leitor_de_pedidos → completar_pedido → calcular_acessos
                                                                     │
                                          (admissão e desligamento)   │
                    ┌──────────────────────┬──────────────────┬───────┴───────┐
                    ▼                      ▼                  ▼               ▼
              prover_email          prover_github        prover_chat     prover_nuvem
                    │                      │                  │               │
                    └──────────────────────┴──────────────────┴───────────────┘
                                                                     │
                                           (só na admissão)          ▼
                                                        aguardar_aprovacao
                                                                     │
                                                    (só depois da decisão do gestor)
                                            ┌────────────────────────┼────────────────────────┐
                                            ▼                        ▼                        ▼
                               prover_github_sensivel     prover_chat_sensivel     prover_nuvem_sensivel
                                            └────────────────────────┼────────────────────────┘
                                                                     ▼
                               os sete provedores → juncao → concluir
```

| Nó | Tipo | O que faz | Por que assim |
|----|------|-----------|---------------|
| `consultar_catalogo` | código | Pega times, cargos e níveis no diretório, por MCP, e repassa o texto do RH | O catálogo entra na instrução do agente sem que ele precise consultar nada; o primeiro nó recebe a mensagem de quem abriu o pedido e só o texto segue adiante |
| `leitor_de_pedidos` | agente Gemini | Transforma o texto do RH em `tipo`, `pessoa`, `time`, `cargo` e `nivel` | É o que um modelo faz bem: ler texto livre. Ele não escolhe acesso |
| `completar_pedido` | código, com espera humana | Confere o pedido contra o diretório e pergunta ao RH o que falta ou não existe | Quem diz se um time existe é o diretório, não o modelo. Uma pergunta por vez, e nada é criado antes da resposta |
| `calcular_acessos` | código | Aplica `dados/politica.json` ao time e ao nível e separa o que é sensível | A lista de acessos sai daqui, nunca do modelo |
| `prover_email`, `prover_github`, `prover_chat`, `prover_nuvem` | código | Criam ou revogam os acessos que não exigem aprovação, cada sistema no seu ramo | Os quatro ramos saem ao mesmo tempo de `calcular_acessos`: é a Garantia 4 |
| `aguardar_aprovacao` | código, com espera humana | Pede a decisão do gestor quando há acesso sensível | Um nó que espera resposta pausa só o próprio ramo: os irmãos dos acessos não sensíveis seguem até o fim (Garantia 2) |
| `prover_github_sensivel`, `prover_chat_sensivel`, `prover_nuvem_sensivel` | código | Criam os acessos sensíveis depois da aprovação | Ficam depois da espera: sem aprovação, recebem lista vazia |
| `juncao` | `JoinNode` | Espera todos os provedores terminarem | O pedido só conclui quando todos os sistemas responderam |
| `concluir` | código | Junta o que cada ramo fez e fecha o pedido | `situacao` só vira `concluido` aqui |

No desligamento, os mesmos nós dos sistemas revogam: cada um recebe todos os lugares em que a política põe alguém (Garantia 5).

### O agente que lê o pedido

`esteira/agente.py` cria um `LlmAgent` em modo de uma rodada, com `output_schema` e `output_key="pedido_bruto"`, **sem ferramentas**. A instrução traz o catálogo do diretório (times, cargos e níveis) e as regras: copiar do pedido, responder o id do catálogo quando o pedido usa um nome dele e deixar vazio o que o pedido não disser.

Por que sem ferramentas: na versão 2.2.0 do ADK, esquema de saída com ferramentas no Gemini via AI Studio desliga o JSON nativo do modelo e troca por uma ferramenta a mais, `set_model_response`. Isso custa mais rodadas e abre espaço para resposta vazia depois de uma chamada de ferramenta. Sem ferramentas o modelo responde uma vez, já no esquema.

Quem confere os dados é o código (`esteira/fluxo.py`, `_conferir`): time, cargo e nível precisam existir no catálogo, a pessoa precisa ter nome e sobrenome, e no desligamento ela precisa estar no diretório. O que não confere vira pergunta ao RH, com o valor que não foi aceito na mensagem.

### O diretório, por MCP

`esteira/diretorio.py` é o cliente do servidor MCP do diretório (`NIMBUS_DIRETORIO_URL`, padrão `http://localhost:8765/mcp`), sobre Streamable HTTP. Cada execução abre uma sessão com `async with Diretorio(url)` e fecha na saída. As ferramentas usadas são `listar_times`, `listar_cargos`, `consultar_time` e `consultar_colaborador`. O arquivo `dados/diretorio.json` nunca é lido pela solução.

O mesmo módulo resolve nomes: `resolver` casa um valor curto (o que vem do pedido) com o id ou o nome do catálogo, e `procurar` acha o termo do catálogo dentro de uma resposta livre do RH ("É do time de Dados"). A comparação ignora maiúsculas e acentos e trata a variação de gênero ("engenheira de software", "plena"). Resposta ambígua ou sem termo conhecido volta como não encontrada, e o RH é perguntado de novo.

### Sessões, espera humana e retomada

As sessões do ADK ficam em SQLite, por `DatabaseSessionService` (`var/sessoes.db`). É a única fonte sobre o pedido: a API monta a resposta a partir dela, por isso a consulta dá o mesmo resultado antes e depois de um reinício.

Um nó que precisa de uma pessoa faz `yield RequestInput(...)` e é declarado com `rerun_on_resume=True`. O ADK grava o pedido como uma chamada de função `adk_request_input` na sessão, o nó fica em espera e os ramos irmãos continuam. A rota `POST /pedidos/{id}/respostas` devolve a resposta como a resposta de função correspondente (`esteira/api.py`, `resposta_de_entrada`) e o Runner retoma a invocação que ficou esperando. Na retomada o workflow relê os eventos da sessão e pula os nós já concluídos.

### A trilha de auditoria

`esteira/trilha.py` guarda um arquivo por pedido em `var/trilha/<pedido_id>.jsonl`, um evento por linha, com `horario`, `etapa` e `detalhe`. Três fontes escrevem nele:

- `PluginTrilha`, um plugin do ADK: `on_event_callback` para as perguntas ao RH, a solicitação de aprovação, a resposta do agente e os erros; `on_user_message_callback` para o que chega de fora, isto é, as respostas do RH e a decisão do gestor (essas mensagens não passam pela callback de evento);
- o cliente dos sistemas, para cada chamada, com sistema, operação, alvo, status, efeito estimado, tentativa e duração;
- os nós de código, para o pedido estruturado, a política aplicada e o fechamento.

### A API

`esteira/api.py` expõe as quatro rotas do contrato. Cada chamada roda o workflow até o pedido concluir ou parar esperando uma pessoa. O Runner fica em uma tarefa protegida por `asyncio.shield`: se quem chamou fecha a conexão no meio, o provisionamento continua, porque interromper uma escrita no meio deixa o pedido pela metade.

O objeto devolvido pelas três rotas de pedido tem sempre cinco campos: `pedido_id`, `situacao` (`aguardando_resposta`, `concluido` ou `falhou`), `pendencia` (`null` quando nada espera), `pedido` (`tipo`, `pessoa`, `time`, `cargo`, `nivel`) e `acessos` (`criados`, `revogados`). Em uma pendência de aprovação vêm também `gestor` e `acessos_sensiveis`.

### Estrutura do repositório

| Caminho | O que é |
|---------|---------|
| `esteira/` | A solução: `api.py`, `agente.py`, `configuracao.py`, `diretorio.py`, `estado.py`, `fluxo.py`, `pedido.py`, `politica.py`, `provisionamento.py`, `trilha.py` |
| `scripts/confere_fluxo_do_avaliador.py` | Repete os 12 passos do enunciado e mais 4 de espera humana e de extração, com conferência mecânica |
| `tests/` | Testes da política e do e-mail, da resolução de nomes contra o catálogo, da conferência do pedido e do laço de convergência com os quatro sistemas falsos em memória |
| `dados/`, `nimbus/`, `testes/` | Mundo externo do desafio, sem alteração; a solução não importa nada de `nimbus/` |
| `plans/` | Processo de trabalho (plano, contrato, resultados das rodadas, evidências) |
| `.env.example` | Nomes das variáveis de ambiente, sem segredo |

### Limitações do ADK encontradas e como foram contornadas

1. **Esquema de saída com ferramentas.** Na 2.2.0, `output_schema` com ferramentas no Gemini via AI Studio troca o JSON nativo por `set_model_response`. Contorno: o agente não tem ferramentas e o código consulta o diretório.
2. **A saída do agente não chega ao plugin como saída de nó.** O Runner zera `event.output` antes das callbacks de plugin quando a mensagem do modelo é a saída do nó. Contorno: o plugin lê o texto da resposta, e o pedido estruturado é gravado de novo pelo nó de código que o valida.
3. **Tupla de provedores na junção.** `(*provedores, juncao, concluir)` lê como cadeia, um nó depois do outro; a junção em leque precisa da tupla aninhada `(tuple(provedores), juncao, concluir)`. A trilha mostrou os nós reexecutando em cascata até o ajuste.
4. **Junção morta.** Nó que só é alcançado pela aprovação nunca conclui no desligamento e a junção nunca dispara. Contorno: os nós sensíveis também recebem a rota do desligamento, sem nada a fazer ali.
5. **`SqliteSessionService` perde uma chave nula do estado depois do reinício** (na 2.2.0). Contorno: sessões em `DatabaseSessionService`.
6. **`yield` não encerra a função do nó.** Quem itera consome o gerador até o fim; todo `yield` de dado precisa de `return` logo depois.
7. **`additionalProperties` no esquema de saída.** O `google-genai` 2.34 (último 2.x; o ADK 2.2.0 exige `<3`) serializa o esquema com nomes em snake_case, e a API do Gemini responde 400 `Unknown name "additional_properties"`. O campo nasce do `extra="forbid"` do Pydantic. Contorno: o esquema de saída (`esteira/estado.py`, `PedidoBruto`) não usa `extra="forbid"`, e `tests/test_estado.py` impede que ele volte.

### Limites conhecidos

- A API escuta só em `127.0.0.1`, sem autenticação e sem teto para o tamanho do corpo: quem chama é o RH, na mesma máquina.
- Cada escrita pode durar até 60 segundos e o desligamento insiste em até 60 escritas por acesso. Num sistema que nunca responde, um desligamento só falha depois disso. Os dois limites são configuração.
- Se um sistema falha até esgotar as tentativas, o pedido termina `falhou` e a trilha diz o que foi criado. Não há desfazer automático.
- A conferência em código garante que time, cargo e nível existem no diretório, não que o RH os escreveu. Se o modelo devolver um valor que existe mas que o pedido não continha, a esteira segue; a trilha guarda a extração para conferência.

## Garantias

Cada garantia aponta o arquivo e o trecho que a implementam. Os trechos são cópias literais do código.

### Garantia 1: quem decide acesso é a política

`esteira/fluxo.py`, nó `calcular_acessos`:

```python
        acessos = servicos.politica.acessos_de(pedido["time"], pedido["nivel"])
        normais, sensiveis = servicos.politica.separar_sensiveis(acessos)
```

`esteira/politica.py`, `calcular_acessos`:

```python
    camadas = (
        politica.get("todos", {}),
        politica.get("por_time", {}).get(time, {}),
        politica.get("por_nivel", {}).get(nivel, {}),
    )
```

Por que não depende do modelo: o agente devolve só cinco textos (`esteira/estado.py`, `PedidoBruto`). O time e o nível que ele devolve são conferidos contra o diretório em `_conferir` antes de chegar aqui, e a lista de acessos é a soma de três blocos do arquivo da política. O modelo não tem campo para acessos e nenhum valor dele entra nos alvos de escrita.

### Garantia 2: nada sensível sem o gestor

`esteira/fluxo.py`, nó `aguardar_aprovacao`:

```python
        resposta = ctx.resume_inputs.get(solicitacao["id"])
        if resposta is None:
            pessoa = ctx.state["pedido"]["pessoa"]
            yield RequestInput(
```

`esteira/fluxo.py`, no provedor sensível:

```python
                if sensivel and not _aprovado(ctx):
                    alvos = []
```

`esteira/api.py`, rota de respostas:

```python
        aberta = next((p for p in pendencias_de(sessao) if p["id"] == corpo.pendencia_id), None)
        if aberta is None:
            return JSONResponse(
                status_code=409,
```

Por que não depende do modelo: a decisão só entra pela resposta do gestor à pendência, validada como `{"aprovado": true}` ou `{"aprovado": false}` (`DecisaoDoGestor`). Sem resposta, o nó sensível recebe lista vazia. Os acessos não sensíveis saem de um ramo irmão e são criados enquanto a espera dura. A resposta repetida recebe 409 porque a pendência já não está aberta.

### Garantia 3: cada acesso acontece uma vez só

`esteira/provisionamento.py`, `_convergir`:

```python
        escritas = 0
        while True:
            if acesso.esta_no_alvo(await self._ler(acesso)):
```

```python
            if escritas >= limite:
                raise TentativasEsgotadas(acesso.sistema, acesso.alvo, escritas)
            escritas += 1
            resposta = await self._escrever(acesso, escritas)
```

`esteira/provisionamento.py`, chat:

```python
                cabecalhos={"Idempotency-Key": chave},
```

Por que não depende do modelo: toda escrita segue ler, conferir, escrever. Um 503 não tem efeito e a próxima leitura ainda vê o acesso em falta; um 504 que gravou antes de falhar é reconhecido pela leitura seguinte e não recebe segunda escrita; uma resposta perdida cai no mesmo caso. O chat recebe uma chave estável por pedido, canal e e-mail; a nuvem, que não tem chave, é protegida só pela leitura.

### Garantia 4: os quatro sistemas em paralelo

`esteira/fluxo.py`, arestas:

```python
            (no_calcular, tuple(provedores.values())),
```

```python
            (tuple(todos_os_provedores), JoinNode(name="juncao"), no_concluir),
```

`esteira/provisionamento.py`, `_reunir`:

```python
    resultados = await asyncio.gather(*chamadas, return_exceptions=True)
```

Por que não depende do modelo: a tupla de provedores abre um ramo por sistema ao mesmo tempo, e dentro de cada ramo os alvos do sistema saem juntos com `asyncio.gather`. A junção só dispara quando todos terminam. No registro (`GET /admin/registro`) as escritas dos quatro sistemas aparecem com `inicio` e `fim` sobrepostos.

### Garantia 5: desligamento não deixa sobra

`esteira/politica.py`, `onde_pode_estar`:

```python
            "github": _sem_repetir(t for bloco in por_time for t in bloco.get("times_github", [])),
```

`esteira/provisionamento.py`, `revogar`:

```python
                for a in await self.atribuicoes(email)
```

Por que não depende do modelo: os alvos são todos os times e canais que a política menciona, a conta de e-mail e as atribuições que estiverem no nome da pessoa. Só o e-mail dessa pessoa é tocado. Se um sistema está fora do ar, a revogação insiste com o limite maior (`NIMBUS_TENTATIVAS_DESLIGAMENTO`).

### Como conferir

```bash
uv run python scripts/confere_fluxo_do_avaliador.py --subir-api --modelo-falso --zerar
```

O script repete os 12 passos do enunciado e mais 4, e sai com código diferente de zero em qualquer divergência:

- 13: três dados faltantes, uma pergunta por vez, com a API reiniciada no meio;
- 14: respostas que não podem valer (pendência de outro pedido, resposta fora da forma);
- 15: API mal configurada: o pedido falha com o motivo na trilha e não contamina o seguinte;
- 16: três paráfrases dos pedidos do avaliador, para medir a extração. Só roda com o modelo real.

Os passos 1 a 15 podem rodar com um modelo de respostas prontas (`--modelo-falso`), para não gastar cota. Com `--readme-final`, o passo 12 exige as três seções deste README e confere que cada bloco de código citado aqui existe no arquivo que ele nomeia.

## Como rodar

### Pré-requisitos

- Python 3.12 ou superior e o [uv](https://docs.astral.sh/uv/).
- Uma chave do Google AI Studio ([criar uma chave](https://aistudio.google.com/apikey)). Confira os limites ativos do seu projeto no próprio AI Studio: no plano gratuito o limite é diário e por modelo.

### Variáveis de ambiente

Copie `.env.example` para `.env` e preencha. O `.env` fica fora do Git.

| Variável | Para quê | Padrão |
|----------|----------|--------|
| `GEMINI_API_KEY` | Chave do Google AI Studio. A esteira repassa ao ADK como `GOOGLE_API_KEY` | obrigatória para o modelo real |
| `GEMINI_MODEL` | Modelo que lê o pedido | `gemini-4-hydrogen` |
| `GEMINI_RACIOCINIO` | Nível de raciocínio do modelo (`minimal`, `low`, `medium`, `high`) | `low` |
| `NIMBUS_SISTEMAS_URL` | Endereço dos quatro sistemas simulados | `http://localhost:8100` |
| `NIMBUS_DIRETORIO_URL` | Endereço do servidor MCP do diretório | `http://localhost:8765/mcp` |
| `NIMBUS_TENTATIVAS_MAX` | Escritas por acesso numa admissão antes de o pedido falhar | `12` |
| `NIMBUS_TENTATIVAS_DESLIGAMENTO` | O mesmo no desligamento, que insiste até concluir | `60` |

Para conferir sem gastar cota, o script usa por conta própria duas variáveis a mais, só no processo da API que ele mesmo sobe: `GEMINI_MODEL=falso` e `GEMINI_SAIDAS_FALSAS`, com o caminho da tabela de respostas prontas. Elas não precisam ir no `.env`.

### Subir os serviços e a API

Na raiz do repositório, em três terminais:

```bash
uv sync
```

```bash
uv run nimbus-sistemas     # sistemas simulados em http://localhost:8100
```

```bash
uv run nimbus-diretorio    # diretório em http://localhost:8765/mcp
```

```bash
uv run nimbus-api          # a esteira em http://localhost:8000
```

Para conferir que a API está no ar:

```bash
curl -s http://localhost:8000/openapi.json | head -c 200
```

### Um pedido de ponta a ponta

```bash
curl -s -X POST http://localhost:8000/pedidos \
  -H 'Content-Type: application/json' \
  -d '{"texto": "Admissão da Carla Mendes, engenheira de software plena no time de Risco, início em 10/03."}'
```

```bash
uv run nimbus-verificar --pessoa carla.mendes@nimbus.dev --time risco --cargo engenheiro-de-software --nivel pleno
```

### O modelo

O padrão é `gemini-4-hydrogen`, com raciocínio no nível baixo e temperatura zero. Para desenvolver sem gastar a cota do modelo da entrega, `gemini-3.5-flash-lite` também tem plano gratuito e serve para a extração. A esteira faz uma chamada ao modelo por pedido, mais as tentativas em caso de erro passageiro.

Medido em 2026-12-01 com `gemini-4-hydrogen`: cada pedido levou de 2 a 7 segundos, e o fluxo do avaliador inteiro (passos 1 a 12 mais as três paráfrases) levou de 40 a 55 segundos. `gemini-3.5-flash-lite` respondeu em cerca de 1 segundo às mesmas extrações. Os dois extraíram certo os pedidos do avaliador e as três paráfrases. O detalhe de cada pedido está nos resultados da rodada de entrega, em `plans/`.

### Testes e verificação

```bash
uv run pytest
```

```bash
uv run python scripts/confere_fluxo_do_avaliador.py --subir-api --modelo-falso --zerar
```

Com o `.env` preenchido, o mesmo script roda com o modelo real, confere este README e mede as paráfrases. Ele imprime quanto cada pedido levou:

```bash
uv run python scripts/confere_fluxo_do_avaliador.py --subir-api --zerar --readme-final --passos 1,2,3,4,5,6,7,8,9,10,11,12,16
```
