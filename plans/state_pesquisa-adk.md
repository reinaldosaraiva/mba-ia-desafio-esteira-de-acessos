# Pesquisa que sustenta o design de P001

Snapshot de estado (reentry): fatos verificados em 2026-12-01, na sessão `P001-S001`. Tudo aqui foi lido no código-fonte ou executado; nada é de memória. Serve para retomar o trabalho sem refazer a pesquisa.

## 1. Google ADK 2.x: o que o código-fonte da 2.2.0 mostra

Fonte: wheel `google_adk-2.2.0-py3-none-any.whl` do PyPI, instalada em um ambiente descartável fora do repositório. A série 2 vai de 2.0.0 a 2.15.1 (2026-11-25). Exige Python 3.11 ou superior.

| Fato | Onde (pacote instalado) |
|------|-------------------------|
| API de topo: `from google.adk import Agent, Context, Event, Runner, Workflow` | `google/adk/__init__.py` |
| Nós e grafo: `BaseNode`, `@node`, `JoinNode`, `RetryConfig`, `START`, `Edge`, `Workflow` | `google/adk/workflow/__init__.py` |
| Cadeia em tupla `(a, b, c)`; tupla como destino abre ramos em paralelo; dicionário como destino roteia por `ctx.route`; `DEFAULT_ROUTE` | `google/adk/workflow/_graph.py` |
| Validação do grafo: rejeita aresta duplicada (mesmo de e para), ciclo sem aresta condicional, nó inalcançável | `_graph.py`, `validate_graph` |
| Função de nó: parâmetros ligados por nome a `ctx.state`; `node_input` recebe a saída do predecessor; `yield` de `RequestInput` pausa | `_function_node.py` |
| `yield` não encerra a função: quem itera consome o gerador até o fim. Todo `yield` de dado precisa de `return` logo depois | constatado no spike (cenário A falhou com `IndexError` antes da correção) |
| `RequestInput(interrupt_id, message, payload, response_schema)` vira evento com function call `adk_request_input` e `long_running_tool_ids` | `events/request_input.py`, `workflow/utils/_workflow_hitl_utils.py` |
| Nó com interrupção fica `WAITING`; os irmãos continuam; ao fim do ciclo as interrupções restantes sobem para o Runner | `_workflow.py`, `_handle_completion` |
| `rerun_on_resume=True` reexecuta o nó com `ctx.resume_inputs`; `False` usa a resposta como saída do nó | `workflow/utils/_replay_interceptor.py` |
| Retomada: `create_request_input_response(interrupt_id, resposta)` dentro de `types.Content(role="user")`, passada como `new_message` de `runner.run_async`; o Runner acha o `invocation_id` pelo id da function call | `runners.py`, `_resolve_invocation_id_from_fr` |
| Na retomada o workflow reescaneia os eventos da mesma invocação e pula os nós já concluídos (fast-forward) | `_workflow.py`, `_scan_child_events`; `_rehydration_utils.py` |
| Junção: nó com `_requires_all_predecessors` só dispara quando todos os predecessores estão `COMPLETED`; recebe `{nome_do_predecessor: saída}` | `_workflow.py`, `_buffer_downstream_triggers`; `_join_node.py` |
| Erro de nó: depois das tentativas de `RetryConfig`, vira `ctx.error`; o Runner relança; um evento com `error_code` vai para a sessão | `_node_runner.py`; `runners.py` |
| `RetryConfig(max_attempts, initial_delay, max_delay, backoff_factor, jitter, exceptions)`; a contagem não sobrevive a uma retomada | `workflow/_retry_config.py` |
| App e Runner: `App(name, root_agent, plugins)`; `Runner(app=..., session_service=...)`; `run_async` é gerador assíncrono | `apps/app.py`; `runners.py` |
| Plugins: `on_event_callback`, `on_user_message_callback`, `before_run_callback`, `after_run_callback`, callbacks de modelo e ferramenta | `plugins/base_plugin.py` |
| A mensagem do usuário (onde vêm as respostas) é gravada direto no serviço de sessão: não passa por `on_event_callback`; passa por `on_user_message_callback` | `runners.py`, `_append_user_event` e `_run_node_async` |
| Com `output_schema` e sem ferramentas o pedido usa JSON nativo: `response_schema` e `response_mime_type = "application/json"` | `flows/llm_flows/basic.py`; `models/llm_request.py` |
| Com `output_schema` e com ferramentas no Gemini via AI Studio entra um `SetModelResponseTool` (mais rodadas, estrutura só na resposta final) | `flows/llm_flows/_output_schema_processor.py`; `utils/output_schema_utils.py` |
| Saída do agente: `process_llm_agent_output` valida o texto e grava `state[output_key]` | `workflow/_llm_agent_wrapper.py` |
| Na 2.2.0 o Runner zera `event.output` antes do plugin quando `message_as_output`; o plugin só vê o texto. Na 2.15.1 o plugin vê `event.output` preenchido | `runners.py`, `_consume_event_queue` (linha 796 na 2.2.0) |
| Sessões: `DatabaseSessionService(db_url="sqlite+aiosqlite:///caminho")` exige `sqlalchemy` (extra `db`, que também puxa `sqlalchemy-spanner`); `SqliteSessionService(db_path=...)` só exige `aiosqlite` | `sessions/database_session_service.py`; `sessions/sqlite_session_service.py` |
| MCP: `MCPToolset`, `StreamableHTTPConnectionParams` em `google.adk.tools.mcp_tool` (extra `mcp`; o projeto já trava `mcp 1.30.0`) | `tools/mcp_tool/` |
| `generate_content_config` aceita `thinking_config`; não aceita `response_schema` nem `tools` diretos | `agents/llm_agent.py`, `validate_generate_content_config` |

