# Layout de la vista principal (`WorkspaceView.vue`) — A+C

Layout **A+C** (ref. RepoTale Fig.1 + paper Twitter/X). Mockups de decisión en
`doc/layout-variantes-mockups.html` y `doc/integracion-twitter-colaboracion-mockup.html`.

## Estructura

**Armazón invariante.** Las tres columnas y sus bloques existen desde el primer
render, con o sin cluster abierto. Abrir un cluster o una incidencia **rellena**
paneles que ya ocupaban su sitio; nunca los monta ni los desmonta, así que la
geometría de la pantalla no cambia y el analista no pierde el punto de
referencia. Los paneles sin datos muestran un marcador de posición (`.empty`).

```
┌──────────┬─────────────────────────┬──────────┐
│ rail-left│        center           │rail-right│
│ 320px    │  ┌ center-canvas ─────┐ │ 420px    │
│ personas │  │ mapa OR grafo      │ │ mapa mini│
│          │  │ cluster OR colab   │ │ tópicos  │
│ Cluster  │  ├ center-detail ─────┤ │ Wordcloud│
│ Overview │  │ BugDetail (tabs)   │ │ Tabs     │
│ +Recomend│  │ sitio reservado    │ │ Árbol    │
│          │  └────────────────────┘ │          │
└──────────┴─────────────────────────┴──────────┘
```

| Zona | Clase | Contenido |
|---|---|---|
| Riel izq | `.rail-left` | `ClusterOverview` (stats + top devs + dev seleccionado) · `RecommendPanel` |
| Centro arriba | `.center-canvas` | `GraphCanvas mode="map"`, `GraphCanvas mode="cluster"` **o** `CollaborationGraph` (según `store.centerView`) |
| Centro abajo | `.center-detail` | `BugDetail` (tabs Resumen/Historia/Comentarios) |
| Riel der | `.rail-right` | mini-mapa · `WordcloudTabs` (temas/términos/autores) · `DendrogramTree` |

## Toggle del centro
En el topbar, `Mapa ⇄ Cluster ⇄ Colaboración` → `store.setCenterView()`. Es el
**único** control que cambia lo que se dibuja en el lienzo; el resto de la
pantalla no se mueve. "Cluster" y "Colaboración" quedan deshabilitados mientras
no haya cluster abierto. "Colaboración" muestra la **red de devs**
(`CollaborationGraph`, datos de `/api/graph/cluster/{id}/collaboration`, layout
ForceAtlas2). Clic en un nodo → `store.selectDev` → la tarjeta del dev aparece en
el riel izq (`ClusterOverview`).

Mientras el lienzo central muestra el mapa, el mini-mapa del riel derecho cede el
turno (conserva su alto, sin dibujar) para no tener dos renderizadores Sigma
sobre el mismo grafo.

## Componentes
`BugDetail.vue` (reemplaza BugInspector+modal), `WordcloudTabs.vue`,
`ClusterOverview.vue`, `CollaborationGraph.vue`.
**Huérfanos** (ya no se importan): `BugInspector.vue`, `BugDock.vue`.
**Retirado**: `ActivityChart.vue` (actividad y crecimiento mensual). Ninguna
tarea del análisis D1--D4 lo usaba y el paper no apoyaba ningún resultado en él.
El endpoint `/api/graph/cluster/{id}/activity` sigue existiendo en el backend,
sin consumidor.

## Datos / store
`store.centerView` ('map'|'cluster'|'collab', arranca en 'map'),
`store.collaboration`, `store.selectedDev`, `store.setCenterView()`,
`store.selectDev()`. `collaboration` es perezosa (al pasar a 'collab').

## No romper
- `GraphCanvas` difiere init de Sigma hasta tener tamaño (size-aware) — vale para
  los huecos que arrancan en 0 (centro, rieles).
- `min-height:0` en `.center`, `.center-canvas`, `.rail*` para que el flex no
  desborde.
- El click en la nube del bug (WordcloudTabs) filtra comentarios → `BugDetail`
  cambia a la pestaña Comentarios; la del cluster filtra el grafo (searchQuery).
- Los paneles deslizantes (árbol de tópicos, perfiles) se superponen al armazón:
  no deben empujarlo ni redimensionarlo.
