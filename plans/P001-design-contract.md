# P001 Design Contract

This file freezes the spec invariants for `P001 - Esteira de acessos da Nimbus com Google ADK 2`. Once frozen by `P001-S001`, downstream sessions must implement these exactly. Any deviation requires a documented amendment with explicit user direction preserved in results plus a journal `note` in Reentry 3.3, or in `plans/CURRENT.md` narrative in legacy 2.x.

**Frozen by:** `P001-S001` on 2026-12-01 (congelamento condicionado à aprovação do design pelo dono)
**Authority:** This file overrides ad-hoc decisions in session plans unless the session's results file documents an approved amendment.

---

## 1. File Naming

| Artifact | Pattern | Example |
|----------|---------|---------|
| Master plan | `plans/P\d{3}\.md` | `plans/P001.md` |
| Session plan | `plans/P\d{3}-S\d{3}\.md` | `plans/P001-S001.md` |
| Session results | `plans/P\d{3}-S\d{3}-results\.md` | `plans/P001-S001-results.md` |
| Session handoff | `plans/P\d{3}-S\d{3}-handoff\.md` | `plans/P001-S002-handoff.md` |
| Design contract | `plans/P\d{3}-design-contract\.md` | `plans/P001-design-contract.md` |
| State snapshot | `plans/state_<name>\.md` | `plans/state_pesquisa-adk.md` |

**Rules:**
- Plan and session numbers are zero-padded to 3 digits.
- Session numbers are unique within a plan; never reuse a number even after BLOCKED/FAIL.
- `PLANNED` means narrative forecast only and its session file does not exist. This tree is legacy 2.x (no journal), so the forecast may also show in `plans/INDEX.md`.

## 2. Story Status Enum (extension)

No extension; plans use {ACTIVE, BLOCKED, FAILED, COMPLETE}; materialized sessions use {READY, IN_PROGRESS, BLOCKED, FAILED, COMPLETE}; PLANNED is forecast-only.

## 3. Verdict Enum

```python
class Verdict(str, Enum):
    GO = "GO"          # design/decision round approved; unlocks next
    PASS = "PASS"      # delivery round met success criteria; unlocks next
    BLOCKED = "BLOCKED"  # cannot proceed; handoff required; freezes cascading
    FAIL = "FAIL"      # terminal failure; redesign required; freezes cascading
```

**Semantics:**
- `GO` is for sessions whose deliverable is a decision, design, or freeze (S001).
- `PASS` is for sessions whose deliverable is execution against a frozen spec.
- `BLOCKED` and `FAIL` halt cascading authorship.
- Verdict is recorded in the first 5 lines of every `*-results.md` file as: `**Verdict:** <VALUE>`.
- A session may NOT have status COMPLETE without a verdict in {GO, PASS}.

## 4. MasterPlan Schema

Consumes the existing schema.

## 5. Cascading Authorship Rule

`P001-S00(N+1).md` is created only after `P001-S00N` closes with verdict in {GO, PASS}. Until then it is a `PLANNED` narrative forecast with no file.

### 5.1 Interface Ledger (Consumes/Provides)

| Session | Consumes | Provides |
|---------|----------|----------|
| S001 | — | this contract (frozen); `plans/state_pesquisa-adk.md` |
| S002 | S001: §17 Q1, Q2, Q3, Q5, Q7, Q8, Q10, Q11, Q12, Q14, Q15, Q16; `nimbus/sistemas.py:170` — `@app.post("/email/contas", status_code=201, tags=["email"])`; `nimbus/sistemas.py:237` — `idempotency_key: str \| None = Header(default=None, alias="Idempotency-Key"),`; `nimbus/sistemas.py:279` — `@app.post("/nuvem/papeis", status_code=201, tags=["nuvem"])`; `nimbus/diretorio_mcp.py:26` — `streamable_http_path="/mcp",`; `nimbus/diretorio_mcp.py:55` — `def consultar_time(nome_ou_id: str) -> dict[str, Any]:`; `pyproject.toml:19` — `[project.scripts]` | pacote `esteira/` (Q15); `.env.example`; script `nimbus-api`; `scripts/confere_fluxo_do_avaliador.py` (planned S002); probe:import `esteira.politica:calcular_acessos` (planned S002) |
| S003 | S002: `esteira/api.py` (planned S002); S002: `scripts/confere_fluxo_do_avaliador.py` (planned S002) | espera humana e retomada (Q9); plugin de trilha (Q13); 409 na resposta repetida |
| S004 | S003: `esteira/fluxo.py` (planned S003); S002: `scripts/confere_fluxo_do_avaliador.py` (planned S002) | README final; fluxo 1 a 12 com modelo real; entrega no fork |

