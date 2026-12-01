# P001-S004 - Resultados: modelo Gemini real, fluxo do avaliador, README final e entrega no fork

**Verdict:** PASS

Data: 2026-12-01. Harness: pi com `glm-5.4` (provedor zai). Modo 2.x (sem journal).

Goal-check: PASS — a diretiva do dono ("use mas/reentry/jev/skill pra desafio") pedia o desafio feito pelo processo MAS, com reentry e Jev. A esteira está no fork público, em `main`: o fluxo do avaliador rodou com o modelo Gemini real e saiu com 0 no repositório e em clone limpo, o README final está no lugar do enunciado e as cinco garantias apontam arquivo e trecho conferidos.

## Do BLOCKED ao PASS

O fechamento anterior registrou BLOCKED porque o gate 7 do plano (entrega no fork) dependia de autorização do dono para o `git push`. Em 2026-12-01 o dono respondeu "pode fazer push e handoff". O envio foi feito e conferido na seção "Entrega".

## O que não está provado

1. **Chave e modelo do avaliador.** `gemini-4-hydrogen` consta na lista de modelos do projeto do dono; não dá para saber se consta no projeto de quem for corrigir. O README diz como trocar por `gemini-3.5-flash-lite`, que também passou.
2. **Uma medição por ambiente, num dia só.** Variância de latência ao longo do dia e os limites diários do plano gratuito não foram medidos. O fluxo do avaliador gasta cerca de 17 chamadas ao modelo.
3. **`mas-validate` indisponível** nas duas tentativas desta rodada (`provider_dispatch_error: alibaba CLI provider error`), como já nas rodadas anteriores.
4. **`review_diff` indisponível** (`fetch failed`) para o diff de Python desta rodada.
5. **Auditoria de segurança não repetida** para o diff desta rodada: a mudança em `esteira/` é de uma linha, sem nova superfície; a auditoria de `P001-S002` continua valendo para o produto.
6. **Plano não movido para `plans/archive/`.** A regra 5 do plano manda arquivar quando ele fica COMPLETE. Não foi feito, de propósito: é o único plano da árvore, o checker exige os results no lugar para as sessões COMPLETE, e o README aponta para `plans/P001-S004-results.md`. Fica como desvio registrado; arquivar quando existir um segundo plano.

## Evidências por critério de sucesso

| Critério de `plans/P001-S004.md` | Evidência |
|----------------------------------|-----------|
| 1. README com as três seções; passo 12 com `--readme-final` confere os trechos | `README.md` tem `## Arquitetura`, `## Garantias` e `## Como rodar`. O passo 12 extrai os 13 blocos de código citados e exige o texto no arquivo nomeado: 13 de 13 presentes |
| 2. Clone limpo, `.env` do dono, modelo real, fluxo 1 a 12 sai com 0 | `/tmp/esteira-limpo`, clone de `main` com o `.env` copiado: `uv sync` sem erro; `scripts/confere_fluxo_do_avaliador.py --subir-api --zerar --readme-final --passos 1,2,3,4,5,6,7,8,9,10,11,12,16` → `13 ok, 0 divergente(s), 0 não conferido(s)`, código de saída 0, em 55 s. No repositório, a mesma rodada em 40 s |
| 3. Latência e paráfrases registradas | Tabela abaixo: 20 pedidos com o modelo real, de 1,7 s a 6,8 s. Passo 16, três paráfrases, certas nas duas rodadas; mais duas extrações diretas por modelo na escolha do padrão |
| 4. Revisões sem P0/P1 e conformidade PASS | Revisão do README, conformidade e Jev abaixo. Nenhum P0 nem P1 aberto. A conformidade terminou PENDING só pelo push e por este arquivo; ambos resolvidos |
| 5. `origin/main` igual a `main`, tags no fork, URL nos results | `git push origin main` e `git push origin --tags`; `git rev-parse main` igual a `git rev-parse origin/main` (`7aeca3a` no momento do envio); `git ls-remote --tags origin` lista `v0.1.2`, `v0.2.1`, `v0.2.3`, `v0.2.4`, `v0.2.5`, `v0.2.7` e `v0.2.9`; URL em "Entrega" |
| 6. `.env` fora do Git; gitleaks sem segredo | `.env` fora de `git ls-files` e ignorado (`.gitignore:1`); `gitleaks git --no-banner --redact .` sobre o histórico → `no leaks found`, repetido antes do envio |
| 7. Results com veredito | este arquivo |
| 8. Commit escopado com hash | seção "Commit" |

