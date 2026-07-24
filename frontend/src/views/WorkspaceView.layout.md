# Layout de la vista principal (`WorkspaceView.vue`) — A+C

Layout **A+C** (ref. RepoTale Fig.1 + paper Twitter/X). Mockups de decisión en
`doc/layout-variantes-mockups.html` y `doc/integracion-twitter-colaboracion-mockup.html`.

## Estructura

**Sin cluster** (`isMap`): el mapa de clusters (`<GraphCanvas mode="map">`, clase
`.map-full`) ocupa todo el centro.

**Con cluster** — 3 zonas (flex):

```
┌──────────┬─────────────────────────┬──────────┐
│ rail-left│        center           │rail-right│
│ 250px    │  ┌ center-canvas ─────┐ │ 320px    │
│ personas │  │ grafo cluster  OR  │ │ tópicos  │
│          │  │ red colaboración   │ │          │
│ Cluster  │  ├ center-detail ─────┤ │ Wordcloud│
│ Overview │  │ BugDetail (tabs)   │ │ Tabs     │
│ +Recomend│  │ (solo bajo el      │ │ Activity │
│          │  │  grafo)            │ │ Chart    │
│          │  └────────────────────┘ │ Árbol    │
└──────────┴─────────────────────────┴──────────┘
```

| Zona | Clase | Contenido |
|---|---|---|
| Riel izq | `.rail-left` | `ClusterOverview` (stats + top devs + dev seleccionado) · `RecommendPanel` (si hay bug) |
| Centro arriba | `.center-canvas` | `GraphCanvas mode="cluster"` **o** `CollaborationGraph` (según `store.centerView`) |
| Centro abajo | `.center-detail` | `BugDetail` (tabs Resumen/Historia/Comentarios) — solo si hay bug |
| Riel der | `.rail-right` | `WordcloudTabs` (temas/términos/autores) · `ActivityChart` · `DendrogramTree` |

## Toggle del centro (paper Twitter/X)
En el topbar, `Cluster ⇄ Colaboración` → `store.setCenterView()`. "Colaboración"
muestra la **red de devs** (`CollaborationGraph`, datos de
`/api/graph/cluster/{id}/collaboration`, layout ForceAtlas2). Clic en un nodo →
`store.selectDev` → la tarjeta del dev aparece en el riel izq (`ClusterOverview`).

## Componentes nuevos de esta iteración
`BugDetail.vue` (reemplaza BugInspector+modal), `WordcloudTabs.vue`,
`ClusterOverview.vue`, `ActivityChart.vue`, `CollaborationGraph.vue`.
**Huérfanos** (ya no se importan): `BugInspector.vue`, `BugDock.vue`.

## Datos / store
`store.centerView` ('cluster'|'collab'), `store.activity`, `store.collaboration`,
`store.selectedDev`, `store.setCenterView()`, `store.selectDev()`. `activity` se
carga con el cluster; `collaboration` es perezosa (al pasar a 'collab').

## No romper
- `GraphCanvas` difiere init de Sigma hasta tener tamaño (size-aware) — vale para
  los huecos que arrancan en 0 (centro, rieles).
- `min-height:0` en `.center`, `.center-canvas`, `.rail*` para que el flex no
  desborde.
- El click en la nube del bug (WordcloudTabs) filtra comentarios → `BugDetail`
  cambia a la pestaña Comentarios; la del cluster filtra el grafo (searchQuery).
