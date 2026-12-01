# P001-S001 - Resultados: pesquisa do ADK 2.2.0, spike e design congelado

**Verdict:** GO

Data: 2026-12-01. Harness: pi com `glm-5.4` (provedor zai). Modo 2.x (sem journal).

Goal-check: PASS — a diretiva verbatim "use mas/reentry/jev/skill pra desafio" pede o desafio feito pelo processo MAS, com reentry e Jev. Esta rodada saiu do enunciado e chegou a design aprovado, árvore de planos registrada e spike que sustenta o design, seguindo `/decide`, `/master`, reentry e a consulta Jev; a implementação é trabalho das sessões seguintes.

## Pendências e o que não está provado

1. **Chave Gemini ausente.** O dono não respondeu à pergunta 3 e não há `.env` na raiz nem `GEMINI_API_KEY` no ambiente. Nenhum modelo real foi chamado. Latência, exatidão da extração e cota são desconhecidas e ficam para a S004.
2. **Prazo não informado.** A pergunta 4 ficou sem resposta; a data-alvo `2026-12-04` do plano continua provisória.
3. **Jev inconclusivo.** A única consulta da rodada devolveu `insufficient` (confiança 0,2). Não confirma nem refuta a alegação; ver "Jev (esta rodada)".
4. **Spike cobre a mecânica, não o produto.** Rodou com modelo falso e sistemas simulados em arquivo, não com os sistemas da Nimbus nem com o ADK dirigido pela API.
5. **`ask` fora do ar.** `ask qwen` e `ask deepseek-alibaba` falharam com `provider_dispatch_error` nesta rodada. A verificação cega foi feita por subagente nativo em modelo de outro provedor.
6. **Limite de uma sessão.** Esta sessão não produziu código da solução, fork pushado nem README; é o combinado no plano.

## Evidências por critério de sucesso

| Critério de `plans/P001-S001.md` | Evidência |
|----------------------------------|-----------|
| 1. Checker com 0 falhas e 0 avisos | `bash ~/.claude/skills/reentry/scripts/check_plans_consistency.sh .` → `Failures: 0`, `Warnings: 0` |
| 2. Spike na 2.2.0 com `DatabaseSessionService` | `plans/spikes/adk2/saida-adk-220-DatabaseSessionService.txt`: A, C e D `concluido`; B1 e B2 `aguardando_resposta`; B3 `aguardando_resposta` com os não sensíveis criados e o sensível ausente; B4 (processo novo) mantém a pendência; B5 `concluido` com o sensível; B6 `http=409`. Em todas as sessões: "repetidas: nenhuma" e cada nó provedor executado 1 vez |
| 3. Verificação cega disposta | `plans/P001-S001.md`, seção "Blind check": 6 divergências, cada uma com disposição |
| 4. Aprovação do dono | Mensagem do dono em 2026-12-01, verbatim: "aprovado pode fazer", resposta à pergunta 1 (design da opção 1 e decisões de §17) e à pergunta 2 (criar o fork). Perguntas 3 e 4 sem resposta |
| 5. Pastas protegidas intactas e sem `.env` versionado | `git diff 9acdff9 -- dados nimbus testes` vazio; `git ls-files` sem `.env` |
| 6. Results com veredito no topo | este arquivo |
| 7. Commit escopado com hash registrado | seção "Commit" abaixo |

## Fatos que sustentam o design

Resumidos em `plans/state_pesquisa-adk.md`: o que foi lido no código-fonte da 2.2.0 (nós, grafo, `RequestInput`, retomada, replay, plugins, esquema de saída, sessões), o resultado do spike nas versões 2.2.0 e 2.15.1, o cliente MCP testado contra o diretório real e o catálogo de modelos Gemini das páginas oficiais.

Decisões tomadas a partir deles, congeladas em `plans/P001-design-contract.md` §17: ADK 2.2.0 fixado (Q1); um `Workflow` como nó raiz e sessões em `DatabaseSessionService` (Q2); agente sem ferramentas com JSON nativo (Q3 e Q4); diretório só por MCP, em código (Q5); política e e-mail em código (Q7 e Q8); espera humana por `RequestInput` com `rerun_on_resume` (Q9); ler antes de escrever em toda escrita (Q11); trilha escrita por plugin e por código (Q13).