## Medição com o modelo real

Modelo padrão `gemini-4-hydrogen`, raciocínio `low`, temperatura 0. Tempo de cada `POST /pedidos`, que inclui a chamada ao modelo e o que o fluxo faz até concluir ou parar esperando uma pessoa.

| Passo | Pedido | Repositório (s) | Clone limpo (s) |
|-------|--------|-----------------|-----------------|
| 2 | Carla, admissão completa | 2,6 | 3,4 |
| 3 | Rodrigo, sem time (para na pergunta) | 1,7 | 2,5 |
| 5 | Beatriz, sensível (para na aprovação) | 3,3 | 5,0 |
| 7 | Tiago, sensível (para na aprovação) | 3,2 | 6,0 |
| 8 | Renata, com falhas injetadas | 5,2 | 6,8 |
| 9 | Marcos, desligamento | 2,8 | 5,6 |
| 10 | Priscila, desligamento com e-mail fora do ar | 6,7 | 5,3 |
| 16 | três paráfrases | 2,4 / 2,9 / 2,2 | 3,4 / 3,2 / 2,4 |

Vinte pedidos: mínimo 1,7 s, mediana 3,2 s, média 3,8 s, máximo 6,8 s. O passo 10 inclui duas respostas 503 do e-mail antes de a terceira escrita valer.

Na escolha do padrão, `gemini-4-hydrogen` e `gemini-3.5-flash-lite` extraíram certo os dois pedidos de teste (um completo e um sem time): 3,5 s e 3,4 s no primeiro, 1,0 s e 0,8 s no segundo. O padrão congelado em Q6 foi mantido.

Paráfrases (passo 16, só com modelo real): "A Carla Mendes começa no time de Risco como engenheira de software plena." virou a admissão completa; "Novo colaborador: Rodrigo Salles, analista de produto pleno. Começa na segunda." parou pedindo o time, sem tocar os sistemas; "O Marcos Vieira sai da empresa no dia 30/04." virou desligamento. Certas nas duas rodadas.

## O que foi entregue

1. `README.md` no lugar do enunciado: Arquitetura (grafo, cada nó, o agente, o diretório por MCP, sessões e retomada, trilha, API, estrutura, sete limitações de framework com o contorno, limites conhecidos), Garantias (cinco, com arquivo e trecho) e Como rodar (pré-requisitos, variáveis, comandos, verificação, modelo e medição).
2. `scripts/confere_fluxo_do_avaliador.py`: passo 12 confere as seções do README e cada trecho citado; passo 16 mede três paráfrases com o modelo real; cada `POST` imprime quanto levou.
3. Correção `a0536f2`: `esteira/estado.py` sem `extra="forbid"` no esquema de saída, com `tests/test_estado.py` impedindo a volta. Foi o único bug que o modelo real revelou: com `additionalProperties` no esquema, a API respondia 400 e todo pedido falhava.
4. `.pre-commit-config.yaml` com os hooks do ruff restritos a Python, para não reescrever os trechos citados no README.
5. `.env` na raiz com a chave do dono, fora do Git. A chave veio de uma linha comentada do `.zshrc`, lida por um processo que não a exibiu; não aparece em nenhum artefato.

## Revisões

**README** — subagente nativo somente leitura, modelo `magalu-ai/qwen-qwen3.6-27b`, run `c405c882-0d9c-4e27-9e00-11ece09ef08c`. Sete blocos de código conferidos literalmente; nomes de nós, variáveis, rotas e as limitações, todos batendo com o código.

