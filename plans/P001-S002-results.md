# P001-S002 - Resultados: fatia vertical com modelo falso

**Verdict:** PASS

Data: 2026-12-01. Harness: pi com `glm-5.4` (provedor zai). Modo 2.x (sem journal).

Goal-check: PASS — a rodada entregou o que `plans/P001-S002.md` pediu: o pacote `esteira/` completo e funcionando de ponta a ponta com modelo falso, a API em `http://localhost:8000`, os quatro sistemas em paralelo com leitura antes da escrita, o desligamento, o script do fluxo do avaliador e os testes. Em relação à diretiva do dono ("use mas/reentry/jev/skill pra desafio"), é a primeira rodada de implementação do desafio, pelos gates do MAS.

## Pendências e o que não está provado

1. **Modelo real não exercitado.** Continua sem `.env` e sem `GEMINI_API_KEY`. Tudo aqui rodou com o modelo falso (`GEMINI_MODEL=falso`). Extração com Gemini, latência e cota ficam para a S004.
2. **`mas-validate` indisponível.** `deepseek-alibaba` e `qwen4-max` falharam com `provider_dispatch_error: alibaba CLI provider error`. A validação cross-provider ficou por conta de dois subagentes nativos em modelo magalu (outro provedor que o harness).
3. **README ainda é o enunciado.** As seções Arquitetura, Garantias e Como rodar são da S004.
4. **Nada enviado ao fork.** O push continua esperando confirmação do dono.
5. **Achados aceitos, não corrigidos** (com motivo em "Disposition"): corpo HTTP sem teto de tamanho; sem prazo total por pedido; dependências do repositório base sem faixa de versão; falha persistente deixa provisão parcial com o pedido `falhou`.
6. **Limite conhecido:** se o modelo devolver um time, cargo ou nível que existe no diretório mas que o RH não escreveu, a conferência em código não tem como perceber. A trilha guarda a extração para conferência humana.

## Evidências por critério de sucesso

| Critério de `plans/P001-S002.md` | Evidência |
|----------------------------------|-----------|
| 1. `uv sync` em cópia limpa com `google-adk 2.2.0` | Cópia em `/tmp/esteira-limpo` (clone local do repositório no commit `9acdff9` mais os arquivos da sessão): `uv sync` sem erro; `uv pip list` mostra `google-adk 2.2.0`, `mcp 1.30.0`, `sqlalchemy 2.1.9` |
| 2. Script nos passos 1, 2, 8, 9 e 10 com modelo falso | `uv run python scripts/confere_fluxo_do_avaliador.py --subir-api --modelo-falso --zerar` → `RESULTADO: 12 ok, 0 divergente(s), 0 não conferido(s)`, código de saída 0, em três execuções: no repositório, na cópia limpa e depois dos ajustes da revisão (cerca de 15 s cada) |
| 3. Intervalos sobrepostos | Passo 2: 8 escritas de e-mail, GitHub, chat e nuvem com `inicio` entre `13:35:45.824` e `13:35:45.827` e `fim` entre `13:35:46.624` e `13:35:46.627` |
| 4. Renata sem duplicado | Passo 8: registro novo com chat 503 três vezes, nuvem 504 uma vez (efeito `criado`), sete escritas válidas; nenhuma chamada com efeito `duplicado`; estado com um registro por canal e uma atribuição por papel |
| 5. Desligamentos | Passos 9 e 10: `nimbus-verificar --desligado` sai com 0 para Marcos e Priscila; estado da Priscila igual antes e depois do passo 9; e-mail 503 duas vezes e 204 na terceira |
| 6. Testes, lint e hooks | `uv run pytest` → 51 passou (41 da solução em `tests/` e 10 do base em `testes/`); `uv run ruff check` e `uv run ruff format --check` sem achado em `esteira`, `tests` e `scripts`; `pre-commit run` sobre o stage e de novo no ato do commit: `ruff check`, `ruff format`, gitleaks, fim de arquivo, espaços, YAML, arquivos grandes e chave privada, todos Passed |
| 7. Repositório íntegro | `git diff 9acdff9 -- dados nimbus testes` vazio; `grep -rnE "^\s*(from\|import)\s+nimbus" esteira scripts tests` sem resultado; `.env` fora de `git ls-files`; `gitleaks dir . --no-banner --redact` → `no leaks found` |
| 8. Results com veredito | este arquivo |
| 9. Commit escopado | seção "Commit" |

