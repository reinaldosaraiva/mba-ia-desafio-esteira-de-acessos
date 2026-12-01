import json
import sys


def main() -> None:
    rotulo, linha = sys.argv[1], sys.argv[2]
    d = json.loads(linha.split(" ", 1)[1])
    pend = [p["mensagem"] for p in d["pendencias"]]
    print(f"   [{rotulo}] situacao={d['situacao']} http={d.get('http')} modelo={d['chamadas_ao_modelo']} eventos={d['eventos']} pid={d['pid']}")
    print(f"      pendencias={pend}")
    print(f"      registro({len(d['chaves_no_registro'])})={d['chaves_no_registro']}")
    if d.get("aprovacao"):
        a = d["aprovacao"]
        print(f"      aprovacao: gestor={a['gestor']} acessos={a['acessos']} resposta={a['resposta']}")
    if d.get("erro"):
        print(f"      ERRO={d['erro']}")


if __name__ == "__main__":
    main()
