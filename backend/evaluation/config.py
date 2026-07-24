"""Configuración congelada del harness de evaluación (ventana OpenJ9).

Fuente única de verdad de TODOS los parámetros del experimento, para que las
evaluaciones (agrupamiento, recomendador, etiqueta) sean reproducibles y
coincidan con el pipeline de producción (precompute_openj9.py) y con el servicio
(app.routers.bugs). Ver evaluation/README.md.

Los valores replican la Tabla de parámetros del artículo. Si algo cambia en
producción, se cambia aquí y se vuelve a "congelar" (python -m evaluation.freeze).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent

# Semilla global: fija numpy, sklearn (KMeans/UMAP), spring_layout y los splits.
SEED = 42


@dataclass(frozen=True)
class Paths:
    db: Path = BACKEND_ROOT / "db" / "openj9_window.db"
    vectors: Path = BACKEND_ROOT / "data" / "openj9_minilm_vectors.npy"
    vector_ids: Path = BACKEND_ROOT / "data" / "openj9_minilm_vectors_bug_ids.npy"
    env_lock: Path = BACKEND_ROOT / "evaluation" / "env-lock.json"


@dataclass(frozen=True)
class Embedding:
    model: str = "all-MiniLM-L6-v2"
    dim: int = 384
    max_text_len: int = 1000          # chars de "título. cuerpo" que ve el encoder
    normalize: bool = True


@dataclass(frozen=True)
class Clustering:
    algorithm: str = "MiniBatchKMeans"
    k: int = 60                        # ground truth: cluster_id en la DB (60)
    random_state: int = SEED
    batch_size: int = 10_000
    n_init: int = 5
    max_iter: int = 300
    external_label: str = "component"  # validación externa (partición administrativa)


@dataclass(frozen=True)
class Neighbors:
    """Vecinos por fusión RRF de coseno (MiniLM) + BM25 léxico."""
    fusion: str = "RRF"
    rrf_k: int = 60
    bm25: str = "Okapi"                # rank_bm25.BM25Okapi
    top_k: int = 5


@dataclass(frozen=True)
class LocalLayout:
    metric: str = "cofenetic_ward"     # distancia cofenética del linkage de Ward
    knn: int = 8
    algorithm: str = "spring_layout"   # networkx
    seed: int = SEED
    iterations: int = 200


@dataclass(frozen=True)
class GlobalMap:
    algorithm: str = "UMAP"            # solo visualización, no medición
    n_neighbors: int = 15
    min_dist: float = 0.05
    random_state: int = SEED


@dataclass(frozen=True)
class Recommender:
    """Recomendador por evidencia: s_d = Σ_j sim(b,j) · e^{-λ·Δt_j}.

    decay_lambda (λ) es el decaimiento temporal por AÑO; Δt en años. Debe
    coincidir con app.routers.bugs.DECAY_LAMBDA (producción); freeze lo verifica.
    """
    decay_lambda: float = 0.5          # por año; e^{-λ·Δt_años}
    label: str = "closer"              # etiqueta de capacidad (ground truth del cierre)
    fallback_label: str = "assigned_to"


@dataclass(frozen=True)
class EvalSplit:
    """Protocolo de evaluación del recomendador.

    strategy documenta el split ACTUAL. El aleatorio por desarrollador es una
    cota optimista; la Fase 5 lo reemplaza por 'temporal' (train = cerradas antes
    de t, test = después) y añade líneas base (frecuencia, léxica) e intervalos.
    """
    min_closed: int = 5                # desarrolladores con >= 5 cierres
    test_frac: float = 0.2
    seed: int = SEED
    strategy: str = "random_by_developer"   # -> "temporal" en Fase 5
    ks: tuple[int, ...] = (1, 5, 10)


@dataclass(frozen=True)
class Config:
    seed: int = SEED
    paths: Paths = field(default_factory=Paths)
    embedding: Embedding = field(default_factory=Embedding)
    clustering: Clustering = field(default_factory=Clustering)
    neighbors: Neighbors = field(default_factory=Neighbors)
    local_layout: LocalLayout = field(default_factory=LocalLayout)
    global_map: GlobalMap = field(default_factory=GlobalMap)
    recommender: Recommender = field(default_factory=Recommender)
    eval_split: EvalSplit = field(default_factory=EvalSplit)


CONFIG = Config()


def _serialize(o):
    if isinstance(o, dict):
        return {k: _serialize(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_serialize(x) for x in o]
    if isinstance(o, Path):
        return str(o)
    return o


def as_dict() -> dict:
    """Config serializable (Path -> str) para JSON."""
    return _serialize(asdict(CONFIG))