Além do pedido do plano, o script conferiu os passos 3 a 7 e 11 (espera humana, reinício da API, 409, trilha), que são o foco da S003: passaram nesta rodada porque o código já os cobre.

## O que foi entregue

- `esteira/`: `configuracao.py`, `politica.py`, `diretorio.py`, `estado.py`, `trilha.py`, `provisionamento.py`, `agente.py`, `fluxo.py`, `pedido.py`, `api.py`.
- `scripts/confere_fluxo_do_avaliador.py`: repete os 12 passos do enunciado, sobe e reinicia a API e sai com código diferente de zero em qualquer divergência.
- `tests/`: 41 testes da lógica pura e do laço de convergência, com os quatro sistemas falsos em memória.
- `pyproject.toml`: `google-adk==2.2.0`, `sqlalchemy[asyncio]>=2,<3`, `ruff` no grupo de desenvolvimento, script `nimbus-api`, `[tool.ruff]`, `modules = ["esteira"]`, `testpaths` com as duas suítes. `uv.lock` atualizado.
- `.env.example` e `.pre-commit-config.yaml`.

## Bugs achados e corrigidos durante a rodada

1. Aresta de junção montada como cadeia: `(*provedores, juncao, concluir)` fez o ADK ler um nó depois do outro e reexecutar em cascata. A trilha mostrou `concluir@1` a `@7`. Corrigido para tupla aninhada; cada nó passa a rodar uma vez.
2. O agente recebia a saída do nó anterior (o catálogo em JSON) no lugar do texto do RH. O primeiro nó agora repassa o texto.
3. `criados` e `revogados` listavam acesso que já existia e lugar onde a pessoa nunca esteve. Agora só entra o que mudou de fato, e a lista aparece enquanto o gestor ainda decide.
4. Arquivo de log temporário da API sobrando a cada reinício do script. Agora só fica quando a rodada tem problema.

## Revisões

**Código** — subagente nativo somente leitura, modelo `magalu-ai/qwen-qwen3.6-27b`, run `4264444e-fb7c-4d0a-a7f1-a9ddf1005c9a`. Não alterou arquivos (`git status` conferido).

**Segurança** — subagente nativo somente leitura, modelo `magalu-ai/qwen3-8-27b-fp8`, run `e2d8f8c2-ba10-477c-bec3-649d7a7d7851`. Sem P0 nem P1. Rodou `gitleaks` e conferiu trilhas e `var/sessoes.db` sem segredo. Não alterou arquivos.

## Jev (esta rodada)

- **Rota:** release `jev-77bd4bed8402`, referência e CLI aprovados, proveniência conferida.
- **Orçamento:** primeira e única chamada da rodada.
- **Alegação escolhida:** a mais central da entrega — "neste módulo, nenhuma escrita nos sistemas acontece sem que, no mesmo laço de convergência, uma leitura logo antes tenha dito que o acesso está em falta". Fonte: `esteira/provisionamento.py` inteiro (arquivo próprio, sem segredo, sem caminho pessoal), `coverage` `complete`.
- **Prévia:** `dry_run` sem erro operacional, `request_sha256` `c46611f4746d8d8c4eb0f5719a5a00b30f57b4287ec1acdeeff32b2509bd0c58`.
- **Despacho:** `execution_status` `completed`, `decision` `supported`, `confidence` 0,93; probabilidades: `supported` 0,95, `contradicted` 0,05; `attempted_calls` 1; 5989 tokens de entrada e 54 de saída (orçamento nominal de 12000, sem estouro); modelo `jev-1.13.0`. Relatório e recibos em `plans/jev/P001-S002-run-001/`; pacote de entrada apagado depois do uso.
- **Disposição:** apoia a leitura que o harness já fazia do laço. É consultivo e não fecha a garantia sozinho: quem fecha são os testes de `tests/test_provisionamento.py` e os passos 8 e 10 do script.

## Conformance (Spec axis)

Subagente nativo somente leitura, modelo `magalu-ai/qwen-qwen3.6-27b`, run `fcd6f195-86c1-4e20-8aa4-a387d4fbdfa5`; base `af7074a` → `e96c0ed`. Não alterou arquivos.