## Verificação cega

Verificador: subagente nativo somente leitura, modelo `magalu-ai/qwen-qwen3.6-27b` (provedor magalu, distinto do harness zai), run `9a6df914-dc7f-48ef-b8a7-3d7bb2b853b4`. Entrada: diretiva verbatim e inventário mecânico de 8 paths; o verificador não viu nada de `plans/`. Não alterou nenhum arquivo (`git status` conferido depois).

Resultado: 18 entregáveis re-derivados, todos já previstos no rascunho (1 com ajuste: nome da variável da chave, que virou Q17); 4 rodadas sugeridas, contra 4 do plano, com divisão diferente. Divergências e disposições estão em `plans/P001-S001.md`.

## Jev (esta rodada)

- **Rota:** release `~/.local/share/mas/releases/jev-77bd4bed8402/`, pela referência e pelo CLI aprovados (`python -I mas-harness jev`). Proveniência conferida antes da chamada.
- **Orçamento:** primeira e única chamada da rodada. `jev decide` não existe nessa rota; a complexidade saiu só do checklist.
- **Alegação:** "na tabela Acceptance Gates, cada um dos 12 passos do fluxo do avaliador tem uma linha, e a coluna 'O que prova' dessa linha é suficiente para detectar uma falha nesse passo". Fonte: trechos literais do enunciado (12 passos), de §18 do contrato e dos gates do plano; `coverage` `complete`; pacote inspecionado à mão (sem segredo, sem caminho pessoal) antes de marcar `data_sanitized`.
- **Prévia:** `dry_run`, sem aviso de sanitização, `request_sha256` `b7670e3dcbfee9ee3ddd69c571ddb73a192620c48b318ed6676fce5fe4173cfd`.
- **Despacho:** `execution_status` `completed`, `decision` `insufficient`, `confidence` 0,2; probabilidades: `insufficient` 0,40, `supported` 0,32, `unsupported` 0,18, `contradicted` 0,10; `attempted_calls` 1; 2827 tokens de entrada e 57 de saída; modelo `jev-1.13.0`. Relatório e recibos preservados em `plans/jev/P001-S001-run-001/`. O pacote de entrada foi apagado depois do uso.
- **Disposição:** inconclusivo, sem nova chamada. Na revisão ordinária que se seguiu, a coluna "O que prova" de §18 foi reescrita para nomear, em cada passo, a conferência concreta que o script da Q16 executa; antes, várias linhas citavam só decisões. É refinamento da prova, sem mudança em §17.

## Disposition (findings & asks)

- Achado da verificação cega: variável da chave com nome diferente do que o Google AI Studio usa — fixed (Q17).
- Achado da verificação cega: e-mail com hífen sem regra explícita — fixed (Q8).
- Proposta da verificação cega: agente com modelo real já na primeira rodada de implementação — rejected; sem chave no ambiente, o modelo real depende do dono e fica na S004; modelo falso dá conferência determinística das garantias.
- Jev `insufficient` em §18 — fixed pela reescrita da coluna "O que prova"; a alegação não foi reenviada (orçamento da rodada).
- `mas-harness doctor`: `[tool.ruff]` ausente no `pyproject.toml` — deferred para a S002, que cria a configuração de lint junto com o pacote.
- Pedidos ao dono ainda abertos: criar `.env` com `GEMINI_API_KEY` (sem colar a chave no chat) e informar o prazo real.

## Fork

Criado em 2026-12-01 com autorização do dono: `https://github.com/reinaldosaraiva/mba-ia-desafio-esteira-de-acessos` (público, fork de `devfullcycle/mba-ia-desafio-esteira-de-acessos`, `main`). Remotes: `origin` aponta para o fork, `upstream` para o repositório base. Nada foi enviado ainda; o push pede confirmação do dono.

## Commit

`566c367` na branch `chore/plano-p001-design`, trazido para `main` com `merge --no-ff`. Cobre só os artefatos desta sessão: `plans/`, o bump de versão no `pyproject.toml` e o `uv.lock`. O commit que registra este hash é um segundo commit de documentação na mesma branch.