## 2. Spike da mecânica (ADK 2.2.0)

Código e saídas em `plans/spikes/adk2/`. Um modelo falso (`BaseLlm`) devolve sempre o mesmo JSON; um registro em arquivo simula os sistemas com escrita lenta. Cada passo roda em um processo novo, como um reinício da API.

| Cenário | Resultado na 2.2.0 com `DatabaseSessionService` | Saída |
|---------|--------------------------------------------------|-------|
| A: admissão sem sensível | `concluido` em uma rodada, 1 chamada ao modelo, 5 escritas | `saida-adk-220-DatabaseSessionService.txt` |
| B: dado faltante, resposta inválida, reinício, aprovação | pergunta, volta a perguntar, não sensíveis criados e sensível ausente, processo novo enxerga a pendência, aprovação cria o sensível, resposta repetida recebe 409 | idem |
| C: recusa dos sensíveis | `concluido` sem o sensível | idem |
| D: desligamento | `concluido`, tudo revogado | idem |
| B, na 2.15.1 | mesmo resultado | `saida-adk-2151-DatabaseSessionService.txt` |
| B, com `SqliteSessionService` da 2.2.0 | processo novo lê o estado sem a chave `resposta` de `aprovacao` (`KeyError`) | `saida-adk-220-SQLiteSessionService.txt` |

Contagem por sessão no spike: cada nó provedor executou 1 vez nos cinco processos do cenário B, e nenhuma chave recebeu duas chamadas. Ou seja, a retomada não reexecuta o que já concluiu.

Falhas encontradas no caminho (já incorporadas ao design):
1. Aresta duplicada: os mesmos nós não podem ter duas arestas de `calcular` (uma por rota). Uso uma aresta por rota saindo de nós distintos.
2. Junção morta: nó só alcançável pela aprovação nunca conclui no desligamento e a junção nunca dispara. Os nós sensíveis recebem também a rota `desligamento` e não fazem nada nela.
3. Junta de sensíveis: a aprovação precisa sair de um nó que sempre roda na admissão.

## 3. Cliente MCP contra o diretório real

Rodada em cópia temporária do repositório, com `uv run nimbus-diretorio` no ar. `streamablehttp_client("http://localhost:8765/mcp")` + `ClientSession` (mcp 1.30.0): `list_tools` devolve as quatro ferramentas; `call_tool` devolve `structuredContent` (dicionário) e o mesmo JSON em texto; cada chamada deixa uma linha em `var/diretorio-consultas.log`.

## 4. Modelos Gemini (documentação oficial, consultada em 2026-12-01)

| Modelo | Estável | Plano gratuito | Raciocínio | Preço pago por 1M tokens (entrada e saída) | Observação |
|--------|---------|----------------|------------|--------------------------------------------|------------|
| `gemini-4-hydrogen` | sim | sim | `low`, `medium` (padrão), `high`, `xhigh` | US$ 1,50 e US$ 7,50 | "erra menos ao sinalizar contexto faltante em vez de adivinhar" |
| `gemini-3.5-flash-lite` | sim | sim | `minimal` (padrão), `low`, `medium`, `high` | US$ 0,30 e US$ 2,50 | voltado a extração de dados e latência baixa |
| `gemini-4-neon`, `gemini-4-carbon` | sim | não (exige plano pago) | vários | US$ 3 e US$ 15; US$ 4 e US$ 20 | fora do cenário do avaliador |

Os dois primeiros aceitam saída estruturada. Os limites por minuto e por dia do plano gratuito não estão na página pública de limites: o próprio AI Studio mostra os limites ativos do projeto. Nenhum modelo foi chamado nesta sessão (sem chave no ambiente).

Fontes: `https://aistudio.google.com/docs/choosing-a-model.md`, `https://aistudio.google.com/docs/pricing.md`, `https://aistudio.google.com/docs/models/gemini-4-hydrogen.md`, `https://aistudio.google.com/docs/models/gemini-3.5-flash-lite.md`.

## 5. Mundo externo (`nimbus/`), lido como contrato

- E-mail: `POST /email/contas` 201 ou 409; `DELETE` 204 ou 404; `GET` lista.
- GitHub: `PUT` sempre 200 com `ja_era_membro`; `DELETE` sempre 204.
- Chat: `POST` cria registro novo a cada chamada (efeito `duplicado` se já havia); com `Idempotency-Key` devolve 200 e `ja_existia`; a chave é por canal.
- Nuvem: `POST` cria atribuição nova a cada chamada; sem chave de idempotência; `GET /nuvem/papeis?email=` lista; `DELETE /nuvem/papeis/{id}`.
- Falhas (`/admin/falhas`): `indisponivel` responde 503 sem efeito; `grava_e_falha` aplica e responde 504; `lento` soma `ms` à espera (exige o campo `ms`); valem para escritas, inclusive remoção; leitura nunca falha. Cada modo desconta uma vez por chamada.
- Efeitos possíveis no registro: `criado`, `ja_existia`, `duplicado`, `removido`, `nao_encontrado`, `nenhum`. `duplicado` é o que a Garantia 3 proíbe.
- Toda escrita espera cerca de 800 ms; o registro guarda `inicio` e `fim` de cada chamada.

## 6. Limitações desta sessão (não verificadas)

- Nenhuma chamada ao Gemini foi feita: sem `GOOGLE_API_KEY` no ambiente e sem `.env` no repositório. Latência e exatidão dos modelos ficam para a S004.
- `mas-recall` sem índice neste repositório (exit 1).
- `jev decide` não existe na rota aprovada do Jev (`mas-harness jev` só tem o modo alegação e evidência).