**Grounding rule:** every interface literal this contract freezes appears in the Consumes cell as a verified anchor pair `` `path[:line]` — `verbatim snippet` ``, read against the real code at freeze time (2026-12-01, commit `9acdff9`). At cascading authorship, refresh the successor's row before slicing it: re-grep its anchors and resolve each `(planned S0NN)` marker whose artifact just landed.

## 6. Kickoff Prompt

The single canonical kickoff sentence is exactly:

```text
Continue in stateless mode from plans/CURRENT.md
```

## 7. Authority Order

This tree has no `plans/STATELESS-CONTRACT.md` and no journal. Order in force:

1. Legacy 2.x: `plans/INDEX.md` for status and `plans/CURRENT.md` for pointer.
2. `plans/P001.md` for workstream context and narrative forecasts.
3. `plans/P001-S00Y.md` for active execution scope.
4. Results, handoff, and state artifacts for evidence.
5. This design contract for frozen decisions.
6. The challenge statement: `README.md` at commit `9acdff9` (read with `git show 9acdff9:README.md`).
7. Project instruction files for global rules.
8. Chat is never authoritative.

## 8. Council Verdict Output Contract

Human-only verdict assignment for this workstream: the selected harness records the verdict after grounding the reviews (`code-reviewer`, `security-auditor`, `mas-validate`, `/conformance`). No council assigns verdicts.

## 9. Schema Migrations (if any)

None authored by this workstream. The ADK creates and manages its own session tables inside `var/sessoes.db`; the trail is append-only JSONL under `var/trilha/`. Both live in `var/`, which is already in `.gitignore`.

## 10. Skill Layouts (if any)

None.

## 11. Skill Outputs (if any)

None.

## 12. Skill Inputs (if any)

None.

## 13. Consistency Checker

Relies on the global `~/.claude/skills/reentry/scripts/check_plans_consistency.sh` (the repo has no local copy). No workstream-specific extensions.

## 14. Legacy Migration (if any)

None.

## 15. Out of Scope

Items intentionally excluded from this workstream, as fixed by the statement.

1. Interface visual: the delivery is the API only.
2. Authentication: whoever calls the API is the RH; the manager's answer arrives on the same route.
3. Change of team, role or level of someone already in the company.
4. Re-admitting someone already dismissed, or admitting someone already active in the directory. The flow refuses the second case with `falhou` and a trail entry; it does not handle it.
5. API restart in the middle of creating accesses (only tested while waiting for a human answer).
6. Two orders processed at the same time (the evaluator opens one order at a time).
7. Real notification to the people involved.
8. Automated tests, evals and deploy as deliverables. Verification scripts may exist; they are not part of the graded delivery and never touch `testes/`.

## 16. Amendment Process

Once frozen, this contract is immutable for the duration of P001 unless:

1. The user explicitly directs an amendment, recorded in results plus in `plans/CURRENT.md` narrative.
2. A session results file documents the amendment, the session that proposed it, and what changed.
3. This file is updated with an `## Amendments` section appended below.

No silent edits.

## Amendments

None.

## 17. Resolved (decisões congeladas)