| Grupo de gates | Veredito |
|----------------|----------|
| Critérios de sucesso 1 a 7 e 9 de `plans/P001-S002.md` | PASS |
| Critério de sucesso 8 (este arquivo de resultados) | MISSING no diff de código, porque o arquivo só fecha depois do commit; resolvido neste commit de fechamento |
| Decisões Q1 a Q17 do contrato | PASS |
| Gates 3, 4 e 5 do plano | PASS |
| Gates 1, 2, 6 e 7 do plano | fora desta rodada (S004) |

**Scope creep:** `GEMINI_RACIOCINIO` e `NIMBUS_TENTATIVAS_DESLIGAMENTO` no `.env.example`, além das cinco variáveis de Q17. Registrado como decisão consciente: são os botões de configuração das decisões Q6 (nível de raciocínio) e Q11 (limite maior do desligamento).

**Looks-done-but-wrong:** nenhum.

**Conformance verdict:** PASS, depois de resolvido o único MISSING.

## Disposition (findings & asks)

Achados da revisão de código:

- P1: `_convergir` ignorava `ja_era_membro` e o 200 do chat e podia relatar `criado` onde já existia — fixed: quando a resposta diz que já valia, a situação é `ja_existia` (teste novo em `tests/test_provisionamento.py`).
- P1: nós sensíveis são vazios no desligamento — rejected + razão: é o preço de uma junção única com predecessores que sempre concluem (contrato Q10); o revisor próprio diz que funciona; a trilha mostra a conclusão com resultado vazio.
- P2: `pytest` sem argumentos não achava `tests/` — fixed: `testpaths = ["testes", "tests"]`.
- P2: perguntas respondidas com valor inválido acumulam no estado — rejected + razao: é o histórico de perguntas e respostas que o requisito 7 pede na trilha.
- P2: `NIMBUS_TENTATIVAS_DESLIGAMENTO` fora do `.env.example` — fixed.
- P3: teste sem prefixo `test_` — fixed antes da revisão terminar (o revisor leu a versão anterior).
- P3: chat 200 tratado como criação — fixed junto com o P1.
- P3: `acessos_ate_agora` depende de `evento.output` dos nós de código — accepted + razao: é o comportamento verificado na 2.2.0 e exercitado pelo passo 5 do script; a versão é fixada.
- P3: `jitter=0.0` no nó do agente — accepted + razao: um pedido por vez, espera determinística para o teste.
- Conformance: variáveis de ambiente além de Q17 — accepted + razao: botões de configuração de decisões já congeladas (Q6 e Q11), sem nova decisão.
- Conformance: SC8 ausente do diff de código — fixed: este arquivo vai no commit de fechamento.

Achados da auditoria de segurança:

- P2: resposta do RH sem tamanho máximo — fixed: `max_length` comum ao pedido e à resposta.
- P3: corpo HTTP sem teto de tamanho — accepted + razao: API só em `127.0.0.1`, quem chama é o RH; fica como limite conhecido no README.
- P3: sem prazo total por pedido (60 escritas de até 60 s no desligamento) — accepted + razao: o desligamento tem de insistir; limites são configuração e vão para o README.
- P3: log temporário do script nunca era apagado — fixed.
- P3: dependências do base sem faixa de versão — accepted + razao: são do repositório base e o `uv.lock` é versionado; as novas estão fixadas ou com faixa.
- Pergunta: falha persistente deixa provisão parcial — accepted + razao: o pedido vai para `falhou` e a trilha diz o que foi criado; não há desfazer automático e o enunciado não pede.

`mas-validate` — unavailable: rota do validador fora do ar; registrado acima.

Pedidos ao dono ainda abertos: criar `.env` com `GEMINI_API_KEY` e autorizar o push para o fork.

## Commit

`e96c0ed` na branch `feature/esteira-fatia-vertical`, trazido para `main` com `merge --no-ff`. Cobre só os artefatos desta sessão: `esteira/`, `scripts/`, `tests/`, `.env.example`, `.pre-commit-config.yaml`, `pyproject.toml` e `uv.lock`. Os hooks do pre-commit rodaram no ato do commit: oito Passed. Os results, os recibos do Jev e o plano da S003 vão em um segundo commit de documentação na mesma branch.
