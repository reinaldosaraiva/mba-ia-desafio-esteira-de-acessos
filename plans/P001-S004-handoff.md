# P001 Handoff

> **Reentry v2 (Human-First):** handoff final do workstream P001, pedido pelo dono em 2026-12-01 ("pode fazer push e handoff"). O plano está COMPLETE e entregue; este arquivo serve para quem for retomar, conferir ou abrir um plano seguinte. É evidência e contexto, nunca autoridade de ciclo de vida.

## Evidence Inventory (complete before narrative)

| Categoria | Fonte e escopo conferidos | Achado e resolução / próxima evidência |
|-----------|---------------------------|----------------------------------------|
| Falhas e questões abertas | `plans/P001-S004-results.md`; `git ls-remote origin` | Nenhuma falha aberta. Plano não arquivado em `plans/archive/`: desvio aceito, com motivo nos results |
| Desconhecido ou não verificado | `plans/P001-S004-results.md`, seção "O que não está provado" | Modelo e chave do avaliador; variância de latência e cota ao longo do dia; `mas-validate` e `review_diff` fora do ar; auditoria de segurança não repetida para a mudança de uma linha da S004 |
| Contraprovação ou contradição | Conformidade final, run `4fb37ec6-78f0-4397-b53b-cff4cde5c707` | Ficou PENDING pelo push e pelos results; ambos resolvidos com evidência mecânica; sem contradição sustentada |
| Contexto perdido ou fonte indisponível | Saídas das rodadas com modelo real e do clone limpo | Tempos transcritos na tabela dos results; os arquivos crus ficaram em `/tmp` e podem não existir mais. Spike e recibos do Jev estão versionados |

## Current Reality

Entregue e enviado. Fork público `https://github.com/reinaldosaraiva/mba-ia-desafio-esteira-de-acessos`, branch `main`, com o fechamento na tag mais recente. Árvore limpa, sem mudança pela metade. `.env` com a chave do dono existe na raiz da cópia local e está fora do Git; a linha do `.zshrc` de onde ela veio continua comentada.

## What The Session Produced

O workstream inteiro, em quatro sessões:

1. `P001-S001` (GO): pesquisa do ADK 2.2.0 no código-fonte, spike da mecânica de retomada e design congelado em `plans/P001-design-contract.md`.
2. `P001-S002` (PASS): pacote `esteira/`, script do fluxo do avaliador e testes. Passos 1 a 12 com modelo de respostas prontas.
3. `P001-S003` (PASS): passos 13 a 15 no script (dado faltante em cascata com reinício, respostas que não podem valer, configuração quebrada).
4. `P001-S004` (PASS): README final, fluxo com modelo Gemini real, correção do esquema de saída, entrega no fork.

## Roteamento de execução (tiered-first)

Nenhuma tarefa executável está aberta. Se o avaliador ou o dono encontrar problema, o roteamento é:

| Tarefa | Motor | Justificativa |
|--------|-------|---------------|
| Reproduzir e localizar o problema | harness selecionado, com `scripts/confere_fluxo_do_avaliador.py` | Mecânico e já escrito; um passo falha com a mensagem do que divergiu |
| Mudança de código ou de prompt | harness selecionado; revisão por subagente somente leitura em modelo de outro provedor (magalu) | Quem gera não valida no mesmo provedor; `ask` e `mas-validate` estavam fora do ar em 2026-12-01 |
| Se for preciso planejar outra rodada | `/master` para abrir `P002` | P001 está COMPLETE; não reabrir |

## Why Work Is Still Open

Nada obrigatório. Ficam, por escolha registrada: o plano não foi movido para `plans/archive/`, e os seguintes pontos dependem de quem corrige e não deste repositório.

## Unblock Conditions

(none)

## Safe Resume Order

1. Ler `plans/CURRENT.md` e `plans/INDEX.md`: P001 COMPLETE, sem sessão executável.
2. Para conferir a entrega do zero: clone limpo do fork, `uv sync`, copiar `.env.example` para `.env` com a chave, subir os dois serviços da Nimbus e rodar `uv run python scripts/confere_fluxo_do_avaliador.py --subir-api --zerar --readme-final --passos 1,2,3,4,5,6,7,8,9,10,11,12,16`, como o README descreve. Saída 0 significa que tudo passou.
3. Se um passo divergir, a mensagem diz qual. `GET /admin/registro` mostra cada chamada com o efeito real; `GET /pedidos/{id}/trilha` mostra o que o pedido fez.
4. Se o modelo do avaliador não tiver `gemini-4-hydrogen`: `GEMINI_MODEL=gemini-3.5-flash-lite` no `.env`. O modelo real revelou um bug de esquema na primeira execução; por isso `tests/test_estado.py` existe.
5. Para mudar alguma coisa: abrir um plano novo (`/master`), não reabrir P001.

## Files To Read On Resume

- `README.md`: arquitetura, as cinco garantias com arquivo e trecho, e como rodar.
- `plans/P001-S004-results.md`: medição com modelo real, revisões, Jev e conformidade da entrega.
- `plans/P001-design-contract.md`: as dezessete decisões congeladas e o mapa dos passos do avaliador.
- `plans/state_pesquisa-adk.md`: o que foi verificado no código-fonte do ADK 2.2.0.
- `plans/P001-S002-results.md` e `plans/P001-S003-results.md`: evidências das rodadas de implementação e de conferência.

## Successor Session

(none): não há sucessora prevista. Trabalho novo entra por um plano novo.
