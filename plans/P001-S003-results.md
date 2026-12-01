# P001-S003 - Resultados: espera humana, retomada, 409 e trilha de auditoria

**Verdict:** PASS

Data: 2026-12-01. Harness: pi com `glm-5.4` (provedor zai). Modo 2.x (sem journal).

Goal-check: PASS — a rodada provou, com conferência mecânica, a espera humana, a retomada depois do reinício, o 409 e a trilha em três situações fora do roteiro do avaliador (passos 13, 14 e 15 do script). O produto não precisou de correção: só o script de conferência mudou. Em relação à diretiva do dono ("use mas/reentry/jev/skill pra desafio"), é a conferência dedicada das Garantias 2 e 3 do lado humano.

## Pendências e o que não está provado

1. **Modelo real continua sem exercício.** Sem `.env` e sem chave; tudo rodou com o modelo falso. Fica para a S004.
2. **`mas-validate` não foi tentado nesta rodada.** A rota do validador falhou nas duas tentativas da rodada anterior (`provider_dispatch_error: alibaba CLI provider error`); não há sinal de que tenha voltado. A revisão cross-provider ficou com dois subagentes nativos em modelo magalu.
3. **Jev não foi chamado nesta rodada.** Considerado no fechamento: as alegações da rodada são fatos mecânicos (códigos de saída, contagens na trilha) resolvidos localmente, sem ambiguidade semântica que justifique a chamada.
4. **O 422 não está no contrato do enunciado.** O contrato lista 200, 404 e 409. Resposta fora da forma recebe 422, o padrão do FastAPI; é escolha desta solução e está documentada no README.
5. **README e fork continuam pendentes** (S004). Nada foi enviado ao fork.

## Evidências por critério de sucesso

| Critério de `plans/P001-S003.md` | Evidência |
|----------------------------------|-----------|
| 1. `--passos 13,14,15` sai com 0 | `uv run python scripts/confere_fluxo_do_avaliador.py --subir-api --modelo-falso --zerar --passos 13,14,15` → `RESULTADO: 3 ok, 0 divergente(s), 0 não conferido(s)`, código de saída 0, no repositório e na cópia limpa `/tmp/esteira-limpo` |
| 2. Passo 13: três perguntas e três respostas, em ordem, verificador 0 | Tatiana Rocha sem time, cargo e nível: perguntas na ordem time, cargo e nível, com ids distintos; a API foi reiniciada entre a primeira e a segunda resposta e a pergunta do cargo continuou com o mesmo id; trilha com 3 `pergunta_ao_rh` e 3 `resposta_do_rh`, horários em ordem; `nimbus-verificar` da Tatiana com time pagamentos, cargo analista-de-produto e nível junior saiu com 0 |
| 3. Passo 14: 409, 409 e 422, registro sem crescer | Pendência inexistente → 409; pendência aberta de um pedido respondida no pedido concluído do passo 13 → 409, e o pedido seguiu `concluido`; resposta vazia → 422; o registro dos sistemas não cresceu e o pedido aberto seguiu `aguardando_resposta` |
| 4. Passo 15: falha explicada, nada criado, pedido seguinte conclui | API levantada com `GEMINI_MODEL=falso` sem a tabela: pedido da Vera Lopes `falhou`, trilha com a etapa `falha` citando `GEMINI_SAIDAS_FALSAS`, nenhuma chamada aos sistemas, Vera sem acesso; API levantada de novo configurada: o pedido seguinte concluiu e o verificador saiu com 0 |
| 5. Testes, lint e hooks | `uv run pytest` → 51 passou; `uv run ruff check` e `uv run ruff format --check` sem achado em `esteira`, `tests` e `scripts`; `pre-commit run` sobre o stage: oito hooks Passed |
| 6. Passos 1 a 12 continuam saindo com 0 | Rodada de 1 a 15 no repositório e na cópia limpa: `15 ok, 0 divergente(s), 0 não conferido(s)` |
| 7. Results com veredito | este arquivo |
| 8. Commit escopado | seção "Commit" |

## O que foi entregue

- `scripts/confere_fluxo_do_avaliador.py`: passos 13 (dado faltante em cascata com reinício da API no meio), 14 (respostas que não podem valer) e 15 (API mal configurada) e a variante `Api.subir(sem_tabela=True)`.
- Correção no próprio script: rodada sem o passo 1 agora faz o reset dos sistemas antes de começar. Os passos contam com o estado inicial, e a primeira versão dos passos 13 a 15 falhava quando rodava sozinha.

## O que a conferência mostrou sobre o produto

Nada precisou mudar em `esteira/`. Os três comportamentos que o roteiro do avaliador não exercita já valiam:

- a retomada depois do reinício vale para qualquer pergunta ao RH, não só para a aprovação do gestor;
- uma resposta que não pode valer é recusada antes de chegar ao Runner, sem chamada aos sistemas;
- um pedido que falha por configuração termina `falhou` com o motivo na trilha e não contamina o pedido seguinte.

## Revisões

**Código** — subagente nativo somente leitura, modelo `magalu-ai/qwen-qwen3.6-27b`, run `dba38e69-bb58-4cce-93f4-ff9a14b76ea1`. Não alterou arquivos.

**Conformidade (Spec axis)** — subagente nativo somente leitura, modelo `magalu-ai/qwen3-8-27b-fp8`, run `9b317fa7-9858-46d4-aa32-33b62ab186f1`, base `a5e1267` → diff desta rodada. Veredito **PASS (0 MISSING)**: as três decisões de implementação e os resultados exigidos do plano, PASS; os critérios que dependem de execução marcados como conferência do harness, que está na tabela acima. Scope creep: nenhum.

A auditoria de segurança não foi repetida: `esteira/` não mudou e a auditoria de `P001-S002` continua valendo para o produto.

## Disposition (findings & asks)

Achados da revisão de código:

- P1: o passo 14 afirmava conferir "pendência de outro pedido no pedido concluído" sem provar que o pedido estava concluído — fixed: o passo confere a situação antes de enviar a resposta e depois dela, e exige o passo 13 na mesma rodada (sem ele, responde NÃO CONFERIDO em vez de pular em silêncio).
- P2: tempos de leitura ora 300 s ora um literal 30 s — fixed: constante `TEMPO_DE_LEITURA`, usada nas dez leituras do script.
- P3: `Api._ambiente` devolvia o dicionário sem cópia — fixed: devolve cópia.
- Pergunta: o passo 13 assume a ordem time, cargo e nível — accepted + razao: a ordem é do código (`_conferir` em `esteira/fluxo.py`), não do modelo.
- Pergunta: o modelo falso ignora o texto do pedido — accepted + razao: é o desenho do modelo falso, que existe para não gastar cota.

Notas da conformidade:

- Passo 14 funde os dois 409 do plano numa chamada — accepted + razao: a mesma chamada cobre as duas propriedades; o 409 de id inexistente é conferido à parte.
- 422 fora do contrato do enunciado — accepted + razao: resposta fora da forma não tem código previsto; 422 é o padrão do FastAPI e está no README.

Pedidos ao dono ainda abertos: criar `.env` com `GEMINI_API_KEY` e autorizar o push para o fork.

## Commit

`f9b77bc` na branch `feature/esteira-espera-humana`, trazido para `main` com `merge --no-ff`. Cobre só os artefatos desta sessão: `scripts/confere_fluxo_do_avaliador.py`, o bump de versão no `pyproject.toml` e o `uv.lock`. Os hooks do pre-commit rodaram no ato do commit. Os results e o plano da S004 vão em um segundo commit de documentação na mesma branch.
