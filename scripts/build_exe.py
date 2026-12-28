#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Compatibilité : redirige vers la chaîne PowerShell officielle de packaging.

La seule recette de construction maintenue est build_exe.ps1, alignée sur
VisionLab.spec et le smoke test de l'exécutable. Ce wrapper évite de conserver
une seconde configuration PyInstaller divergente.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Construire Vision Lab pour Windows.")
    parser.add_argument("--skip-tests", action="store_true", help="Ignorer compileall et les tests unitaires.")
    parser.add_argument("--force", action="store_true", help="Recréer l'environnement virtuel de construction.")
    args = parser.parse_args()

    if sys.platform != "win32":
        parser.error("Le packaging Vision Lab est pris en charge par ce script sous Windows uniquement.")

    root = Path(__file__).resolve().parents[1]
    script = root / "build_exe.ps1"
    if not script.is_file():
        print(f"Script de construction introuvable : {script}", file=sys.stderr)
        return 2

    shell = shutil.which("pwsh.exe") or shutil.which("powershell.exe")
    if shell is None:
        print("PowerShell est introuvable.", file=sys.stderr)
        return 2

    command = [
        shell,
        "-NoProfile",
        "-ExecutionPolicy", "Bypass",
        "-File", str(script),
    ]
    if args.skip_tests:
        command.append("-SkipTests")
    if args.force:
        command.append("-Force")

    return subprocess.run(command, cwd=root, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
