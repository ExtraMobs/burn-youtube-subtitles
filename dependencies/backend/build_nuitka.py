from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Empacota o backend CLI com Nuitka.")
    parser.add_argument(
        "--onefile",
        action="store_true",
        help="Gera um único executável portátil em vez de pasta standalone.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parent / "dist",
        help="Diretório de saída do build Nuitka.",
    )
    args = parser.parse_args()

    backend_dir = Path(__file__).resolve().parent
    entry_script = backend_dir / "src" / "main.py"
    assets_dir = backend_dir / "src" / "assets"
    exe_name = "burn-youtube-subtitle.exe" if os.name == "nt" else "burn-youtube-subtitle"

    command = [
        sys.executable,
        "-m",
        "nuitka",
        "--standalone",
        *(["--onefile"] if args.onefile else []),
        f"--output-dir={args.output_dir}",
        f"--output-filename={exe_name}",
        f"--include-data-dir={assets_dir}=src/assets",
        "--assume-yes-for-downloads",
        "--nofollow-import-to=playwright",
        str(entry_script),
    ]
    print("Executando:", " ".join(command))
    return subprocess.call(command, cwd=backend_dir)


if __name__ == "__main__":
    raise SystemExit(main())
