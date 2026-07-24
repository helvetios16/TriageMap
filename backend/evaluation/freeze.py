"""Congela la reproducibilidad del experimento.

Escribe evaluation/env-lock.json (entorno) e imprime un resumen JSON con la
configuración completa y un recuento de los datos de la ventana OpenJ9. Es el
punto de partida verificable sobre el que se apoyan las Fases 5-7.

Uso:
  cd backend && uv run python -m evaluation.freeze
"""
from __future__ import annotations

import json

from . import config, environment
from .dataset import load


def _lambda_matches_service() -> bool | None:
    """Verifica que λ del config coincida con el del servicio (producción)."""
    try:
        from app.routers.bugs import DECAY_LAMBDA
    except Exception:
        return None
    return abs(DECAY_LAMBDA - config.CONFIG.recommender.decay_lambda) < 1e-9


def main() -> None:
    env = environment.write(config.CONFIG.paths.env_lock)
    win = load()

    checks = {
        "vectors_aligned_with_db": len(win) == len(win.bug_ids),
        "n_bugs_is_5518": len(win) == 5518,
        "k_clusters_is_60": len(set(win.cluster_id.tolist())) == 60,
        "lambda_matches_service": _lambda_matches_service(),
    }

    summary = {
        "config": config.as_dict(),
        "data": {
            "n_bugs": len(win),
            "k_clusters": len(set(win.cluster_id.tolist())),
            "closer_coverage": int(sum(1 for c in win.closer if c)),
            "component_coverage": int(sum(1 for c in win.component if c)),
            "assignee_coverage": int(sum(1 for a in win.assigned_to if a)),
        },
        "checks": checks,
        "environment": env,
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
