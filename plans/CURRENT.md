# CURRENT

- Current master plan: `plans/P001.md`
- Current executable session: `plans/P001-S004.md`
- Design contract: `plans/P001-design-contract.md`

## Baseline read order

1. `plans/INDEX.md`
2. `plans/P001.md`
3. `plans/P001-design-contract.md`
4. `plans/P001-S004.md`
5. `plans/P001-S003-results.md`
6. o enunciado do desafio: `git show 9acdff9:README.md` (o README da raiz será substituído na entrega)

## Narrative

Workstream P001 criado em 2026-12-01 via `/master`, a pedido do dono ("use mas/reentry/jev/skill pra desafio"). Repositório base: `devfullcycle/mba-ia-desafio-esteira-de-acessos`, commit `9acdff9`. Fork do dono: `reinaldosaraiva/mba-ia-desafio-esteira-de-acessos` (`origin`; `upstream` é o base). Harness selecionado: pi com `glm-5.4` (provedor zai).

`P001-S001` fechou com GO, `P001-S002` e `P001-S003` fecharam com PASS em 2026-12-01: o pacote `esteira/` está completo e o script `scripts/confere_fluxo_do_avaliador.py` passa nos 12 passos do enunciado e em 3 extras com modelo falso. Pendências do dono para a S004: criar `.env` com `GEMINI_API_KEY` (o fluxo com modelo real depende disso) e autorizar o push para o fork. Nada foi enviado ainda.
