#!/usr/bin/env bash
# Roda o cenário completo do spike contra o interpretador informado.
# Uso: rodar_cenario.sh /tmp/adk-research/v220/bin/python [DatabaseSessionService|SQLiteSessionService|InMemorySessionService]
set -euo pipefail
PY="$1"
TIPO="${2:-DatabaseSessionService}"
BASE=$(mktemp -d /tmp/adk-spike.XXXXXX)
export SPIKE_DIR="$BASE" SPIKE_SESSOES="$TIPO"
SPIKE="$(cd "$(dirname "$0")" && pwd)/spike_fluxo.py"
AUX="$(cd "$(dirname "$0")" && pwd)"
cd "$BASE"

executar() { # devolve a linha RESULTADO; em erro, mostra o stderr e aborta
  local saida
  if ! saida=$(SPIKE_MODO="$1" "$PY" "$SPIKE" "${@:2}" 2>"$BASE/erro.log"); then
    echo "!! FALHOU (modo $1)" >&2; tail -40 "$BASE/erro.log" >&2; exit 1
  fi
  printf '%s\n' "$saida" | grep -E '^RESULTADO' || { printf '%s\n' "$saida" | tail -20 >&2; exit 1; }
}
campo() { python3 -c 'import json,sys; d=json.loads(sys.argv[1].split(" ",1)[1]); print(eval(sys.argv[2]))' "$1" "$2"; }
pendente() { python3 -c 'import json,sys; d=json.loads(sys.argv[1].split(" ",1)[1]); p=d["pendencias"]; print(p[0]["id"] if p else "")' "$1"; }
resumo() { python3 "$AUX/resumo.py" "$1" "$2"; }

echo "== cenário A: admissão completa, sem sensíveis (time risco) =="
export SPIKE_SAIDA='{"tipo":"admissao","pessoa":"Carla Mendes","time":"risco","cargo":"engenheiro-de-software","nivel":"pleno"}'
R=$(executar abrir 'Admissão da Carla Mendes no time de Risco, plena'); resumo A "$R"

echo "== cenário B: dado faltante + dado inválido + reinício + aprovação (time plataforma, sênior) =="
export SPIKE_SAIDA='{"tipo":"admissao","pessoa":"Beatriz Nunes","time":null,"cargo":"engenheiro-de-software","nivel":"senior"}'
R=$(executar abrir 'Admissão da Beatriz Nunes, engenheira de software sênior'); resumo B1 "$R"
S=$(campo "$R" 'd["sessao"]')
P=$(pendente "$R"); export SPIKE_RESPOSTA='{"texto":"É do time Jurídico"}' SPIKE_PENDENCIA="$P"
R=$(executar responder "$S"); resumo B2 "$R"
P=$(pendente "$R"); export SPIKE_RESPOSTA='{"texto":"plataforma"}' SPIKE_PENDENCIA="$P"
R=$(executar responder "$S"); resumo B3 "$R"
R=$(executar consultar "$S"); resumo B4-consulta-em-processo-novo "$R"
P=$(pendente "$R"); export SPIKE_RESPOSTA='{"aprovado":true}' SPIKE_PENDENCIA="$P"
R=$(executar responder "$S"); resumo B5 "$R"
R=$(executar responder "$S"); resumo B6-mesma-resposta "$R"

echo "== cenário C: recusa dos sensíveis =="
export SPIKE_SAIDA='{"tipo":"admissao","pessoa":"Tiago Prado","time":"plataforma","cargo":"engenheiro-de-software","nivel":"senior"}'
R=$(executar abrir 'Admissão do Tiago Prado, engenheiro de software sênior no time de Plataforma'); resumo C1 "$R"
S=$(campo "$R" 'd["sessao"]')
P=$(pendente "$R"); export SPIKE_RESPOSTA='{"aprovado":false}' SPIKE_PENDENCIA="$P"
R=$(executar responder "$S"); resumo C2 "$R"

echo "== cenário D: desligamento =="
export SPIKE_SAIDA='{"tipo":"desligamento","pessoa":"Carla Mendes"}'
R=$(executar abrir 'Desligamento da Carla Mendes'); resumo D "$R"

echo "== trilha =="
python3 "$AUX/trilha_resumo.py" "$BASE"
echo "diretório: $BASE"
