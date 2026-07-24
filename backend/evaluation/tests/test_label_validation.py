"""Tests de la validación de la etiqueta `closer` (Fase 6).

Guardan los hallazgos que sostienen la interpretación de la etiqueta: cierres muy
concentrados, missingness no aleatoria (issues abiertas) y ausencia de fuga por
near-duplicados en el corte temporal.

Correr:  cd backend && uv run python -m evaluation.tests.test_label_validation
"""
from __future__ import annotations

from evaluation.dataset import load
from evaluation.label_validation import analyze, gini, norm_entropy

_OUT = analyze(load())


def test_metric_ranges():
    assert 0.0 <= gini([1, 1, 1, 1]) < 1e-9  # distribución uniforme -> Gini ~0
    assert gini([10, 0, 0, 0]) > 0.6          # concentrada -> Gini alto
    assert 0.0 <= norm_entropy([1, 1, 1, 1]) <= 1.0


def test_closes_are_concentrated():
    c = _OUT["concentration"]
    assert c["gini"] > 0.7                     # cierres muy concentrados
    assert c["top1_share"] > 0.2               # un solo dev cierra buena parte


def test_missing_closer_is_mnar():
    m = _OUT["missing_closer_mnar"]
    # La mayoría de las incidencias sin cerrador siguen abiertas (sin cierre):
    assert m["still_open_no_close_event"] > 0.9 * m["n_without_closer"]


def test_no_near_dup_leakage_in_temporal_split():
    d = _OUT["near_dup_temporal"]
    assert d["same_closer_near_dup_rate"] < 0.02   # fuga por duplicados: despreciable


def test_silent_rate_is_a_minority():
    # La mayoría de los cerradores participan técnicamente (comentan) en su issue.
    assert _OUT["silent_closes"]["silent_rate"] < 0.5


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print(f"ok  {fn.__name__}")
    print(f"\n{len(fns)} tests OK")
