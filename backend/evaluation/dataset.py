"""Carga determinista de la ventana OpenJ9 para evaluación.

Alinea los embeddings (.npy) con las filas de la DB por bug_id y expone las
señales que las evaluaciones necesitan: cluster y component (agrupamiento),
closer y assignee (etiqueta/recomendador) y fechas (split temporal de la Fase 5).

No re-ejecuta el pipeline: reutiliza las mismas 60 asignaciones de cluster y los
mismos vectores MiniLM que sirve la interfaz, para que la evaluación mida el
sistema en producción y no un experimento aparte.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .config import CONFIG, Paths


@dataclass(frozen=True)
class Window:
    bug_ids: np.ndarray       # (N,) int64, orden canónico = el del .npy
    vectors: np.ndarray       # (N, 384) float32
    cluster_id: np.ndarray    # (N,) int
    component: np.ndarray     # (N,) object (str | None)
    closer: np.ndarray        # (N,) object (str | None) — etiqueta de capacidad
    assigned_to: np.ndarray   # (N,) object (str | None) — asignatario nominal
    created: np.ndarray       # (N,) datetime64[s] (NaT si falta)
    closed: np.ndarray        # (N,) datetime64[s] = creación + ttr_days (NaT si falta)

    def __len__(self) -> int:
        return len(self.bug_ids)


def _dates(vals) -> np.ndarray:
    out = []
    for v in vals:
        if not v:
            out.append(np.datetime64("NaT"))
            continue
        try:
            # Tolera ISO con sufijo Z y microsegundos; recorta a segundos.
            s = str(v).replace("Z", "").replace("T", " ").strip()[:19]
            out.append(np.datetime64(s))
        except Exception:
            out.append(np.datetime64("NaT"))
    return np.array(out, dtype="datetime64[s]")


def load(paths: Paths | None = None) -> Window:
    p = paths or CONFIG.paths
    vectors = np.load(p.vectors)
    ids = np.load(p.vector_ids).astype(np.int64)

    con = sqlite3.connect(str(p.db))
    con.row_factory = sqlite3.Row
    rows = {
        int(r["bug_id"]): r
        for r in con.execute(
            "SELECT b.bug_id, b.cluster_id, b.component, b.assigned_to, "
            "b.creation_time, x.closer, x.ttr_days "
            "FROM bugs b LEFT JOIN bug_extra x ON x.bug_id = b.bug_id"
        )
    }
    con.close()

    missing = [int(i) for i in ids if int(i) not in rows]
    if missing:
        raise ValueError(
            f"{len(missing)} bug_ids de los vectores no están en la DB "
            f"(ej: {missing[:3]}). ¿Desalineación .npy vs {p.db.name}?"
        )

    def col(key: str) -> np.ndarray:
        return np.array([rows[int(i)][key] for i in ids], dtype=object)

    created = _dates([rows[int(i)]["creation_time"] for i in ids])
    closed = _closed_from_ttr(created, [rows[int(i)]["ttr_days"] for i in ids])

    return Window(
        bug_ids=ids,
        vectors=vectors,
        cluster_id=np.array([int(rows[int(i)]["cluster_id"]) for i in ids]),
        component=col("component"),
        closer=col("closer"),
        assigned_to=col("assigned_to"),
        created=created,
        closed=closed,
    )


def _closed_from_ttr(created: np.ndarray, ttr_days: list) -> np.ndarray:
    """Tiempo de cierre = creación + ttr_days (last_change_time viene vacío en la DB)."""
    out = []
    for cr, t in zip(created, ttr_days):
        if np.isnat(cr) or t is None:
            out.append(np.datetime64("NaT"))
        else:
            out.append(cr + np.timedelta64(int(round(float(t) * 86400)), "s"))
    return np.array(out, dtype="datetime64[s]")
