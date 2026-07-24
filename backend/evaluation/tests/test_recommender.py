"""Tests del harness de evaluación del recomendador (Fase 5).

Guardan las dos garantías que hacen creíbles los resultados: (1) el split
temporal no tiene fuga de futuro y (2) el recomendador real supera al azar, al
proxy-centroide del artículo previo y a la línea base de frecuencia.

Correr:  cd backend && uv run python -m evaluation.tests.test_recommender
   o:    cd backend && uv run pytest evaluation/tests -q
"""
from __future__ import annotations

import numpy as np

from evaluation.dataset import load
from evaluation.recommender_eval import build_split, evaluate

_WIN = load()


def test_alignment():
    assert len(_WIN) == 5518
    assert _WIN.vectors.shape == (5518, 384)


def test_no_future_leakage():
    pool, test, cutoff, created, closed = build_split(_WIN, 0.2)
    assert len(pool) > 0 and len(test) > 0
    # Toda la evidencia se cerró antes de que se creara cualquier consulta.
    assert closed[pool].max() <= created[test].min()


def test_split_is_a_partition_by_time():
    pool, test, cutoff, created, closed = build_split(_WIN, 0.2)
    assert set(pool.tolist()).isdisjoint(test.tolist())
    assert closed[pool].max() < cutoff <= created[test].min()


def test_sd_full_beats_baselines():
    out = evaluate(_WIN, bootstrap=200, seed=42)
    m = out["methods"]
    wil = out["wilcoxon_vs_sd_full"]
    # Supera claramente al azar.
    assert m["sd_full"]["mrr"] > 2 * m["random"]["mrr"]
    # Supera al proxy-centroide (el método que reportaba el artículo) y a
    # frecuencia, y las diferencias son significativas (Wilcoxon p<0.05).
    for rival in ("centroid_proxy", "frequency", "random"):
        assert m["sd_full"]["mrr"] > m[rival]["mrr"]
        assert wil[rival]["p_value"] is not None and wil[rival]["p_value"] < 0.05
        assert wil[rival]["sd_full_better"] is True
    # Coverage razonable (la mayoría de los test tienen a su cerrador como candidato).
    assert out["data"]["coverage"] > 0.8


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print(f"ok  {fn.__name__}")
    print(f"\n{len(fns)} tests OK")
