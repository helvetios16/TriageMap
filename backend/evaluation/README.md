# Harness de evaluación reproducible (ventana OpenJ9)

Infraestructura para que la evaluación del artículo sea reproducible y mida el
sistema **en producción**: las mismas 60 asignaciones de cluster y los mismos
vectores MiniLM que sirve la interfaz, no un experimento aparte.

## Componentes

| Módulo | Rol |
|---|---|
| `config.py` | Fuente única de verdad de todos los parámetros (λ, K, semillas, split, modelo, RRF/BM25, layout). Replica la tabla de parámetros del artículo y el servicio. |
| `environment.py` | Captura Python, versiones de librerías, plataforma/hardware y SHA de git → `env-lock.json`. |
| `dataset.py` | Carga determinista de la ventana: alinea los `.npy` con la DB por `bug_id` y expone cluster, component, closer, assignee y fechas. |
| `freeze.py` | CLI que congela el entorno e imprime config + resumen de datos + *checks*. |

## Cómo congelar / verificar

```bash
cd backend
uv run python -m evaluation.freeze
```

Escribe `evaluation/env-lock.json` e imprime un JSON con `config`, `data`,
`checks` y `environment`. Los `checks` deben salir todos en `true`:

- `vectors_aligned_with_db` — cada vector `.npy` tiene su fila en la DB.
- `n_bugs_is_5518`, `k_clusters_is_60` — la ventana esperada.
- `lambda_matches_service` — `config.recommender.decay_lambda` == `app.routers.bugs.DECAY_LAMBDA`.

## Parámetros congelados (resumen)

- **Semilla global:** 42 (numpy, KMeans, UMAP, spring_layout, splits).
- **Embedding:** `all-MiniLM-L6-v2`, 384-d, texto `"título. cuerpo"` truncado a 1000 chars, normalizado.
- **Agrupamiento:** MiniBatchKMeans, K=60, `random_state=42`, `batch_size=10000`, `n_init=5`, `max_iter=300`.
- **Vecinos:** RRF (coseno MiniLM + BM25 Okapi), `rrf_k=60`, top-5.
- **Layout local:** kNN sobre distancia cofenética (Ward, k=8) + `spring_layout` (`seed=42`, `iterations=200`).
- **Mapa global:** UMAP `n_neighbors=15`, `min_dist=0.05`, `random_state=42` (solo visualización).
- **Recomendador:** `s_d = Σ_j sim(b,j)·e^{-λ·Δt_j}`, **λ = 0.5 por año**; etiqueta = `closer` (fallback `assigned_to`).
- **Split de evaluación (actual):** por desarrollador, aleatorio, `min_closed=5`, `test_frac=0.2`, `seed=42`.

## Reproducibilidad de los embeddings

Los vectores viven congelados en `data/openj9_minilm_vectors.npy` (alineados con
`..._bug_ids.npy`). Por eso el harness **no** requiere `sentence-transformers`
ni `torch` en runtime (aparecen como `null` en `env-lock.json`). Re-encodearlos
desde cero requiere esas librerías (dependencias opcionales del proyecto) y el
pipeline `scripts/precompute_openj9.py`.

## Estado y siguientes fases

Esta es la **Fase 4** (reproducibilidad). Las evaluaciones concretas se apoyan
en `config` + `dataset`:

- **Fase 5** — recomendador real (`s_d` con RRF+decaimiento), **split temporal**,
  líneas base (frecuencia, léxica), *ablations* e intervalos de confianza. El
  split actual (`strategy="random_by_developer"`) es una **cota optimista** a
  reemplazar por `"temporal"`.
- **Fase 6** — validación de la etiqueta `closer` vs. una señal independiente de
  resolución.
- **Fase 7** — agrupamiento (AMI además de NMI/ARI, spherical k-means) y
  coherencia local con métrica independiente del árbol.
