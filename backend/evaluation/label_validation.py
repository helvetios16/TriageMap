"""Validez de constructo de la etiqueta de capacidad `closer` (Fase 6).

La premisa del sistema es "quien cierra una incidencia demuestra saber
resolverla". La revisión objeta que el cerrador puede ser un mantenedor con
permisos de cierre ejecutando un acto administrativo (autoridad), no
necesariamente el resolutor técnico (competencia). Este módulo reúne evidencia
para pesar ambas lecturas, con las señales disponibles en la ventana OpenJ9:

  1. Concentración de cierres (Gini, entropía, cuota del top-k). Muy concentrada
     favorece la lectura de autoridad (pocos mantenedores cierran casi todo).
  2. Composición de roles de los cierres (MEMBER vs CONTRIBUTOR vs NONE). Solo
     los MEMBER tienen permiso de cierre sobre trabajo ajeno; si dominan, la
     etiqueta mide autoridad.
  3. Cierres "silenciosos": el cerrador NO comentó en la incidencia que cerró.
     Cerrar sin participación técnica visible favorece la lectura administrativa.
  4. Cerrador vs asignatario nominal, cruzado con el rol.
  5. Cierres ligados a un commit (SHA en el timeline) vs cierres manuales.
  6. MNAR: qué distingue al ~30% sin cerrador (state_reason, ¿siguen abiertas?).
  7. Near-duplicados que cruzan el corte temporal y comparten cerrador (riesgo de
     fuga trivial en la evaluación de la Fase 5).

Uso:
  cd backend && uv run python -m evaluation.label_validation
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
from collections import Counter
from pathlib import Path

import numpy as np

from .config import CONFIG
from .dataset import load
from .recommender_eval import _valid_dev, build_split

ROLE_RANK = {"NONE": 1, "CONTRIBUTOR": 2, "COLLABORATOR": 3, "MEMBER": 3, "OWNER": 4}
SHA_RE = re.compile(r"^[0-9a-f]{40}$")


def gini(values: np.ndarray) -> float:
    """Índice de Gini de la distribución de cierres (0=igual, 1=un solo dev)."""
    x = np.sort(np.asarray(values, dtype=float))
    n = len(x)
    if n == 0 or x.sum() == 0:
        return 0.0
    return float((2 * np.arange(1, n + 1) - n - 1).dot(x) / (n * x.sum()))


def norm_entropy(counts: np.ndarray) -> float:
    """Entropía de Shannon normalizada (0=concentrado, 1=uniforme)."""
    p = np.asarray(counts, dtype=float)
    p = p[p > 0] / p.sum()
    if len(p) <= 1:
        return 0.0
    return float(-(p * np.log(p)).sum() / np.log(len(p)))


def _dev_roles(con: sqlite3.Connection) -> dict[str, str]:
    """Rol de cada desarrollador = el más alto visto en sus comentarios."""
    best: dict[str, int] = {}
    for creator, assoc in con.execute(
        "SELECT creator, author_assoc FROM comments WHERE creator IS NOT NULL"
    ):
        r = ROLE_RANK.get((assoc or "").upper(), 0)
        if r > best.get(creator, 0):
            best[creator] = r
    rank_to_role = {1: "NONE", 2: "CONTRIBUTOR", 3: "MEMBER", 4: "OWNER"}
    return {d: rank_to_role.get(r, "NONE") for d, r in best.items()}


def analyze(win) -> dict:
    con = sqlite3.connect(str(CONFIG.paths.db))
    con.row_factory = sqlite3.Row

    closer = np.array([str(c).strip() if c else "" for c in win.closer])
    valid = np.array([_valid_dev(c) for c in win.closer])
    bug_ids = win.bug_ids
    n = len(bug_ids)

    # ------- 1. Concentración de cierres -------
    counts = Counter(closer[valid].tolist())
    freqs = np.array(sorted(counts.values(), reverse=True), dtype=float)
    total = int(freqs.sum())
    concentration = {
        "n_closed_with_closer": total,
        "n_distinct_closers": len(counts),
        "gini": round(gini(freqs), 3),
        "norm_entropy": round(norm_entropy(freqs), 3),
        "top1_share": round(float(freqs[0] / total), 3),
        "top5_share": round(float(freqs[:5].sum() / total), 3),
        "top1_closer": counts.most_common(1)[0],
    }

    # ------- 2. Composición de roles de los cierres -------
    roles = _dev_roles(con)
    role_of_close = [roles.get(closer[i], "UNKNOWN") for i in np.where(valid)[0]]
    role_counts = Counter(role_of_close)
    role_share = {r: round(role_counts[r] / total, 3) for r in role_counts}

    # ------- 3. Cierres silenciosos (cerrador no comentó su incidencia) -------
    commenters: dict[int, set[str]] = {}
    for bid, creator in con.execute("SELECT bug_id, creator FROM comments"):
        commenters.setdefault(int(bid), set()).add(creator)
    silent = engaged = 0
    for i in np.where(valid)[0]:
        bid = int(bug_ids[i])
        if closer[i] in commenters.get(bid, set()):
            engaged += 1
        else:
            silent += 1
    silent_stats = {
        "silent_closes": silent,
        "engaged_closes": engaged,
        "silent_rate": round(silent / total, 3),
    }

    # ------- 4. Cerrador vs asignatario (con rol del cerrador) -------
    assignees: dict[int, set[str]] = {}
    for bid, login in con.execute("SELECT bug_id, login FROM issue_assignees"):
        assignees.setdefault(int(bid), set()).add(login)
    with_assignee = differ = 0
    differ_closer_is_member = 0
    for i in np.where(valid)[0]:
        bid = int(bug_ids[i])
        asg = assignees.get(bid, set())
        if not asg:
            continue
        with_assignee += 1
        if closer[i] not in asg:
            differ += 1
            if roles.get(closer[i]) in ("MEMBER", "OWNER"):
                differ_closer_is_member += 1
    assignee_stats = {
        "with_explicit_assignee": with_assignee,
        "closer_differs_from_assignee": differ,
        "differ_rate": round(differ / with_assignee, 3) if with_assignee else None,
        "of_those_closer_is_member_rate":
            round(differ_closer_is_member / differ, 3) if differ else None,
    }

    # ------- 5. Cierres ligados a commit vs manuales -------
    commit_linked = manual = 0
    close_actor_detail: dict[int, list] = {}
    for bid, actor, detail in con.execute(
        "SELECT bug_id, actor, detail FROM bug_timeline WHERE kind='closed'"
    ):
        close_actor_detail.setdefault(int(bid), []).append((actor, detail))
    for i in np.where(valid)[0]:
        evs = close_actor_detail.get(int(bug_ids[i]), [])
        if any(SHA_RE.match((d or "")) for _, d in evs):
            commit_linked += 1
        elif evs:
            manual += 1
    commit_stats = {
        "commit_linked_closes": commit_linked,
        "manual_closes": manual,
        "commit_linked_rate":
            round(commit_linked / (commit_linked + manual), 3)
            if (commit_linked + manual) else None,
    }

    # ------- 6. MNAR: el ~30% sin cerrador -------
    reason = {int(r["bug_id"]): r["state_reason"]
              for r in con.execute("SELECT bug_id, state_reason FROM bug_extra")}
    has_close_event = set(close_actor_detail)
    no_closer_idx = np.where(~valid)[0]
    missing = {
        "n_without_closer": int(len(no_closer_idx)),
        "state_reason": dict(Counter(reason.get(int(bug_ids[i])) for i in no_closer_idx)),
        "still_open_no_close_event":
            int(sum(1 for i in no_closer_idx if int(bug_ids[i]) not in has_close_event)),
    }

    # ------- 7. Near-duplicados que cruzan el corte temporal -------
    pool, test, cutoff, created, closed = build_split(win, CONFIG.eval_split.test_frac)
    vecs = win.vectors.astype(np.float32)
    vecs = vecs / (np.linalg.norm(vecs, axis=1, keepdims=True) + 1e-9)
    sims = vecs[test] @ vecs[pool].T
    thr = 0.95
    same_closer_dup = 0
    any_dup = 0
    pool_closer = closer[pool]
    for r, i in enumerate(test):
        near = np.where(sims[r] >= thr)[0]
        if len(near):
            any_dup += 1
            if closer[i] and closer[i] in set(pool_closer[near].tolist()):
                same_closer_dup += 1
    dup_stats = {
        "threshold": thr,
        "test_with_pool_near_dup": int(any_dup),
        "test_with_same_closer_near_dup": int(same_closer_dup),
        "same_closer_near_dup_rate": round(same_closer_dup / len(test), 3),
    }

    con.close()
    return {
        "concentration": concentration,
        "close_role_share": role_share,
        "silent_closes": silent_stats,
        "closer_vs_assignee": assignee_stats,
        "commit_vs_manual": commit_stats,
        "missing_closer_mnar": missing,
        "near_dup_temporal": dup_stats,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=str, default="evaluation/results/label_validation.json")
    a = ap.parse_args()
    out = analyze(load())
    outp = Path(a.out)
    outp.parent.mkdir(parents=True, exist_ok=True)
    outp.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
