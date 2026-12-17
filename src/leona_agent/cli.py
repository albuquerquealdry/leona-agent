"""leona panel | leona keys sync"""
import argparse


def main() -> None:
    ap = argparse.ArgumentParser(prog="leona")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("panel", help="abre o painel em http://localhost:8088")
    p.add_argument("--port", type=int, default=8088)
    k = sub.add_parser("keys", help="chaves virtuais dos gatos no gateway")
    k.add_argument("action", choices=["sync"])
    args = ap.parse_args()
    if args.cmd == "panel":
        from .panel import serve_panel
        serve_panel(args.port)
    elif args.cmd == "keys":
        from .keys import sync_all
        for name, status in sync_all().items():
            print(f"{name}: {status}")


if __name__ == "__main__":
    main()
