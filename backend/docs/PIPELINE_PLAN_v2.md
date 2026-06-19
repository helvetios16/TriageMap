# Plan de rediseño del pipeline — BugsRepo / RepoTale v2

> **Objetivo de negocio:** agrupar bugs por tema para **conocer las capacidades de los
> desarrolladores** y recomendar a quién asignar un bug nuevo. El clustering de bugs es el
> *medio*; el *fin* es el **perfil de capacidad por usuario**.
>
> **Estado:** plan aprobado, sin implementar. GPU disponible: **RTX 5060 8 GB**.
> Dataset: **196 633 bugs** (Mozilla Bugzilla), DB precomputada `backend/db/bugsrepo.db`.

---

## 0. Principios de diseño (decisiones ya tomadas)

1. **No se clusteriza sobre el 2D.** UMAP/t-SNE 2D distorsionan distancias y densidades: son
   para *ver*, no para *medir*. El clustering se hace en el espacio denso (~30–100 dims); el 2D
   es solo para la visualización.
2. **Texto-solo para clusterizar; estructurado como eje del perfil de usuario** (fusión tardía,
   ver §6). No se mete `Component`/`Severity` en la distancia del clustering.
3. **Capacidad = bugs RESUELTOS**, no creados. `creator` dice "de qué se queja"; quien cierra /
   `assigned_to` dice "qué sabe arreglar".
4. **Reproducible**: `random_state=42` en todo; pipeline idempotente; artefactos versionados.
5. **Benchmark antes de comprometer cómputo**: elegir embedding por métricas sobre una **muestra**,
   no a ojo, y recién entonces correr el ganador sobre los 196 k.

---

## 1. Arquitectura general (etapas)

```
[0] Limpieza de texto  ──►  [1] Ensamblado de entrada (Summary + 1er comentario, ponderado)
        │
        ▼
[2] Embedding (benchmark: TF-IDF/SVD · SBERT · LLM)  ──►  [3] Reducción a ~50d (denoise + velocidad)
        │
        ▼
[4] Clustering en espacio denso (KMeans / HDBSCAN)
        │
        ├──►  [5] Proyección UMAP 2D  (solo visualización)
        ├──►  [6] Árbol global de tópicos (Ward sobre centroides)
        └──►  [7] Perfiles de capacidad de usuario (canal tema + canal componente)
```

Etapas 5/6/7 consumen el **mismo** resultado de clustering (4). El 2D nunca alimenta al clustering.

---

## 2. Etapa 0 — Limpieza buena (cimiento de todo)

El texto de Bugzilla (sobre todo los comentarios) trae URLs, **stack traces, logs de CI, código y
hashes**. La limpieza actual (`clean_summary`: minúsculas + quitar no-alfabético + `len>=3` + ~90
stopwords a mano) es insuficiente. Nueva función `clean_text(text, *, aggressive=False)`:

### 2.1 Limpieza a nivel de línea (antes de tokenizar)
Descartar líneas que sean ruido estructural (los comentarios vienen multi-línea):
- **Citas de respuesta**: líneas que empiezan con `>`.
- **Bloques de código**: contenido entre <code>```</code> ... <code>```</code> y código inline.
- **Stack traces / frames**: `^\s*at\s`, `#\d+\s`, `\w+\.\w+:\d+` (archivo:línea),
  `0x[0-9a-fA-F]+` (direcciones), `::` con paréntesis.
- **Logs**: niveles `DEBUG|INFO|WARN|ERROR|TRACE`, timestamps `\d{2}:\d{2}:\d{2}`.
- **Líneas "no-prosa"**: > 40 % de caracteres no alfabéticos → probablemente log/código.

### 2.2 Limpieza a nivel de token
- **URLs / emails / rutas** se eliminan ANTES de quitar puntuación
  (`https?://\S+`, `www\.\S+`, `\S+@\S+`, rutas `\S+/\S+`, `\S+\.(cpp|h|js|py|html|xml|json|log)\b`).
  Si no, una URL se hace añicos en `http org www com html`.
- Minúsculas → quitar no `[a-z\s]` → tokens con `len >= 4` (subir de 3; comentarios son más ruidosos).
- Quitar tokens **sin vocales** o **hex/gibberish** (`[a-f0-9]{6,}`, changeset ids, hashes).

### 2.3 Stopwords (dos capas)
1. **Inglés real**: `sklearn ENGLISH_STOP_WORDS` (~318) en lugar de la lista a mano
   (elimina `is/are/the/...` de forma robusta).
