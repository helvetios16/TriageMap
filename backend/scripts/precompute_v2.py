"""
Pre-cómputo v2 (M3) — representación SEMÁNTICA con SBERT MiniLM.

Decisión fijada por el benchmark (scripts/bench_embeddings.py, muestra 20k):
  * Embedding GANADOR por calidad/coste = all-MiniLM-L6-v2 (384-d).
    - top-1 del recomendador 0.373 (≈2× el mejor léxico), MRR 0.470.
    - 384-d (mitad que mpnet/bge) y ~5× más rápido: ~3.5 min para 196k vs ~4 h de bge.
  * Entrada = Summary + primer comentario (descripción), texto crudo "summary. desc"[:1000]
    (misma construcción con la que se midió 0.373; el encoder tolera el texto natural,
    y NO se aplica la limpieza agresiva de stopwords de dominio, que hundía el recomendador).
  * Clustering KMeans (k=100) sobre el espacio denso de 384-d (no sobre el 2D).
  * UMAP 2D solo para visualización.

Reusa load_bugs / cluster / compute_edges / compute_layout / compute_wordcounts / write_db
de precompute.py, de modo que el ESQUEMA de la DB de salida es idéntico (la interfaz no cambia).

Uso:
  # smoke test rápido (no toca la DB de producción, sin UMAP):
  uv run --with sentence-transformers --with torch \
      python scripts/precompute_v2.py --limit 3000 --no-umap --out db/_smoke.db

  # M3 completo (196k, escribe la DB de producción; UMAP tarda 10-30 min):
  uv run --with sentence-transformers --with torch python scripts/precompute_v2.py
"""
import argparse
import time
from pathlib import Path

import numpy as np

import precompute as pc  # reusa helpers y constantes (DATA_DIR, DB_PATH, etc.)

MODEL_NAME = "all-MiniLM-L6-v2"
MAX_TEXT_LEN = 1000  # chars de "summary. descripción" que se pasan al encoder


def _tag(model_name: str) -> str:
    """Etiqueta corta del modelo para nombrar los .npy (p.ej. all-mpnet-base-v2 -> mpnet)."""
    base = model_name.split("/")[-1].lower()
    if "minilm" in base:
        return "minilm"
    if "mpnet" in base:
        return "mpnet"
    if "bge" in base:
        return "bge"
    return base


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def build_texts(bugs, desc_map: dict) -> list[str]:
    """Summary + primer comentario (descripción), crudo y truncado — como en el benchmark."""
    out = []
    for bid, summary in zip(bugs["bug_id"].to_numpy(), bugs["summary"].to_numpy()):
        s = summary if isinstance(summary, str) else ""
        d = desc_map.get(int(bid), "")
        out.append(f"{s}. {d}"[:MAX_TEXT_LEN])
    return out


def embed_sbert(texts: list[str], batch_size: int, model_name: str) -> np.ndarray:
    from sentence_transformers import SentenceTransformer
    import torch

    dev = "cuda" if torch.cuda.is_available() else (
        "mps" if torch.backends.mps.is_available() else "cpu")
    log(f"Embedding con {model_name} en device={dev} (batch={batch_size})...")
    model = SentenceTransformer(model_name, device=dev)  # pesos congelados (solo inferencia)
    emb = model.encode(texts, batch_size=batch_size, normalize_embeddings=True,
                       show_progress_bar=True)
    return np.ascontiguousarray(emb, dtype=np.float32)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="0 = todos; >0 = muestra para smoke test")
    ap.add_argument("--batch", type=int, default=128)
    ap.add_argument("--no-umap", action="store_true", help="salta UMAP (x=y=0) para pruebas rápidas")
    ap.add_argument("--out", default=None, help="ruta de la DB de salida (def: la de producción)")
    ap.add_argument("--model", default=MODEL_NAME,
                    help=f"checkpoint SBERT (def: {MODEL_NAME}; prueba: all-mpnet-base-v2)")
    a = ap.parse_args()
    t0 = time.time()

    tag = _tag(a.model)
    vectors_path = pc.DATA_DIR / f"{tag}_vectors.npy"
    vector_ids_path = pc.DATA_DIR / f"{tag}_vectors_bug_ids.npy"

    if a.out:
        pc.DB_PATH = Path(a.out)  # redirige write_db sin tocar la DB de producción
    log(f"Salida DB: {pc.DB_PATH}")

    # 1) Bugs (reusa la carga/limpieza de metadata del pipeline base)
    bugs = pc.load_bugs()
    if a.limit and a.limit < len(bugs):
        bugs = bugs.sample(n=a.limit, random_state=42).reset_index(drop=True)
        log(f"Muestra: {len(bugs):,} bugs")
    valid_ids = set(bugs["bug_id"])

    # 2) Word counts + descripción (primer comentario) — una sola carga de comentarios
    wc_rows, desc_rows = pc.compute_wordcounts(valid_ids)
    desc_map = {int(bid): text for (text, bid) in desc_rows}

    # 3) Embedding semántico Summary + descripción
    texts = build_texts(bugs, desc_map)
    t_emb = time.time()
    vectors = embed_sbert(texts, a.batch, a.model)
    log(f"  Embeddings {vectors.shape} en {time.time() - t_emb:.1f}s")
    np.save(vectors_path, vectors)
    np.save(vector_ids_path, bugs["bug_id"].to_numpy())
    log(f"  Guardado {vectors_path.name}")

    # 4) Clustering en el espacio denso de 384-d (NO en 2D)
    labels = pc.cluster(vectors)

    # 5) Layout UMAP 2D (solo visualización)
    coords = np.zeros((len(vectors), 2)) if a.no_umap else pc.compute_layout(vectors)

    # 6) Aristas de similitud intra-cluster
    edges = pc.compute_edges(vectors, labels, bugs)

    # 7) Escribir DB (mismo esquema que precompute.py)
    pc.write_db(bugs, labels, coords, edges, wc_rows, desc_rows)
    log(f"=== precompute_v2 listo en {(time.time() - t0) / 60:.1f} min ===")


if __name__ == "__main__":
    main()
