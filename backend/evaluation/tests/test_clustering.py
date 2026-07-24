"""Tests del agrupamiento y del layout (Fase 7).

Correr:  cd backend && uv run python -m evaluation.tests.test_clustering
"""
from __future__ import annotations

from evaluation.clustering_eval import clustering_quality, layout_coherence
from evaluation.dataset import load

_WIN = load()
_Q = clustering_quality(_WIN)
_L = layout_coherence(_WIN, k=10)


def test_ami_reported_and_positive():
    ext = _Q["vs_component"]
    # AMI presente, ajustada por azar, positiva pero <= NMI (que no lo está).
    assert 0.0 < ext["ami"] <= ext["nmi"]
    assert ext["ari"] < ext["ami"]             # ARI cercano a cero


def test_silhouette_near_zero_both_metrics():
    # Baja cohesión inherente, no artefacto de usar euclídea sobre SBERT.
    assert _Q["silhouette_euclidean_raw"] < 0.1
    assert _Q["silhouette_cosine_normalized"] < 0.1


def test_local_layout_beats_umap_on_independent_metric():
    # Métrica independiente del árbol: el layout local preserva mejor las
    # vecindades del embedding que UMAP global (pero es modesto, no 20x).
    assert _L["local_cofenetic"] > _L["umap_global"]
    assert _L["local_cofenetic"] < 3 * _L["umap_global"]


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print(f"ok  {fn.__name__}")
    print(f"\n{len(fns)} tests OK")