2. **Dominio + data-driven** (lo más efectivo):
   - Curada: `http https www com org net url mozilla gecko firefox bugzilla treeherder
     taskcluster hg mozreview reviewboard wpt try patch attachment comment reply wrote`.
   - **Auto-stopwords del corpus**: calcular *document frequency* global y descartar términos que
     aparecen en > 40 % de los bugs. Caza el ruido ubicuo (`org/http/gecko`) **sin** mantener una
     lista perfecta y se adapta al dataset.
   - ⚠️ Ojo: términos como `html`/`firefox` pueden ser **señal de tópico**; por eso la vía
     data-driven (df) es más segura que hardcodear: deja pasar lo que NO es ubicuo.

### 2.4 Doble salida: vector vs nube
- **Para el vector** (clustering): texto agresivamente limpio + opcional **stemming Snowball**
  (`fail/failed/failing → fail`).
- **Para mostrar** (nube de palabras, inspector): se conserva legible. La nube debe usar
  **c-TF-IDF** (términos *distintivos* por bug/cluster/autor), no frecuencia cruda → esto, por sí
  solo, arregla el problema original de `http/test/fail` dominando la nube.

---

## 3. Etapa 1 — Entrada: `Summary` + primer comentario

- **Hoy**: solo el `Summary` entra al vector; el primer comentario se guarda como `description`
  (recortado a 2000 chars) pero **NO se vectoriza**. → Se incorpora.
- **Ponderación de campos (crítico)**: `Summary` ≈ 60 chars curados de alta señal; el comentario
  ≈ 2000 chars ruidosos. Concatenar a lo bruto hace que el comentario **ahogue** al título.
  Opciones: (a) repetir/duplicar el peso del `Summary`; (b) campos separados con embeddings
  promediados con peso (p. ej. `0.6·emb(summary) + 0.4·emb(comment_limpio)`).
- El comentario pasa por la limpieza **agresiva** (§2.1) porque es donde viven los stack traces.

---

## 4. Etapa 2 — Benchmark de embeddings (en GPU RTX 5060 8 GB)

Objetivo: elegir la representación que dé **mejores características con eficiencia**. Se evalúa
sobre una **muestra (~20 k bugs)** para iterar rápido; el ganador se corre sobre los 196 k.

### 4.1 Candidatos (barato → rico) y encaje en 8 GB VRAM
| Modelo | Tipo | Dim | Notas en RTX 5060 8 GB |
|---|---|---|---|
| BoW (counts) | léxico, disperso | 15k | baseline CPU |
| **TF-IDF + SVD** (actual) | léxico denso | 100 | baratísimo, CPU |
| **SBERT all-MiniLM-L6-v2** | semántico | 384 | trivial, batch 256+, minutos para 196 k |
| **SBERT all-mpnet-base-v2** | semántico | 768 | holgado, batch 64–128 |
| **bge-base-en / e5-base** | semántico (SOTA pequeño) | 768 | holgado, batch 64 |
| **bge-large-en / e5-large** | semántico (SOTA) | 1024 | cabe (~1.3 GB), batch 32, fp16 |
| LLM local (gte-Qwen2-1.5B, nomic-embed) | semántico+ | 768–1536 | tight; fp16 + batch chico |

> Recomendación de barrido: **MiniLM (rápido) → mpnet/bge-base (sweet spot) → bge-large
> (techo de calidad)**. Usar `sentence-transformers` con CUDA + **fp16** + encoding por lotes.
> Prefijos `e5`/`bge` requieren `"query:"`/`"passage:"` — respetarlos.

### 4.2 Ejes de evaluación
**Eficiencia:** tiempo de embedding, dim, memoria, tiempo de clustering.

**Calidad (sin etiquetas):**
- *Silhouette* / Davies-Bouldin / Calinski-Harabasz sobre el embedding.
- Sanity de vecindarios: para una muestra de bugs, ¿sus k-NN son del mismo tema? (cualitativo).
- Dispersión / dimensión intrínseca: curva de varianza explicada (¿cuántas dims para X %?).

**Calidad (con etiquetas conocidas, como *sanity*, no ground truth):**
- Alineación con `Component`/`Type`: NMI / ARI / pureza.

**Métrica alineada al objetivo (la que decide):**
- **Recomendación de desarrollador**: *hold-out* de bugs resueltos → predecir el resolutor desde
  el perfil de tópicos → **top-k accuracy / MRR**. El embedding que mejor recomienda gana, no el
  que mejor silhouette tenga en abstracto.

