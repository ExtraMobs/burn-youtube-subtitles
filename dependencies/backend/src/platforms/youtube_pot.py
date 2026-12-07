from __future__ import annotations

import logging
import os
import shutil
import socket
import subprocess
import tempfile
import time
from contextlib import contextmanager
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Iterator, TextIO
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener


LOG = logging.getLogger(__name__)
PROVIDER_VERSION = "1.3.1"
PROVIDER_REPOSITORY = "https://github.com/Brainicism/bgutil-ytdlp-pot-provider.git"
PROVIDER_START_TIMEOUT = 120.0


def default_provider_directory() -> Path:
    if os.name == "nt" and (local_app_data := os.environ.get("LOCALAPPDATA")):
        cache = Path(local_app_data)
    elif xdg_cache := os.environ.get("XDG_CACHE_HOME"):
        cache = Path(xdg_cache)
    else:
        cache = Path.home() / ".cache"
    return cache / "burn-youtube-subtitle" / "bgutil-ytdlp-pot-provider"


def configured_provider(directory: Path | None = None) -> Path | None:
    server = (directory or default_provider_directory()) / "server"
    build = server / "build"
    ready = (build / "main.js").is_file() and (build / "generate_once.js").is_file()
    return server.resolve() if ready else None


def _command(name: str) -> str:
    if executable := shutil.which(name):
        return executable
    raise RuntimeError(f"'{name}' não foi encontrado no PATH")


def setup_provider(directory: Path | None = None) -> Path:
    try:
        version("bgutil-ytdlp-pot-provider")
    except PackageNotFoundError as error:
        raise RuntimeError(
            "O plugin bgutil-ytdlp-pot-provider não está instalado; "
            "execute novamente 'python -m pip install -e .'"
        ) from error

    git, node, npm, npx = map(_command, ("git", "node", "npm", "npx"))
    root = (directory or default_provider_directory()).resolve()
    if not root.exists():
        root.parent.mkdir(parents=True, exist_ok=True)
        LOG.info("Baixando o provedor de PO Token %s em %s", PROVIDER_VERSION, root)
        _run([git, "clone", "--single-branch", "--branch", PROVIDER_VERSION,
              PROVIDER_REPOSITORY, str(root)])
    elif not (root / ".git").is_dir():
        raise RuntimeError(
            f"O diretório do provedor já existe, mas não contém o repositório esperado: {root}"
        )

    server = root / "server"
    if not (server / "package-lock.json").is_file():
        raise RuntimeError(f"Instalação incompleta do provedor em {root}")
    if configured := configured_provider(root):
        LOG.info("Provedor de PO Token pronto em %s", configured)
        return configured
    LOG.info("Preparando o gerador de PO Token com %s", node)
    _run([npm, "ci"], cwd=server)
    _run([npx, "tsc"], cwd=server)
    configured = configured_provider(root)
    if configured is None:
        raise RuntimeError("A compilação terminou sem produzir os scripts esperados em server/build")
    LOG.info("Provedor de PO Token pronto em %s", configured)
    return configured


@contextmanager
def running_provider(server: Path, timeout: float = PROVIDER_START_TIMEOUT) -> Iterator[str]:
    node = _command("node")
    port = _available_port()
    base_url = f"http://127.0.0.1:{port}"
    log = tempfile.TemporaryFile(mode="w+t", encoding="utf-8")
    process = subprocess.Popen(
        [node, str(server / "build" / "main.js"), "--port", str(port)],
        cwd=server,
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    try:
        LOG.info("Iniciando servidor de PO Token; aguarde até %.0fs", timeout)
        _wait_until_ready(process, log, base_url, timeout)
        LOG.info("Servidor de PO Token pronto em %s", base_url)
        yield base_url
    finally:
        _stop(process)
        log.close()
        LOG.info("Servidor de PO Token encerrado")


def _available_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def _wait_until_ready(process: subprocess.Popen[bytes], log: TextIO,
                      base_url: str, timeout: float) -> None:
    opener = build_opener(ProxyHandler({}))
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"O servidor de PO Token terminou durante a inicialização:\n{_log(log)}")
        try:
            with opener.open(f"{base_url}/ping", timeout=1) as response:
                if response.status == 200:
                    return
        except (OSError, URLError):
            time.sleep(0.25)
    raise RuntimeError(
        f"O servidor de PO Token não iniciou em {timeout:.0f}s:\n{_log(log)}"
    )


def _log(log: TextIO) -> str:
    log.flush()
    log.seek(0)
    return log.read().strip() or "sem saída do processo Node"


def _stop(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def _run(command: list[str], cwd: Path | None = None) -> None:
    try:
        subprocess.run(command, cwd=cwd, check=True)
    except subprocess.CalledProcessError as error:
        raise RuntimeError(
            f"Falha ao executar {Path(command[0]).name} (código {error.returncode})"
        ) from error