Cada item é uma pergunta (Q) e a decisão congelada (R). A evidência de cada fato sobre o ADK está em `plans/state_pesquisa-adk.md`.

**Q1 — Qual versão do ADK?** R1: `google-adk==2.2.0`, versão exata, série 2. É a versão do curso e os três comportamentos que o enunciado cita foram verificados no código-fonte dela. O spike passa nos quatro cenários nessa versão. A 2.15.1 também passa, mas expõe a saída do agente ao plugin de outro jeito; fica fora.

**Q2 — Como o framework entra?** R2: um `Workflow` é o nó raiz de um `App`; a API FastAPI dirige um `Runner`; as sessões do ADK ficam em `DatabaseSessionService` com `sqlite+aiosqlite:///var/sessoes.db` (exige `sqlalchemy[asyncio]`). `SqliteSessionService` descartado: na 2.2.0 perde chave com valor nulo do estado depois do reinício.

**Q3 — Quem lê o pedido?** R3: um `LlmAgent` em modo single turn com `output_schema` (JSON nativo do modelo) e `output_key="pedido_bruto"`, sem ferramentas. O agente só extrai `tipo`, `pessoa`, `time`, `cargo` e `nivel` como texto; o que não está no pedido volta `null`. O catálogo do diretório, obtido por MCP em código no nó anterior, entra na instrução do agente.

**Q4 — Por que o agente não tem ferramentas?** R4: na 2.2.0, `output_schema` com ferramentas no Gemini via AI Studio desliga o JSON nativo e troca por uma ferramenta `set_model_response`: mais rodadas e risco de resposta vazia depois de chamar ferramenta. O README registra isso como limitação encontrada e contorno.

**Q5 — Como o diretório é consultado?** R5: só pelo servidor MCP, em código, com o cliente `mcp` sobre Streamable HTTP em `NIMBUS_DIRETORIO_URL` (padrão `http://localhost:8765/mcp`): `listar_times` e `listar_cargos` para o catálogo; `consultar_time` e `consultar_colaborador` para a conferência. Nunca ler `dados/diretorio.json`. A conferência de time, cargo, nível e pessoa é código: casa com id ou nome do diretório sem diferenciar maiúsculas e acentos; em resposta do RH, aceita o termo do catálogo contido no texto e a variação de gênero do token (plena, engenheira, sênior).

**Q6 — Qual modelo?** R6: o modelo é configuração (`GEMINI_MODEL` no `.env`). O padrão do código é `gemini-4-hydrogen`, com raciocínio no nível baixo e temperatura 0. `.env.example` lista também `gemini-3.5-flash-lite` para desenvolvimento. Ambos têm plano gratuito. A S004 mede latência e exatidão com a chave do dono e pode trocar o padrão registrando a troca nos results, sem emenda.

**Q7 — Quem decide o acesso?** R7: `esteira/politica.py` calcula em código, a partir de `dados/politica.json`, a lista por sistema: `todos` somada a `por_time[time]` somada a `por_nivel[nivel]`, sem repetição, separando o que `sensiveis` marca. O modelo não entra no cálculo. Cargo não altera a lista (a política não tem bloco por cargo), mas é conferido no diretório e registrado.

**Q8 — Como o e-mail nasce?** R8: primeiro nome e último sobrenome, minúsculas, sem acentos, separados por ponto, `@nimbus.dev`. O hífen e os demais caracteres ficam como estão ("Otávio Lins" vira `otavio.lins@nimbus.dev`). No desligamento vale o e-mail do diretório.

**Q9 — Como funciona a espera humana?** R9: dois nós de função com `rerun_on_resume=True` fazem `yield RequestInput(...)`: `completar_pedido` (dado faltante ou que não existe no diretório; as perguntas ficam no estado da sessão) e `aguardar_aprovacao` (acessos sensíveis, com `response_schema` que exige `aprovado` booleano). `pendencia.id` é o `interrupt_id`. A retomada é `runner.run_async(new_message=Content(function_response))`; o replay do ADK não reexecuta nós já concluídos. Uma resposta para pendência já resolvida recebe 409 na API, antes de chegar ao Runner.

