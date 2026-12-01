import collections
import json
import sys


def main() -> None:
    base = sys.argv[1]
    with open(f"{base}/trilha.jsonl", encoding="utf-8") as arquivo:
        linhas = [json.loads(linha) for linha in arquivo if linha.strip()]
    print("   contagem por tipo:", dict(collections.Counter(l["tipo"] for l in linhas)))
    agente = [l for l in linhas if l["tipo"] == "saida_do_agente"]
    print(
        f"   saídas do agente vistas pelo plugin: {len(agente)} |"
        f" com event.output: {sum(1 for l in agente if l['output'] is not None)} |"
        f" com texto: {sum(1 for l in agente if l['texto'])}"
    )
    print("   respostas vistas pelo plugin:", [l["respostas"] for l in linhas if l["tipo"] == "resposta"])
    # por sessão: quantas vezes cada nó rodou e quantas chamadas cada chave recebeu
    sessoes = sorted({l["sessao"] for l in linhas if l["tipo"] == "no_executado"})
    for sessao in sessoes:
        nos = collections.Counter(l["no"] for l in linhas if l["tipo"] == "no_executado" and l["sessao"] == sessao)
        chamadas = collections.Counter(l["chave"] for l in linhas if l["tipo"] == "chamada" and l["sessao"] == sessao)
        efeitos = sorted({(l["chave"], l["efeito"]) for l in linhas if l["tipo"] == "chamada" and l["sessao"] == sessao})
        repetidas = {k: v for k, v in chamadas.items() if v > 1}
        print(f"   sessão {sessao[:8]}: execuções por nó={dict(nos)}")
        print(f"      chamadas por chave: {len(chamadas)} chaves | repetidas: {repetidas or 'nenhuma'}")
        print(f"      efeitos: {efeitos}")


if __name__ == "__main__":
    main()