### 4.3 Entregable de la etapa
Tabla comparativa (eficiencia × calidad × top-k) → **se elige un embedding**.

---

## 5. Etapa 3 — Reducción para clustering (NO 2D)

- Reducir el embedding a **~30–100 dims** antes de clusterizar (denoise + velocidad).
  - TF-IDF → TruncatedSVD (LSA). Densos (SBERT) → PCA o UMAP a ~50 dims (`n_components=50`).
- **Esto NO es la proyección de visualización.** El 2D (UMAP `n_components=2`) se calcula aparte
  en la etapa 5 y solo para pintar.

---

## 6. Etapa 4 — Clustering (espacio denso)

Comparar dos enfoques:
- **MiniBatchKMeans (actual)**: rápido, escala, exige fijar `k=100`. Elegir `k` con silhouette /
  elbow / gap statistic.
- **HDBSCAN**: densidad variable, **no exige `k`**, marca ruido como ruido (adiós a "intrusos"
  forzados como los 144 defects del Cluster #1). Empareja natural con UMAP/embeddings.

Para etiquetar tópicos: **c-TF-IDF** por cluster (también resuelve la nube). El conjunto
*embed → reduce → HDBSCAN → c-TF-IDF* es esencialmente **BERTopic**: vale usarlo como marco de
referencia o como implementación directa.

---

## 7. Estructurado y perfil de usuario (fusión tardía)

**Decisión:** lo estructurado NO entra en la distancia del clustering; es un **segundo canal del
perfil de usuario**.

Para cada desarrollador, perfil multi-vista construido sobre sus **bugs resueltos**:
- **Canal tema**: distribución sobre los clusters de texto → "qué tipo de problema sabe resolver".
- **Canal subsistema**: distribución sobre `Component`/`Product` → "en qué parte del código".
- (Opcional) señales de actividad: volumen, recencia (decaimiento temporal), severidad media.

Esto da el recomendador explicable: bug nuevo → su tópico → devs fuertes en ese tópico, con
evidencia (bugs resueltos similares). Componente y tema se complementan (uno = "qué problema",
otro = "qué subsistema").

---

## 8. Etapa 5/6 — Visualización y árbol de tópicos

- **Etapa 5 — Mapa 2D**: UMAP `n_components=2` (`n_neighbors=15`, `min_dist=0.05`, `cosine`,
  `random_state=42`) solo para el scatterplot, coloreado por el cluster ya calculado en (4).
- **Etapa 6 — Árbol global de tópicos** (lo que pediste): **Ward sobre los centroides** de los
  clusters → meta-árbol donde cada nodo agrupa clusters afines por tema. Barato (≈100 centroides).
  Interacción: click en un nodo → expande los clusters de esa rama → agrega sus bugs → **lista de
  usuarios que los resolvieron**, rankeada (nº de bugs cerrados / recencia). Navegación de lo
  general (rama temática) a lo particular (cluster → sus usuarios).
  - Complementa el árbol *por cluster* (Ward intra-cluster, hojas=bugs) que ya existe en
    `enrich_hierarchy.py`: ese es el zoom DENTRO de un tema; el de centroides es el mapa ENTRE temas.

---

## 9. Cambios de datos / esquema (orientativo)

- `bugs`: añadir/migrar `x,y` (nuevo UMAP), `cluster_id` (nuevo clustering), opcional
  `description_clean`.
- Nueva tabla `topic_tree` (árbol de centroides: `id, parent, height, cluster_id?, label`).
- Nueva tabla `user_profiles` (`user, topic_dist, component_dist, n_resolved, last_active`).
- `wordcounts` → recomputar con **c-TF-IDF** (o tabla nueva `cluster_terms` / `bug_terms`).
- Reusar `dendrograms` (árbol intra-cluster) ya existente.

---

## 10. Métricas de validación (resumen)

| Etapa | Métricas |
|---|---|
| Embedding | varianza explicada, dim intrínseca, sparsity, tiempo |
| Proyección 2D | trustworthiness, continuity, diagrama de Shepard |
| Clustering | silhouette, Davies-Bouldin, Calinski-Harabasz; NMI/ARI/pureza vs `Component` |
| Objetivo (usuarios) | **top-k accuracy / MRR** del recomendador en hold-out de resueltos |

---

## 11. Orden de ejecución (milestones)

1. ~~**M0 — Limpieza buena**~~ ✅ (§2): implementada en `scripts/bench_embeddings.py` (`clean_new`:
   URLs/stack-traces/líneas-ruido + stopwords inglés+dominio + auto-df `max_df`).
2. ~~**M1 — Ensamblado de entrada**~~ ✅ (§3): `Summary` + 1er comentario, validado.
3. ~~**M2 — Benchmark de embeddings en muestra (20 k)**~~ ✅ (§4): **GANADOR fijado = SBERT
   `all-MiniLM-L6-v2` (384-d)** por calidad/coste. Resultados (muestra 20 k, recomendador):
   top-1 0.373 · top-5 0.570 · MRR 0.470 (≈2× el mejor léxico; vs azar 0.003). MiniLM ≈ mpnet ≈
   bge-base en calidad, pero **384-d y ~5× más rápido** (encode 20 k: MiniLM 21 s vs bge 1506 s;
   extrapolado a 196 k: ~3.5 min vs ~4 h).
4. **M3 — Re-run completo** → `scripts/precompute_v2.py` (LISTO; smoke-test OK). Comando:
   `uv run --with sentence-transformers --with torch python scripts/precompute_v2.py`
   (escribe la DB de producción; UMAP 10–30 min). Smoke: añadir `--limit 3000 --no-umap --out db/_smoke.db`.
5. **M4 — Árbol de centroides + perfiles de usuario** (§7–8) y recomendador.
6. **M5 — Evaluación** (§10) y actualizar la Evidencia 3 (LaTeX) — *resultados de muestra ya
   volcados; faltan los del full-run tras M3.*

> El cómputo caro está en M3 (embedding 196 k ~3.5 min en GPU + UMAP 10–30 min). M0–M2 ya están
> hechos y derisk-earon la decisión.
>
> **Hallazgo de M2 que ajusta el diseño:** la limpieza agresiva de *stopwords* de dominio **mejora
> el cluster (silhouette) pero perjudica el recomendador** (borra términos de área tipo
> `gecko`/`wpt`). Por eso `precompute_v2.py` pasa al encoder el texto **crudo** (`Summary`+desc.),
> y la limpieza robusta se reserva para la nube (c-TF-IDF) y las vistas de cluster.

---

## 11b. Integración en la UI (v2 enchufado al frontend)

Hecho sobre la **DB de muestra** (`db/bugsrepo_sample.db`):
- **Backend**: `app/database.py` lee `BUGSREPO_DB` (env) para servir cualquier dataset; nuevo router
  `app/routers/topics.py` → `/api/topics/tree`, `/api/topics/cluster/{id}/terms` (c-TF-IDF),
  `/api/topics/cluster/{id}/developers`, `/api/topics/developers` (perfiles). Guardan 503 si faltan
  tablas v2. La sample DB se completó con `comments`/`tfidf_terms`/`dendrograms` (enrich_db +
  enrich_hierarchy monkeypatch DB_PATH) para que el inspector existente no se rompa.
- **Frontend**: nueva vista `/topics` (`TopicsView.vue`) — árbol de tópicos colapsable → click en
  cluster → términos c-TF-IDF + desarrolladores que lo resolvieron → «Abrir cluster». Enlace desde
  el mapa. `vue-tsc` + build limpios.

**Cómo verlo** (dos terminales):
```
# 1) Backend sobre la DB de muestra v2 (puerto 8000 = el del proxy de Vite)
cd backend && BUGSREPO_DB=db/bugsrepo_sample.db uv run uvicorn app.main:app --port 8000
# 2) Frontend
cd frontend && npm run dev    # http://localhost:5173  → botón «Árbol de tópicos →»
```
Para el full-dataset: tras M3 en la RTX (sobrescribe `db/bugsrepo.db`) + `build_topics_users.py
--db db/bugsrepo.db`, la UI v2 funciona sin `BUGSREPO_DB` (usa la DB por defecto).

## 12. Decisiones

- ✅ **Embedding final: `all-MiniLM-L6-v2` (384-d)** — fijado por el benchmark M2.
- ✅ **Texto al encoder: crudo** `Summary`+descripción (`"summary. desc"[:1000]`); sin limpieza
  agresiva de dominio (perjudicaba el recomendador).
- Clustering: `precompute_v2.py` usa `k=100` (KMeans), igual que el base. Pendiente: evaluar HDBSCAN.
- Pendiente (M4/M5): reducir el embedding a ~50-d antes de clusterizar (subiría el silhouette);
  árbol de centroides; perfiles de usuario; validar con varios *splits* (ahora M2 es 1 split).