**Q10 — Qual é o grafo?** R10: `START → consultar_catalogo → leitor_de_pedidos → completar_pedido → calcular_acessos`. Na admissão saem de `calcular_acessos`, em paralelo, `prover_email`, `prover_github`, `prover_chat`, `prover_nuvem` e `aguardar_aprovacao`; da aprovação saem `prover_github_sensivel`, `prover_chat_sensivel` e `prover_nuvem_sensivel`. No desligamento os mesmos nós revogam. Tudo converge numa `JoinNode` e em `concluir`. Toda junção só tem como predecessores nós que concluem em qualquer caminho.

**Q11 — Como cada acesso acontece uma vez só?** R11: toda escrita segue ler, conferir, escrever: se o estado já é o alvo, não escreve; em erro (503, 504, tempo esgotado, conexão) espera com recuo exponencial curto e repete a leitura antes de nova tentativa, até `NIMBUS_TENTATIVAS_MAX` (padrão 12; 60 no desligamento). Esgotado, o pedido fica `falhou`. O chat recebe `Idempotency-Key` estável por pedido, canal e e-mail. Nunca uma escrita sem leitura na mesma tentativa.

**Q12 — O que o desligamento revoga?** R12: os times do GitHub que aparecem em `por_time`, os canais de `todos` e de `por_time`, a conta de e-mail e todas as atribuições da pessoa na nuvem (lista por e-mail). Só o e-mail da pessoa é tocado. Se um sistema está fora do ar, insiste com o limite maior de Q11.

**Q13 — Como a trilha nasce?** R13: um arquivo por pedido, `var/trilha/<pedido_id>.jsonl`, em ordem de inserção, cada linha com `horario`, `etapa` e `detalhe`. Escrevem no arquivo: um plugin do ADK (`on_event_callback` para perguntas, saída do agente e erros; `on_user_message_callback` para respostas e decisão do gestor), o cliente dos sistemas (cada chamada com status, efeito e tentativa) e os nós de código (pedido estruturado). Na 2.2.0 a saída do agente não chega ao plugin como `event.output`; o plugin lê o texto da resposta.

**Q14 — Qual é a API?** R14: FastAPI em `http://localhost:8000`, comando `uv run nimbus-api`. Rotas: `POST /pedidos` (201), `POST /pedidos/{pedido_id}/respostas` (200, 404, 409), `GET /pedidos/{pedido_id}` (200, 404), `GET /pedidos/{pedido_id}/trilha` (200, 404). As três rotas de pedido devolvem sempre o mesmo objeto de cinco campos: `pedido_id`, `situacao`, `pendencia`, `pedido` (`tipo`, `pessoa`, `time`, `cargo`, `nivel`) e `acessos` (`criados`, `revogados`). A pendência tem `id`, `tipo`, `mensagem` e, na aprovação, `gestor` e `acessos_sensiveis`. `pedido_id` é o id da sessão do ADK. `situacao`: `concluido` (estado final gravado pelo nó `concluir`), `aguardando_resposta` (interrupção sem resposta), `falhou` (erro no fluxo).

**Q15 — Qual é o pacote?** R15: `esteira/` na raiz, aproveitando o module-root do `pyproject.toml`: `api.py`, `agente.py`, `configuracao.py`, `diretorio.py`, `estado.py`, `fluxo.py`, `pedido.py`, `politica.py`, `provisionamento.py`, `trilha.py`. Arquivos no singular. Nada de `nimbus/` é importado.

**Q16 — Como as garantias são conferidas?** R16: `scripts/confere_fluxo_do_avaliador.py` repete os 12 passos do enunciado contra a API e os sistemas da Nimbus e sai com código diferente de zero em qualquer divergência. Roda com modelo falso nas S002 e S003 e com o modelo real na S004.

