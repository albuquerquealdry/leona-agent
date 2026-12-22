"""leona panel | leona worker | leona keys sync | leona avaliar"""
import argparse


def main() -> None:
    ap = argparse.ArgumentParser(prog="leona")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("panel", help="abre o painel em http://localhost:8088")
    p.add_argument("--port", type=int, default=8088)
    sub.add_parser("mcp-ops", help="servidor MCP das ferramentas de operações (máquinas, deploy, IaC): o único com os segredos")
    sub.add_parser("worker", help="executa os cards da fila (LangGraph + Postgres); retoma o que morreu no meio")
    k = sub.add_parser("keys", help="chaves virtuais dos gatos no gateway")
    k.add_argument("action", choices=["sync"])
    a = sub.add_parser("avaliar", help="roda a prova de um gato (evals/cenarios/<dataset>.yaml) e manda a rodada para o Langfuse")
    a.add_argument("dataset", nargs="?", help="nome do arquivo em evals/cenarios (sem .yaml); sem nada, lista")
    a.add_argument("--vezes", type=int, default=3, help="quantas vezes cada cenário roda (o modelo varia)")
    a.add_argument("--modelo", help="troca o modelo do gato só nesta rodada")
    a.add_argument("--so", nargs="+", help="só estes cenários")
    a.add_argument("--sem-langfuse", action="store_true", help="não sincroniza dataset nem registra experimento")
    a.add_argument("--nota", default="", help="o que mudou desde a última rodada (aparece na tela Avaliação e no Langfuse)")
    args = ap.parse_args()
    if args.cmd == "panel":
        from .panel import serve_panel
        serve_panel(args.port)
    elif args.cmd == "mcp-ops":
        from .mcp_ops import serve
        serve()
    elif args.cmd == "worker":
        from .runtime import worker
        worker()
    elif args.cmd == "keys":
        from .keys import sync_all
        for name, status in sync_all().items():
            print(f"{name}: {status}")
    elif args.cmd == "avaliar":
        import logging
        logging.getLogger("httpx").setLevel(logging.WARNING)
        from . import avaliacao
        if not args.dataset:
            print("provas:", ", ".join(avaliacao.listar()))
            return
        r = avaliacao.rodada(args.dataset, vezes=args.vezes, modelo=args.modelo, so=args.so, langfuse=not args.sem_langfuse,
                              nota=args.nota)
        print(avaliacao.relatorio(r))


if __name__ == "__main__":
    main()
