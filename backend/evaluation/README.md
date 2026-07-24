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

## Fase 5 — recomendador con split temporal (hecho)

`recommender_eval.py` evalúa el recomendador **real** (`s_d` con vecinos RRF
recomputados solo con el pasado + decaimiento) bajo un **split temporal
leak-free**, con ablations, líneas base e IC bootstrap + Wilcoxon.

```bash
cd backend && uv run python -m evaluation.recommender_eval
# -> evaluation/results/recommender.json + tabla e IC en stdout
```

Resultado (corte 2023-06-29; pool 2836, test 768, 34 candidatos, coverage 0.91):

| Método | MRR | IC95% | top-1 | top-5 | top-10 |
|---|---|---|---|---|---|
| **s_d completo** | **0.496** | [0.468, 0.524] | 35.7% | 67.6% | 78.1% |
| s_d sin BM25 (solo coseno) | 0.482 | [0.454, 0.509] | 35.4% | 64.3% | 76.0% |
| s_d sin decaimiento | 0.487 | [0.458, 0.515] | 35.5% | 63.8% | 75.9% |
| solo BM25 | 0.485 | [0.457, 0.515] | 35.2% | 65.2% | 75.3% |
| proxy-centroide (artículo previo) | 0.334 | [0.310, 0.357] | 16.4% | 54.8% | 70.3% |
| frecuencia de cierres | 0.420 | [0.390, 0.451] | 32.6% | 55.3% | 71.7% |
| azar | 0.103 | [0.093, 0.115] | 2.1% | 13.5% | 26.3% |

Hallazgos: (1) el `s_d` real **supera significativamente** (Wilcoxon p<0.05) al
proxy-centroide que reportaba el artículo, a la frecuencia y al azar; (2) BM25 y
el decaimiento **aportan** de forma significativa (ablations); (3) la frecuencia
de cierres es una línea base **fuerte** (top-1 32.6%), muy por encima del azar
(2.1%), lo que confirma que comparar solo contra el azar era engañoso.

Tests: `uv run python -m evaluation.tests.test_recommender` (invariante temporal
sin leakage + s_d > baselines).

## Fase 6 — validez de constructo de la etiqueta `closer` (hecho)

`label_validation.py` reúne evidencia para pesar las dos lecturas de la etiqueta
(competencia técnica vs. autoridad administrativa de cierre).

```bash
cd backend && uv run python -m evaluation.label_validation
# -> evaluation/results/label_validation.json
```

| Señal | Valor | Lee hacia |
|---|---|---|
| Concentración de cierres | Gini 0.876; top-1 (pshipton) 35.5%; top-5 59% | **autoridad** |
| Rol del cerrador | 46% MEMBER, 50% CONTRIBUTOR, 4% NONE | mixto |
| Cierres silenciosos (no comentó su issue) | 23.5% | mayoría **competencia**, cola administrativa |
| Cerrador ≠ asignatario | 77.5% (de esos, 48% el cerrador es MEMBER) | mixto |
| Cierres ligados a commit | 2.2% | señal escasa |
| Sin cerrador (MNAR) | 1681; 1640 **siguen abiertas** | missingness no aleatoria |
| Near-dup que cruza el corte temporal | 1 issue; 0 con mismo cerrador | **sin fuga** por duplicados |

Lectura: la evidencia es **mixta**. Los cierres están muy concentrados en pocos
mantenedores (autoridad), pero la mayoría de los cerradores participan
técnicamente en su issue (76.5% comentó) y la mitad son CONTRIBUTORs
(competencia). La etiqueta es un proxy **defendible pero ruidoso** de
competencia, no una medida pura, lo que respalda el párrafo de "dos lecturas" de
la Discusión. Además, el near-dup temporal despreciable confirma que los números
de la Fase 5 no vienen de duplicados. El ~30% sin cerrador son issues aún
abiertas (survivorship), a reconocer como limitación.

Tests: `uv run python -m evaluation.tests.test_label_validation`.

## Fase 7 — agrupamiento y layout (hecho)

`clustering_eval.py` corrige P8 (métrica ajustada por azar + sensibilidad a K) y
P6 (coherencia del layout con métrica independiente del árbol).

```bash
cd backend && uv run python -m evaluation.clustering_eval
```

**Calidad del agrupamiento (K=60 de producción, vs `component`, n=3862):**

| Métrica | Valor | Nota |
|---|---|---|
| Silhouette euclídeo (crudo) | 0.008 | reproduce el 0.0087 del paper |
| Silhouette coseno (normalizado) | 0.010 | métrica adecuada para SBERT; sigue ≈0 |
| NMI | 0.213 | no ajustada por azar |
| ARI | 0.028 | ajustada; cercana a cero |
| **AMI** | **0.184** | **ajustada por azar; asociación real y modesta** |

La AMI (0.184) queda cerca de la NMI (0.213): la NMI **no estaba muy inflada**, y
la asociación con `component` es real pero modesta. Los silhouettes ≈0 con ambas
métricas confirman que la baja cohesión **no es un artefacto** de usar euclídea.

**Sensibilidad a K** (spherical k-means, silhouette coseno / AMI): paisaje plano,
`K∈{20..120}` con silhouette entre −0.001 y 0.021 y AMI entre 0.14 y 0.19.
Ningún K logra silhouette fuerte; **K=60 es una elección defendible**, no óptima
en un sentido fuerte.

**Coherencia del layout (métrica independiente del árbol):** preservación de las
vecindades del embedding (coseno 384-d) en el 2D, intra-cluster (k=10):

| Layout | kNN-preservation |
|---|---|
| Local cofenético | **0.364** |
| UMAP global | 0.316 |

El layout local preserva mejor las vecindades semánticas dentro del cluster que
UMAP, pero **modestamente** (0.36 vs 0.32), no "20×". Esto reemplaza la
comparación circular anterior con una medida imparcial.

Tests: `uv run python -m evaluation.tests.test_clustering`.

## Estado

Bloque 2 (implementación) completo: Fases 4-7. Los números reales se vuelcan al
artículo en el **Cierre** (abstract, tablas eval-cluster/eval-recom, discusión).
