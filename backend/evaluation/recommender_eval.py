"""Evaluación del recomendador con split TEMPORAL, líneas base, ablations e IC.

Corrige el defecto central de la evaluación previa (medía un proxy centroide con
split aleatorio). Aquí:

  * Split TEMPORAL global (sin fuga de futuro): corte en el percentil (1-test_frac)
    de la fecha de CREACIÓN. El pool de evidencia son incidencias CERRADAS antes
    del corte; el test son incidencias CREADAS tras el corte. Como
    cierre < corte <= creación_test, ninguna evidencia es posterior a su consulta.
  * Recomendador REAL s_d = Σ_j sim(b,j)·e^{-λ·Δt_j}, con los vecinos N(b)
    recomputados SOLO con el pasado por fusión RRF(coseno MiniLM + BM25). No se usa
    la tabla `edges` precomputada (mezcla vecinos futuros).
  * Δt_j = (creación_b − cierre_j) en años; λ del config (0.5/año).
  * Etiqueta = closer (ground truth de quién cerró).

Métodos comparados: s_d completo, ablations (sin BM25 = solo coseno; sin
decaimiento; solo BM25) y líneas base (frecuencia de cierres, aleatorio), más el
proxy-centroide del artículo previo para exhibir la brecha metodológica.

Estadística: IC bootstrap percentil (95%) del MRR y prueba de Wilcoxon sobre el
reciprocal-rank por incidencia (s_d vs. cada rival).

Uso:
  cd backend && uv run python -m evaluation.recommender_eval
  # opcional: --bootstrap 2000 --out evaluation/results/recommender.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from scipy.stats import wilcoxon

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from text_clean import tokens as clean_tokens  # noqa: E402

from .config import CONFIG  # noqa: E402
from .dataset import load  # noqa: E402

# Nº de vecinos de evidencia (N(b)) sobre los que se agrega s_d. Elección de
# evaluación, no del pipeline de producción.
EVIDENCE_K = 50
NOBODY = {"", "nobody", "nobody@mozilla.org", "ghost"}
SECONDS_PER_YEAR = 365.25 * 86400.0


def _valid_dev(d) -> bool:
    if not d:
        return False
    s = str(d).strip().lower()
    return s not in NOBODY and "[bot]" not in s


def _rankdata_desc(scores: np.ndarray) -> np.ndarray:
    """Rangos 0-based por puntaje descendente (0 = mejor). Sin desempates finos."""
    order = np.argsort(-scores, kind="stable")
    ranks = np.empty(len(scores), dtype=int)
    ranks[order] = np.arange(len(scores))
    return ranks


def _load_texts(bug_ids: np.ndarray) -> dict[int, list[str]]:
    """Tokens BM25 (limpieza de producción) de 'summary. description' por bug."""
    import sqlite3

    con = sqlite3.connect(str(CONFIG.paths.db))
    con.row_factory = sqlite3.Row
    raw = {
        int(r["bug_id"]): f"{r['summary'] or ''}. {r['description'] or ''}"
        for r in con.execute("SELECT bug_id, summary, description FROM bugs")
    }
    con.close()
    return {int(i): clean_tokens(raw.get(int(i), "")) for i in bug_ids}


# ---------------------------------------------------------------------------
# Protocolo y datos
# ---------------------------------------------------------------------------
def build_split(win, test_frac: float):
    """Devuelve índices (pool, test) del split temporal global y metadatos.

    Fechas como int64 segundos; NaT se detecta con np.isnat (convertir NaT a float
    da un finito enorme, no NaN, así que isfinite NO sirve para filtrarlo).
    """
    created_dt = win.created.astype("datetime64[s]")
    closed_dt = win.closed.astype("datetime64[s]")
    created = created_dt.astype("int64")             # seg desde epoch; NaT -> INT64_MIN
    closed = closed_dt.astype("int64")
    has_closer = np.array([_valid_dev(c) for c in win.closer])
    valid = has_closer & ~np.isnat(created_dt) & ~np.isnat(closed_dt)

    idx = np.where(valid)[0]
    cutoff = int(np.quantile(created[idx].astype("float64"), 1.0 - test_frac))

    pool = idx[closed[idx] < cutoff]                 # evidencia: cerrada antes del corte
    test = idx[created[idx] >= cutoff]               # consulta: creada tras el corte
    return pool, test, cutoff, created, closed


# ---------------------------------------------------------------------------
# Recomendadores (todos devuelven, por bug de test, el ranking de candidatos)
# ---------------------------------------------------------------------------
def evaluate(win, *, bootstrap: int, seed: int):
    cfg = CONFIG
    lam = cfg.recommender.decay_lambda
    rng = np.random.default_rng(seed)

    pool, test, cutoff, created, closed = build_split(win, cfg.eval_split.test_frac)
    texts = _load_texts(win.bug_ids)

    vecs = win.vectors.astype(np.float32)
    vecs = vecs / (np.linalg.norm(vecs, axis=1, keepdims=True) + 1e-9)
    pool_vecs = vecs[pool]
    closer = np.array([str(c).strip() for c in win.closer])

    # Candidatos: devs con >= min_closed cierres en el POOL (sin mirar el futuro).
    from collections import Counter
    pool_closer = closer[pool]
    counts = Counter(pool_closer.tolist())
    candidates = sorted(d for d, n in counts.items()
                        if _valid_dev(d) and n >= cfg.eval_split.min_closed)
    cpos = {d: j for j, d in enumerate(candidates)}
    C = len(candidates)

    # Evidencia por dev (posición en pool) para agregación por candidato.
    pool_dev_pos = np.array([cpos.get(d, -1) for d in pool_closer])

    # BM25 sobre el pool (una vez).
    from rank_bm25 import BM25Okapi
    pool_tokens = [texts[int(win.bug_ids[i])] for i in pool]
    bm25 = BM25Okapi([t or ["_"] for t in pool_tokens])

    # Perfiles centroide (proxy del artículo previo) por candidato, sobre el pool.
    prof = np.zeros((C, pool_vecs.shape[1]), dtype=np.float32)
    for i_local, d in enumerate(pool_closer):
        j = cpos.get(d, -1)
        if j >= 0:
            prof[j] += pool_vecs[i_local]
    prof /= (np.linalg.norm(prof, axis=1, keepdims=True) + 1e-9)
    freq = np.array([counts[d] for d in candidates], dtype=float)

    methods = ["sd_full", "sd_sbert_only", "sd_no_decay", "bm25_only",
               "centroid_proxy", "frequency", "random"]
    recip = {m: [] for m in methods}          # reciprocal rank por bug de test
    hit = {m: {k: [] for k in cfg.eval_split.ks} for m in methods}
    covered = []                              # ¿el closer real es candidato?
    n_cand_per = []

    for i in test:
        true_dev = closer[i]
        in_cands = true_dev in cpos
        covered.append(in_cands)
        n_cand_per.append(C)

        cos = pool_vecs @ vecs[i]                        # (P,) coseno a cada evidencia
        lex = np.asarray(bm25.get_scores(texts[int(win.bug_ids[i])] or ["_"]))
        age = np.maximum(0.0, (created[i] - closed[pool]).astype("float64") / SECONDS_PER_YEAR)
        decay = np.exp(-lam * age)

        r_cos = _rankdata_desc(cos)
        r_lex = _rankdata_desc(lex)
        rrf = 1.0 / (cfg.neighbors.rrf_k + r_cos) + 1.0 / (cfg.neighbors.rrf_k + r_lex)

        def aggregate(neigh_idx, weights):
            s = np.zeros(C)
            dev_pos = pool_dev_pos[neigh_idx]
            w = weights[neigh_idx]
            np.add.at(s, dev_pos[dev_pos >= 0], w[dev_pos >= 0])
            return s

        topk = lambda score: np.argsort(-score)[:EVIDENCE_K]

        scores = {
            "sd_full":       aggregate(topk(rrf), cos * decay),
            "sd_sbert_only": aggregate(topk(cos), cos * decay),
            "sd_no_decay":   aggregate(topk(rrf), cos),
            "bm25_only":     aggregate(topk(lex), cos * decay),
            "centroid_proxy": (vecs[i] @ prof.T),
            "frequency":     freq.copy(),
        }

        for m, sc in scores.items():
            if in_cands:
                rank = int((_rankdata_desc(sc))[cpos[true_dev]])   # 0-based
                recip[m].append(1.0 / (rank + 1))
                for k in cfg.eval_split.ks:
                    hit[m][k].append(1.0 if rank < k else 0.0)
            else:
                recip[m].append(0.0)
                for k in cfg.eval_split.ks:
                    hit[m][k].append(0.0)

        # Aleatorio: posición uniforme del closer entre C candidatos.
        if in_cands:
            rrank = int(rng.integers(0, C))
            recip["random"].append(1.0 / (rrank + 1))
            for k in cfg.eval_split.ks:
                hit["random"][k].append(1.0 if rrank < k else 0.0)
        else:
            recip["random"].append(0.0)
            for k in cfg.eval_split.ks:
                hit["random"][k].append(0.0)

    # Métricas + IC bootstrap del MRR.
    def ci(arr):
        a = np.asarray(arr)
        idxs = rng.integers(0, len(a), size=(bootstrap, len(a)))
        boot = a[idxs].mean(axis=1)
        return [round(float(np.percentile(boot, 2.5)), 4),
                round(float(np.percentile(boot, 97.5)), 4)]

    results = {}
    for m in methods:
        r = np.asarray(recip[m])
        results[m] = {
            "mrr": round(float(r.mean()), 4),
            "mrr_ci95": ci(r),
            **{f"top{k}": round(float(np.mean(hit[m][k])), 4) for k in cfg.eval_split.ks},
        }

    # Wilcoxon: s_d vs cada rival sobre el reciprocal-rank pareado por bug.
    base = np.asarray(recip["sd_full"])
    wil = {}
    for m in methods:
        if m == "sd_full":
            continue
        d = base - np.asarray(recip[m])
        if np.any(d != 0):
            stat, p = wilcoxon(base, np.asarray(recip[m]), zero_method="wilcox")
            wil[m] = {"p_value": round(float(p), 6),
                      "sd_full_better": bool(base.mean() > np.asarray(recip[m]).mean())}
        else:
            wil[m] = {"p_value": None, "sd_full_better": None}

    return {
        "protocol": {
            "split": "temporal_global",
            "test_frac": cfg.eval_split.test_frac,
            "cutoff": str(np.datetime64(int(cutoff), "s")),
            "min_closed": cfg.eval_split.min_closed,
            "evidence_k": EVIDENCE_K,
            "lambda": lam,
            "seed": seed,
            "bootstrap": bootstrap,
        },
        "data": {
            "pool_size": int(len(pool)),
            "test_size": int(len(test)),
            "n_candidates": C,
            "coverage": round(float(np.mean(covered)), 4),
        },
        "methods": results,
        "wilcoxon_vs_sd_full": wil,
    }


def _md_table(out) -> str:
    ks = CONFIG.eval_split.ks
    head = "| Método | MRR | IC95% MRR | " + " | ".join(f"top-{k}" for k in ks) + " |"
    sep = "|" + "---|" * (3 + len(ks))
    rows = [head, sep]
    for m, r in out["methods"].items():
        ci = f"[{r['mrr_ci95'][0]:.3f}, {r['mrr_ci95'][1]:.3f}]"
        cells = " | ".join(f"{r[f'top{k}']*100:.1f}%" for k in ks)
        rows.append(f"| {m} | {r['mrr']:.3f} | {ci} | {cells} |")
    return "\n".join(rows)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bootstrap", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=CONFIG.seed)
    ap.add_argument("--out", type=str, default="evaluation/results/recommender.json")
    a = ap.parse_args()

    win = load()
    out = evaluate(win, bootstrap=a.bootstrap, seed=a.seed)

    outp = Path(a.out)
    outp.parent.mkdir(parents=True, exist_ok=True)
    outp.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")

    print(json.dumps(out["protocol"] | out["data"], indent=2, ensure_ascii=False))
    print()
    print(_md_table(out))
    print()
    print("Wilcoxon (s_d_full vs rival):")
    for m, w in out["wilcoxon_vs_sd_full"].items():
        print(f"  {m:16s} p={w['p_value']}  sd_full_mejor={w['sd_full_better']}")


if __name__ == "__main__":
    main()
