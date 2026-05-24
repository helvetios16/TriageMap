# BugsRepo — Guía de contexto para Claude

Herramienta de exploración visual de reportes de bugs de Mozilla Firefox (Bugzilla).
Permite navegar ~200K bugs agrupados por similitud semántica, ver detalles del reporte,
comentarios, y la nube de palabras extraída de los comentarios.

---

## Estructura del repositorio

```
BugsRepo/
├── backend/          # API FastAPI + SQLite
├── frontend/         # App Vue 3 + Sigma.js
└── CLAUDE.md         # Este archivo
```

---

## Backend

**Package manager:** `uv`
**Entrypoint:** `backend/main.py` → monta `app/main.py`
**Framework:** FastAPI · DB: SQLite (`db/bugsrepo.db`, 445 MB)

### Cómo correr

```bash
cd backend
uv run uvicorn main:app --reload
# → http://localhost:8000
```

### Estructura

```
backend/
├── app/
│   ├── main.py            # FastAPI app + CORS
│   ├── database.py        # get_db() dependency (sqlite3)
│   └── routers/
│       ├── graph.py       # /api/graph/*
│       ├── bugs.py        # /api/report/*
│       └── wordcloud.py   # /api/wordcloud/*
├── scripts/
│   ├── precompute.py      # Genera bugsrepo.db desde cero (tarda 30+ min por UMAP)
│   └── enrich_db.py       # Migración incremental — añade columnas/tablas sin rehacer UMAP
├── data/                  # Parquet de origen (ver sección Datasets)
└── db/
    └── bugsrepo.db        # SQLite generado — NO editar a mano
```

### API endpoints

| Método | Ruta | Descripción |
|--------|------|-------------|
| GET | `/api/graph/clusters` | Lista los 100 clusters con posición y tamaño |
| GET | `/api/graph/cluster/{id}` | Nodos (bugs) y aristas de un cluster |
| GET | `/api/report/{id}` | Detalle completo de un bug |
| GET | `/api/report/{id}/comments` | Comentarios del bug (≤50, orden cronológico) |
| GET | `/api/report/{id}/neighbors` | Bugs similares (por coseno en el mismo cluster) |
| GET | `/api/wordcloud/{id}` | Top-30 palabras de los comentarios del bug |

---

## Frontend

**Package manager:** `bun` (fallback: pnpm — nunca npm)
**Framework:** Vue 3 + TypeScript + Vite
**Estado global:** Pinia (`stores/graph.ts`)
**Grafo:** Sigma.js + Graphology
**Estilos:** CSS scoped por componente, tema dark estilo GitHub

### Cómo correr

```bash
cd frontend
bun install
bun run dev
# → http://localhost:5173 (proxy /api → localhost:8000)
```

### Estructura de componentes

```
frontend/src/
├── api/
│   └── index.ts           # Interfaces TS + fetch helpers
├── stores/
│   └── graph.ts           # Pinia store principal
├── views/
│   └── ExplorerView.vue   # Vista única (router → /)
└── components/
    ├── GraphCanvas.vue    # Wrapper Sigma.js — emite clickNode / clickStage
    ├── BugInfoPanel.vue   # Tarjeta flotante top-right: reporte + metadata
    ├── WordCloudPanel.vue # Tarjeta flotante bottom-right: nube de palabras
    ├── CommentsPanel.vue  # Tarjeta flotante (izquierda): lista de comentarios
    └── WordCloud.vue      # Componente visual de la nube (reutilizable)
```

### Flujo de navegación

```
Carga → GET /api/graph/clusters
         ↓ click cluster
        GET /api/graph/cluster/{id}   → grafo de bugs
         ↓ click nodo bug
        GET /api/report/{id}          → BugInfoPanel + ...
        GET /api/wordcloud/{id}       → WordCloudPanel
         ↓ click botón "💬 N"
        GET /api/report/{id}/comments → CommentsPanel
```

### Interfaces TypeScript principales (`api/index.ts`)

```ts
BugNode          // Nodo del grafo o resultado de /report/{id}
ClusterSummary   // Resumen de cluster (id, size, x, y)
ClusterGraph     // { nodes: BugNode[], edges: BugEdge[] }
BugComment       // { id, creator, time, text }
WordCount        // { word, count }
```

Los campos extendidos de `BugNode` (`description`, `creator`, `keywords`, etc.)
son opcionales (`?`) porque el endpoint `/api/graph/cluster/{id}` no los devuelve,
solo `/api/report/{id}`.

### Layout de paneles flotantes

```
┌─ topbar (48px) ────────────────────────────────────────────────┐
│                                                                 │
│   GRAFO (Sigma.js)              ┌─ BugInfoPanel (top-right) ─┐ │
│                                 │  Bug #ID  [defect]    [💬N] │ │
│   [nodos de bugs coloreados     │  Summary del bug            │ │
│    por prioridad P1–P5]         │  Descripción (scrollable)   │ │
│                                 │  Keywords pills             │ │
│  ┌─ CommentsPanel ──────────┐   │  Metadata grid              │ │
│  │ Comentarios  [N]    [✕]  │   └─────────────────────────── ┘ │
│  │ ─────────────────────── │                                   │
│  │ author · fecha          │   ┌─ WordCloudPanel (bot-right) ┐ │
│  │ texto del comentario    │   │  Nube de palabras  · #ID    │ │
│  │ ...                     │   │  bug fix test error...      │ │
│  └─────────────────────────┘   └─────────────────────────── ┘ │
│                                                                 │
└─ legend (36px) ────────────────────────────────────────────────┘
```

