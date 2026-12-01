"""Start the local web app and its installed optional vision service."""

import os
import argparse
import socket
import subprocess
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description="Iniciar o Precifica")
    parser.add_argument("--rede", action="store_true", help="Permitir acesso de dispositivos na mesma rede")
    parser.add_argument("--port", type=int, default=8000)
    arguments = parser.parse_args()
    if not 1 <= arguments.port <= 65535:
        parser.error("A porta deve estar entre 1 e 65535.")
    os.chdir(ROOT)
    ollama = ROOT / ".runtime" / "ollama" / "ollama.exe"
    if ollama.exists():
        try:
            with socket.create_connection(("127.0.0.1", 11434), timeout=1):
                pass
        except OSError:
            environment = os.environ.copy()
            environment["OLLAMA_HOST"] = "127.0.0.1:11434"
            environment["OLLAMA_MODELS"] = str(ROOT / ".runtime" / "models")
            with (ROOT / ".runtime" / "ollama-launch.log").open("a", encoding="utf-8") as log:
                subprocess.Popen([str(ollama), "serve"], cwd=ROOT, env=environment,
                                 stdout=log, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW)
    print(f"Precifica disponível em http://127.0.0.1:{arguments.port}/app.html", flush=True)
    if arguments.rede:
        print("Acesso pela rede habilitado. Use apenas em uma rede de confiança.", flush=True)
    uvicorn.run("backend.main:app", host="0.0.0.0" if arguments.rede else "127.0.0.1", port=arguments.port)


if __name__ == "__main__":
    main()