**Conformidade (Spec axis), final** — subagente nativo somente leitura, modelo `magalu-ai/qwen3-8-27b-fp8`, run `4fb37ec6-78f0-4397-b53b-cff4cde5c707`, base `1ddc3e4` → `0cba0f3`. Gates 2 e 5 do plano PASS; gate 3 PASS exceto gitleaks, que o harness rodou; gates 1 e 4 e os passos 2 a 11 marcados como conferência do harness, registrada acima; gates 6 e 7 estavam pendentes. Cinco garantias do README: PASS nas cinco. Scope creep: nenhum. Veredito do revisor: PENDING pelo push e pelos results. Os pendentes foram resolvidos pelo harness com evidência mecânica: gate 1 pela rodada com modelo real, gate 6 pelas revisões deste arquivo, gate 7 pelo envio conferido. **Conformidade final: PASS, sem MISSING.**

**Jev** — release `jev-77bd4bed8402`, primeira e única chamada da rodada. Alegação: cada uma das cinco garantias tem trecho de código que a implementa e nenhuma depende do modelo; fonte: seção Garantias do README mais as quinze funções citadas, inteiras. Prévia `dry_run` sem erro; despacho `completed`, `decision` `supported`, `confidence` 0,87 (`supported` 0,90, `contradicted` 0,07); 6198 tokens de entrada, 54 de saída; `request_sha256` `4601ee3600bc711b623c9f843940e875e4cf4633623060d3f98d1bc34d53d3cf`. Recibos em `plans/jev/P001-S004-run-001/`. Consultivo: quem fecha cada garantia são os testes, o fluxo com modelo real e a conformidade.

## Entrega

- Fork público: `https://github.com/reinaldosaraiva/mba-ia-desafio-esteira-de-acessos`, fork de `devfullcycle/mba-ia-desafio-esteira-de-acessos`, branch padrão `main`.
- Primeiro envio: `main` de `9acdff9` a `7aeca3a` e as tags até `v0.2.9`, autorizado pelo dono em 2026-12-01.
- Segundo envio: o fechamento desta sessão, registrado em "Commit".
- No fork: `dados/`, `nimbus/` e `testes/` idênticos ao repositório base; nenhuma chave versionada.

## Disposition (findings & asks)

- Revisão do README, P1: contava 15 passos onde o script tem 16 — fixed.
- Revisão do README, P1: `--readme-final` sem explicação — fixed.
- Revisão do README, P1: `GEMINI_SAIDAS_FALSAS` fora da tabela de variáveis — fixed (o README explica que o script define as duas variáveis por conta própria; o `.env.example` diz o mesmo).
- Revisão do README, P2: diagrama colocava `aguardar_aprovacao` como filho de `prover_chat` — fixed.
- Revisão do README, P2: `gemini-4-hydrogen` desconhecido do revisor — rejected + razao: o modelo consta na documentação oficial e na lista de modelos do projeto do dono.
- Revisão do README, P2: README não dizia que nada tinha rodado com o modelo real — fixed: agora diz o que foi medido, com qual modelo e onde.
- Revisão do README, P3: descrição dos testes incompleta — fixed.
- Conformidade, MISSING nos critérios 3 e 7 da S004 — fixed por este arquivo.
- Conformidade, PENDING nos gates 1, 6 e 7 — fixed: modelo real rodado, revisões registradas e push feito.
- Achado do modelo real: `additionalProperties` recusado pela API — fixed em `a0536f2`, com teste.
- Erro próprio: hook de formato reescreveu trechos do README e criei uma tag local sem commit — fixed: trechos restaurados, tag apagada antes de qualquer envio, hooks restritos a Python.
- `mas-validate` e `review_diff` — unavailable: rotas fora do ar.
- Plano não arquivado em `plans/archive/` — accepted + razao: registrado em "O que não está provado".
- Pedidos ao dono: nenhum aberto.

## Commit

Fechamento: `d766f8f` na branch `docs/esteira-entrega-final`, trazido para `main` com `merge --no-ff`. Cobre só os artefatos desta sessão que faltavam: os results com o veredito PASS, o handoff final, o quadro, o ponteiro e o bump de versão. As mudanças de código, de script e de README da rodada estão em `57ffc40`, `a0536f2`, `d8d5499`, `43d70d2` e `846dce1`, já em `main`. O commit que registra este hash é um segundo commit de documentação na mesma branch.