---

## Base de datos SQLite (`db/bugsrepo.db`)

### Tabla `bugs` — 196,633 filas

| Columna | Tipo | Descripción |
|---------|------|-------------|
| `bug_id` | INTEGER PK | ID único del bug |
| `summary` | TEXT | Título corto (siempre presente) |
| `product` | TEXT | Producto Mozilla (Firefox, Core, etc.) |
| `component` | TEXT | Subsistema o módulo |
| `priority` | TEXT | `P1`–`P5` o `--` |
| `severity` | TEXT | `S1`–`S4`, `blocker`, `critical`, `major`, `minor`, `normal`, `trivial`, `--` |
| `status` | TEXT | `NEW`, `ASSIGNED`, `RESOLVED`, `VERIFIED`, `UNCONFIRMED`, `REOPENED` |
| `resolution` | TEXT | `FIXED`, `DUPLICATE`, `WONTFIX`, `INVALID`, `INCOMPLETE`, `WORKSFORME`, `MOVED`, `INACTIVE` |
| `type` | TEXT | `defect`, `enhancement`, `task` |
| `cluster_id` | INTEGER | Cluster KMeans (0–99) |
| `x`, `y` | REAL | Coordenadas UMAP 2D para el grafo |
| `version` | TEXT | Versión del producto (nullable) |
| `creation_time` | TEXT | ISO 8601 — fecha de creación |
| `last_change_time` | TEXT | ISO 8601 — última modificación |
| `keywords` | TEXT | Lista separada por comas (nullable) |
| `comment_count` | INTEGER | Total de comentarios en Bugzilla |
| `creator` | TEXT | Email del autor |
| `assigned_to` | TEXT | Email del asignado (null si nobody) |
| `description` | TEXT | Primer comentario del bug, ≤2000 chars (52,190 bugs tienen descripción) |

### Tabla `clusters` — 100 filas

| Columna | Descripción |
|---------|-------------|
| `cluster_id` | 0–99 |
| `size` | Cantidad de bugs en el cluster |
| `x`, `y` | Centroide UMAP del cluster |

### Tabla `edges` — 968,547 filas

Aristas de similitud coseno entre bugs del mismo cluster.

| Columna | Descripción |
|---------|-------------|
| `bug_id_a`, `bug_id_b` | Par de bugs |
| `similarity` | Float 0.354–1.0 (solo se guardan ≥ 0.15) |

### Tabla `wordcounts` — 1,512,505 filas

Top-30 palabras por frecuencia por bug (stopwords removidas).

| Columna | Descripción |
|---------|-------------|
| `bug_id` | FK a bugs |
| `word` | Término |
| `count` | Frecuencia en todos los comentarios del bug |

### Tabla `comments` — 857,410 filas

Hasta 50 comentarios por bug, texto ≤500 chars, orden cronológico.

| Columna | Descripción |
|---------|-------------|
| `id` | PK autoincrement |
| `bug_id` | FK a bugs |
| `creator` | Email del autor |
| `time` | ISO 8601 |
| `text` | Texto del comentario (truncado a 500 chars) |

### Índices

```sql
idx_bugs_cluster   ON bugs(cluster_id)
idx_edges_a        ON edges(bug_id_a)
idx_edges_b        ON edges(bug_id_b)
idx_wc_bug         ON wordcounts(bug_id)
idx_comments_bug   ON comments(bug_id)
```

---

## Datasets originales (`backend/data/*.parquet`)

| Archivo | Filas | Descripción |
|---------|-------|-------------|
| `bug_metadata.parquet` | ~225K | Metadatos completos de bugs (40+ columnas) |
| `bug_comments.parquet` | ~1M | Comentarios con texto completo |
| `contributors.parquet` | — | Perfiles de colaboradores |
| `ctqrs_scores.parquet` | — | Scores de calidad de reportes |
| `good_bug_reports.parquet` | — | Subset de bugs bien documentados |

---

## Cómo regenerar/modificar la DB

**Migración incremental** (rápido, no rehace UMAP):
```bash
cd backend
uv run python scripts/enrich_db.py
# Idempotente — salta columnas/tablas que ya existen
```

**Rebuild completo** (30+ minutos por UMAP):
```bash
cd backend
uv run python scripts/precompute.py
```

---

## Colores del frontend

| Prioridad | Color |
|-----------|-------|
| P1 | `#fc5c65` rojo |
| P2 | `#fd9644` naranja |
| P3 | `#fed330` amarillo |
| P4 | `#26de81` verde |
| P5 | `#2bcbba` teal |
| — | `#778ca3` gris |

Los colores de cluster se generan dinámicamente: `hsl((id * 137.508) % 360, 65%, 55%)`.
