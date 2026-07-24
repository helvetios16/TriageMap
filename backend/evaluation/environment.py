"""Captura del entorno de ejecución para congelar la reproducibilidad.

Registra versión de Python, versiones de las librerías clave, plataforma/hardware
y el SHA de git, de modo que otro investigador pueda recrear las mismas
condiciones. Se materializa en evaluation/env-lock.json.
"""
from __future__ import annotations

import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

# Librerías cuyo versionado afecta a los resultados numéricos.
PACKAGES = [
    "numpy", "scipy", "scikit-learn", "pandas",
    "sentence-transformers", "torch", "transformers",
    "rank-bm25", "networkx", "umap-learn",
    "fastapi", "uvicorn",
]


def _pkg_versions() -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for p in PACKAGES:
        try:
            out[p] = metadata.version(p)
        except metadata.PackageNotFoundError:
            out[p] = None
    return out


def _git_sha() -> str | None:
    try:
        return (
            subprocess.check_output(
                ["git", "rev-parse", "HEAD"],
                cwd=Path(__file__).resolve().parent,
                stderr=subprocess.DEVNULL,
            )
            .decode()
            .strip()
        )
    except Exception:
        return None


def capture(stamp: str | None = None) -> dict:
    return {
        "captured_at": stamp or datetime.now(timezone.utc).isoformat(),
        "git_sha": _git_sha(),
        "python": sys.version.split()[0],
        "platform": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "processor": platform.processor() or None,
        },
        "packages": _pkg_versions(),
    }


def write(path: Path, stamp: str | None = None) -> dict:
    env = capture(stamp)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(env, indent=2, ensure_ascii=False) + "\n")
    return env