**Q17 — Quais variáveis de ambiente?** R17: o `.env.example` lista `GEMINI_API_KEY` (a chave, como o Google AI Studio nomeia), `GEMINI_MODEL`, `NIMBUS_SISTEMAS_URL` (padrão `http://localhost:8100`), `NIMBUS_DIRETORIO_URL` (padrão `http://localhost:8765/mcp`) e `NIMBUS_TENTATIVAS_MAX` (padrão 12). Se `GOOGLE_API_KEY`, que é o nome que o ADK lê, não estiver definida, o código a preenche a partir de `GEMINI_API_KEY`. Nenhum valor secreto fica no arquivo de exemplo.

## 18. Acceptance Gates (fluxo do avaliador)

"O que prova" é a conferência concreta que o script da Q16 faz em cada passo. Uma linha sem conferência executável não serve de prova.

| Passo do avaliador | O que prova |
|--------------------|-------------|
| 1. Clone limpo, `uv sync`, serviços e API no ar, reset e estado inicial | Script: `POST /admin/reset` e `GET /admin/estado` do Marcos igual ao estado inicial; gate 4 do plano |
| 2. Carla Mendes conclui sem pendência; verificador 0; intervalos sobrepostos | Script: situação `concluido` e `pendencia` nula; `nimbus-verificar` sai com 0; no registro novo, chamadas de sistemas diferentes com `inicio` e `fim` sobrepostos |
| 3. Rodrigo Salles sem time: `aguardando_resposta`, nada criado | Script: pendência com `tipo` `dado_faltante`; `GET /admin/estado` do Rodrigo sem nenhum acesso |
| 4. "Jurídico" pergunta de novo; "Dados" conclui; verificador 0 | Script: segue `aguardando_resposta` e nada criado; depois `concluido`; verificador sai com 0 |
| 5. Beatriz Nunes: aprovação pendente com Sofia Arantes; não sensíveis existem, sensíveis não | Script: pendência `aprovacao` com "Sofia Arantes"; estado com os não sensíveis presentes, sem `infraestrutura` no GitHub e sem `deploy-producao` na nuvem |
| 6. Recusa conclui sem os sensíveis; verificador com `--sem-sensiveis` 0 | Script: `concluido`; verificador com `--sem-sensiveis` sai com 0 |
| 7. Reinício da API mantém a pendência; aprovação cria os sensíveis; resposta repetida recebe 409 | Script: interrompe e sobe a API de novo, `GET /pedidos` segue com a pendência; aprovação leva a `concluido`; verificador sai com 0; a resposta repetida recebe 409 e o estado dos sistemas não muda |
| 8. Chat indisponível 3 vezes e nuvem gravando antes de falhar: conclui, sem `duplicado` | Script: `concluido`; verificador sai com 0; um registro por canal e uma atribuição por papel; nenhuma chamada nova com efeito `duplicado` |
| 9. Desligamento do Marcos Vieira: sem acesso; Priscila intacta | Script: `concluido`; verificador com `--desligado` sai com 0; estado da Priscila igual ao de antes |
| 10. E-mail indisponível 2 vezes: desligamento conclui | Script: `concluido`; verificador com `--desligado` sai com 0 |
| 11. Trilha do Tiago: pedido estruturado, decisão do gestor, chamadas com resultado; consultas ao diretório registradas | Script: a trilha tem as etapas `pedido_estruturado`, `decisao_do_gestor` e `chamada_ao_sistema` com resultado; `var/diretorio-consultas.log` não vazio |
| 12. ADK fixado, pastas idênticas, sem chave, política em código, MCP, README | Script: `google-adk==2.2.0` no `pyproject.toml`; `git diff 9acdff9 -- dados nimbus testes` vazio; `.env` fora do Git; nenhuma chave no histórico; nenhum `nimbus` importado em `esteira/`; README com as três seções |
