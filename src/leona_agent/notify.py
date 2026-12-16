"""Avisos ao dono. Hoje: notificação do macOS + linha no terminal. Telegram/Slack entram aqui depois."""
import subprocess
import sys


def notify(title: str, message: str) -> None:
    print(f"[aviso] {title}: {message}", flush=True)
    if sys.platform != "darwin":
        return
    script = f'display notification {_q(message)} with title {_q(title)}'
    subprocess.run(["osascript", "-e", script], capture_output=True, check=False)


def _q(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"')[:220] + '"'
