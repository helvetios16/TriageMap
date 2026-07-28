<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
import type Graph from 'graphology'
import Sigma from 'sigma'
import { createNodeBorderProgram } from '@sigma/node-border'
import { useGraphStore } from '@/stores/graph'
import { clusterColor, graphColors, subgroupRgba } from '@/utils/colors'
import { blobPath } from '@/utils/blobs'
import { useTheme } from '@/composables/useTheme'
import type { DendroFlatNode } from '@/api'

const store = useGraphStore()
const { isLight } = useTheme()
// Paleta del lienzo según el tema. Los reducers la leen en cada refresh, así que
// basta refrescar Sigma al cambiar de tema para que adopte los colores nuevos.
const palette = computed(() => graphColors(isLight.value))

const props = defineProps<{
  graph: Graph
  // Modo del lienzo. Como ahora el mapa y el panel del cluster se muestran a la
  // vez, cada instancia necesita su propio modo (no el global store.viewMode):
  //  · 'map'     → nube de clusters (realce/atenuado por cluster)
  //  · 'cluster' → grafo interno del cluster (realce por vecinos del árbol)
  mode?: 'map' | 'cluster'
}>()

const mode = computed<'map' | 'cluster'>(
  () => props.mode ?? (store.viewMode === 'clusters' ? 'map' : 'cluster'),
)

const emit = defineEmits<{
  clickNode: [key: string]
  clickStage: []
  hoverNode: [key: string | null]
}>()

// Umbral para activar el programa de nodo con borde también en el mapa: por
// debajo de esto (p. ej. OpenJ9, ~5.5K puntos) el costo del segundo trazo por
// nodo es despreciable; por encima (Mozilla, ~196K) se prefiere 'circle' simple.
const MAP_BORDER_POINT_LIMIT = 20_000

const container = ref<HTMLElement>()
const hoveredNode = ref<string | null>(null)
let renderer: Sigma | null = null
let resizeObserver: ResizeObserver | null = null

// Overlay SVG sobre el canvas: líneas + marcadores de cluster (en el mapa).
interface OLine { x1: number; y1: number; x2: number; y2: number }
interface ONode {
  x: number
  y: number
  r: number
  color: string
  label: string
  primary: boolean
  // Marca de diagnóstico: el tema depende de una sola persona y el subsistema
  // que lo contiene no lo delata. Va como anillo aparte para no competir con el
  // color de cluster, que es lo que organiza el mapa.
  hidden?: boolean
}
const overlayLines = ref<OLine[]>([])
const overlayNodes = ref<ONode[]>([])

// Halos de CONTENCIÓN por subgrupo del dendrograma (vista de cluster): el layout
// por fuerzas separa mucho los subgrupos débilmente conectados ("islas"); el halo
// hace legible el agrupamiento sin depender de cuán cerca o lejos queden en el
// plano. Se dibujan DETRÁS del grafo (ver .containment-layer más abajo).
interface Blob { path: string; color: string }
const containmentBlobs = ref<Blob[]>([])
const MIN_LEAVES_FOR_CONTAINMENT = 8

// Corta el árbol en `k` subgrupos removiendo las k-1 fusiones de mayor altura
// (el mismo criterio que un corte fcluster estándar), y devuelve los bug_id
// hoja de cada subgrupo resultante.
function cutDendrogram(nodes: DendroFlatNode[], k: number): number[][] {
  const byId = new Map(nodes.map((n) => [n.id, n]))
  const children = new Map<number, number[]>()
  let root: number | null = null
  for (const n of nodes) {
    if (n.parent == null) root = n.id
    else {
      if (!children.has(n.parent)) children.set(n.parent, [])
      children.get(n.parent)!.push(n.id)
    }
  }
  if (root == null) return []
  const isLeaf = (id: number) => !children.has(id)
  const roots = [root]
  while (roots.length < k) {
    let bestIdx = -1
    let bestHeight = -Infinity
    for (let i = 0; i < roots.length; i++) {
      if (isLeaf(roots[i]!)) continue
      const h = byId.get(roots[i]!)?.height ?? -Infinity
      if (h > bestHeight) {
        bestHeight = h
        bestIdx = i
      }
    }
    if (bestIdx === -1) break // ya no quedan nodos internos que subdividir
    const kids = children.get(roots[bestIdx]!) ?? []
    roots.splice(bestIdx, 1, ...kids)
  }
  return roots.map((r) => {
    const leaves: number[] = []
    const stack = [r]
    while (stack.length) {
      const id = stack.pop() as number
      const node = byId.get(id)
      if (!node) continue
      if (node.bug_id != null) leaves.push(node.bug_id)
      const kids = children.get(id)
      if (kids) stack.push(...kids)
    }
    return leaves
  })
}

function updateContainment() {
  const blobs: Blob[] = []
  const dendro = store.dendrogram
  if (renderer && mode.value === 'cluster' && dendro && dendro.n_leaves >= MIN_LEAVES_FOR_CONTAINMENT) {
    const k = Math.min(6, Math.max(2, Math.round(Math.sqrt(dendro.n_leaves) / 1.5)))
    const groups = cutDendrogram(dendro.nodes, k)
    groups.forEach((leafBugIds, gi) => {
      const pts: { x: number; y: number }[] = []
      for (const bid of leafBugIds) {
        const key = String(bid)
        if (!props.graph.hasNode(key)) continue
        const a = props.graph.getNodeAttributes(key)
        pts.push(renderer!.graphToViewport({ x: a.x as number, y: a.y as number }))
      }
      const path = blobPath(pts, 20)
      if (path) blobs.push({ path, color: subgroupRgba(gi, isLight.value ? 0.16 : 0.14) })
    })
  }
  containmentBlobs.value = blobs
}

function updateOverlay() {
  const lines: OLine[] = []
  const nodes: ONode[] = []
  updateContainment()
  if (renderer) {
    if (mode.value === 'cluster' && store.selectedBug) {
      // Dentro del cluster: bug seleccionado → sus vecinos del ÁRBOL.
      const selKey = String(store.selectedBug.bug_id)
      if (props.graph.hasNode(selKey)) {
        const sa = props.graph.getNodeAttributes(selKey)
        const sp = renderer.graphToViewport({ x: sa.x as number, y: sa.y as number })
        for (const nb of store.treeNeighbors) {
          const k = String(nb)
          if (!props.graph.hasNode(k)) continue
          const na = props.graph.getNodeAttributes(k)
          const p = renderer.graphToViewport({ x: na.x as number, y: na.y as number })
          lines.push({ x1: sp.x, y1: sp.y, x2: p.x, y2: p.y })
        }
      }
    } else if (
      mode.value === 'map' &&
      store.primaryCluster != null &&
      store.highlightedClusters.size
    ) {
      // En el mapa: cluster primario → cercanos, con MARCADORES visibles de cluster.
      const byId = new Map(store.clusters.map((c) => [c.cluster_id, c]))
      const prim = byId.get(store.primaryCluster)
      if (prim) {
        const sp = renderer.graphToViewport({ x: prim.x, y: prim.y })
        nodes.push({ x: sp.x, y: sp.y, r: 9, color: clusterColor(store.primaryCluster),
                     label: `#${store.primaryCluster}`, primary: true })
        for (const cid of store.highlightedClusters) {
          if (cid === store.primaryCluster) continue
          const c = byId.get(cid)
          if (!c) continue
          const p = renderer.graphToViewport({ x: c.x, y: c.y })
          lines.push({ x1: sp.x, y1: sp.y, x2: p.x, y2: p.y })
          nodes.push({ x: p.x, y: p.y, r: 6, color: clusterColor(cid),
                       label: `#${cid}`, primary: false })
        }
      }
    }

    // Marca de concentración oculta, siempre visible en el mapa: los temas que
    // dependen de una sola persona sin que su subsistema lo delate. Se dibuja
    // como anillo sobre el centroide del tema, encima de la nube de puntos.
    if (mode.value === 'map' && store.hiddenTopics.size) {
      // El radio se escala con el lienzo: el mini-mapa del riel usa el mismo
      // componente, y un anillo fijo lo taparía entero.
      const box = container.value
      const side = box ? Math.min(box.offsetWidth, box.offsetHeight) : 400
      const r = Math.max(4, Math.min(13, side * 0.028))
      const marked = new Set(nodes.map((n) => n.label))
      for (const c of store.clusters) {
        if (!store.hiddenTopics.has(c.cluster_id)) continue
        if (marked.has(`#${c.cluster_id}`)) continue
        const p = renderer.graphToViewport({ x: c.x, y: c.y })
        nodes.push({ x: p.x, y: p.y, r, color: 'transparent',
                     label: `#${c.cluster_id}`, primary: false, hidden: true })
      }
    }
  }
  overlayLines.value = lines
  overlayNodes.value = nodes
}

function initSigma() {
  if (!container.value) return
  renderer?.kill()
  hoveredNode.value = null // evita que un nodo "hover" obsoleto atenúe el grafo nuevo
  // Nodos con anillo de contraste (borderColor por nodo) para que sean perceptibles
  // sobre el canvas sin depender del matiz del relleno. Siempre en la vista de
  // cluster; en el mapa solo si el dataset activo es chico (ver MAP_BORDER_POINT_LIMIT).
  const useBordered = mode.value === 'cluster' || props.graph.order <= MAP_BORDER_POINT_LIMIT
  renderer = new Sigma(props.graph, container.value, {
    minCameraRatio: 0.05,
    maxCameraRatio: 20,
    labelFont: 'Inter, sans-serif',
    labelSize: 11,
    labelColor: { color: palette.value.label },
    defaultEdgeColor: palette.value.edge,
    defaultNodeColor: palette.value.node,
    defaultNodeType: useBordered ? 'bordered' : 'circle',
    nodeProgramClasses: useBordered
      ? {
          bordered: createNodeBorderProgram({
            borders: [
              {
                size: { value: 1.4, mode: 'pixels' },
                color: { attribute: 'borderColor', defaultValue: palette.value.label },
              },
              { size: { fill: true }, color: { attribute: 'color' } },
            ],
          }),
        }
      : undefined,
    renderEdgeLabels: false,
    renderLabels: false,
    allowInvalidContainer: true,
    defaultDrawNodeLabel: () => {},
    defaultDrawNodeHover: () => {},
    nodeReducer: (node, data) => {
      const res = { ...data }
      // Anillo de contraste por defecto (se desactiva más abajo en nodos atenuados).
      res.borderColor = palette.value.label
      // La mayoría de los atenuados funden su borde con el relleno (ver más abajo);
      // los no-relacionados con el bug seleccionado son la excepción: conservan el
      // anillo para seguir siendo perceptibles aunque su relleno se apague.
      let keepBorderWhenDim = false
      if (store.searchQuery) {
        const query = store.searchQuery.toLowerCase().trim()
        const matchId = String(node).includes(query)
        const matchSummary = (data.summary || '').toLowerCase().includes(query)
        const matchProduct = (data.product || '').toLowerCase().includes(query)
        const matchComponent = (data.component || '').toLowerCase().includes(query)
        const matchKeywords = (data.keywords || '').toLowerCase().includes(query)

        const isMatch = matchId || matchSummary || matchProduct || matchComponent || matchKeywords

        if (isMatch) {
          if (hoveredNode.value) {
            if (node === hoveredNode.value) {
              res.size = data.size * 1.4
              res.highlighted = true
            } else if (props.graph.areNeighbors(node, hoveredNode.value)) {
              res.size = data.size * 1.15
            } else {
              res.color = palette.value.dim(0.25)
              res.label = null
            }
          } else if (store.hoveredKeyword) {
            const nodeKeywords = (data.keywords || '')
              .split(/[;,]/)
              .map((k: string) => k.trim().toLowerCase())
            const targetKw = store.hoveredKeyword.toLowerCase()
            if (nodeKeywords.includes(targetKw)) {
              res.size = data.size * 1.3
              res.highlighted = true
            } else {
              res.color = palette.value.dim(0.25)
              res.label = null
            }
          } else {
            res.size = data.size * 1.2
            res.highlighted = true
          }
        } else {
          res.color = palette.value.dim(0.25) // Dim unmatched nodes
          res.label = null
        }
      } else if (store.hoveredKeyword) {
        const nodeKeywords = (data.keywords || '')
          .split(/[;,]/)
          .map((k: string) => k.trim().toLowerCase())
        const targetKw = store.hoveredKeyword.toLowerCase()
        if (nodeKeywords.includes(targetKw)) {
          res.size = data.size * 1.3
          res.highlighted = true
        } else {
          res.color = palette.value.dim(0.25) // Dim unmatched nodes
          res.label = null
        }
      } else if (hoveredNode.value) {
        if (node === hoveredNode.value) {
          res.highlighted = true
          res.size = data.size * 1.4
        } else if (mode.value === 'map') {
          // Vista de clusters: sin aristas → no atenuar, todos visibles
        } else if (props.graph.areNeighbors(node, hoveredNode.value)) {
          res.size = data.size * 1.15
          res.highlighted = false
        } else {
          res.color = palette.value.dim(0.25) // Dim unconnected nodes
          res.label = null // Hide labels for unconnected nodes
        }
      }
      // Mapa: realce de clusters. El GRUPO (hover de una rama del árbol) tiene
      // prioridad; si no, el cluster primario + cercanos (clic en el árbol).
      if (mode.value === 'map' && !store.searchQuery) {
        const cid = (data as any).cluster_id
        if (store.groupClusters.size) {
          if (store.groupClusters.has(cid)) {
            res.size = (data.size || 2) * 1.7
            res.highlighted = true
            res.zIndex = 18
          } else {
            res.color = palette.value.dim(0.08)
            keepBorderWhenDim = true
          }
        } else if (store.highlightedClusters.size) {
          if (cid === store.primaryCluster) {
            res.size = (data.size || 2) * 2.4
            res.highlighted = true
            res.zIndex = 25
          } else if (store.highlightedClusters.has(cid)) {
            res.size = (data.size || 2) * 1.4
            res.zIndex = 12
          } else {
            res.color = palette.value.dim(0.1)
            keepBorderWhenDim = true
          }
        }
      }

      // Cluster: filtros por estado y componente (AND si ambos activos). Colorea
      // los que coinciden con el estado (verde=abierto, morado=cerrado) y atenúa
      // los que no pasan alguno de los dos. Inactivo si hay búsqueda o bug abierto.
      if (
        mode.value === 'cluster' &&
        (store.statusFilter !== 'all' || store.componentFilter.size > 0) &&
        !store.searchQuery &&
        !store.selectedBug
      ) {
        const st = (data as any).status || ''
        const comp = (data as any).component || ''
        const statusOk = store.statusFilter === 'all' || st === store.statusFilter
        const compOk = store.componentFilter.size === 0 || store.componentFilter.has(comp)
        if (statusOk && compOk) {
          if (store.statusFilter !== 'all') res.color = store.statusFilter === 'open' ? '#34d399' : '#c084fc'
        } else {
          res.color = palette.value.dim(0.12)
          res.label = null
          keepBorderWhenDim = true
        }
      }

      // Cluster: al SELECCIONAR un bug, resaltar sus vecinos SEGÚN EL ÁRBOL
      // (dendrograma, distancia cofenética) — no según las aristas del grafo.
      if (
        mode.value === 'cluster' &&
        store.selectedBug &&
        !hoveredNode.value &&
        !store.searchQuery &&
        node !== String(store.selectedBug.bug_id)
      ) {
        if (store.treeNeighbors.has(Number(node))) {
          res.size = (data.size || 4) * 1.6
          res.highlighted = true
        } else {
          res.color = palette.value.dim(0.18)
          res.label = null
          keepBorderWhenDim = true
        }
      }

      // Resaltado cruzado: el bug seleccionado (en el árbol o aquí) siempre destaca
      if (store.selectedBug && node === String(store.selectedBug.bug_id)) {
        res.size = (data.size || 4) * 2.8
        res.highlighted = true
        res.color = palette.value.selected
        res.zIndex = 30
      }
      // Nodo atenuado (relleno rgba semitransparente): el borde iguala al relleno
      // para que no resalte por encima de los activos, salvo cuando el atenuado es
      // por no-relación con el bug seleccionado: ahí se conserva el anillo para
      // que el nodo siga siendo visible como existente, solo que no relacionado.
      if (typeof res.color === 'string' && res.color.startsWith('rgba(') && !keepBorderWhenDim) {
        res.borderColor = res.color
      }
      return res
    },
    edgeReducer: (edge, data) => {
      const res = { ...data }
      if (store.searchQuery || store.hoveredKeyword) {
        res.hidden = true // Hide all edges during active searches or keyword highlights
      } else if (hoveredNode.value) {
        const extremities = props.graph.extremities(edge)
        if (extremities.includes(hoveredNode.value)) {
          res.size = 1.8
          res.color = palette.value.edgeHi // arista resaltada (según tema)
          res.zIndex = 10
        } else {
          res.hidden = true // Hide other edges
        }
      }
      return res
    },
  })

  renderer.on('clickNode', ({ node }) => emit('clickNode', node))
  renderer.on('clickStage', () => emit('clickStage'))
  renderer.on('enterNode', ({ node }) => {
    hoveredNode.value = node
    emit('hoverNode', node)
    // En el mapa semántico (≈196K nodos) refrescar en cada hover es carísimo;
    // el resaltado de vecinos solo aplica a la vista de un cluster.
    if (mode.value === 'cluster') renderer?.refresh()
  })
  renderer.on('leaveNode', () => {
    hoveredNode.value = null
    emit('hoverNode', null)
    if (mode.value === 'cluster') renderer?.refresh()
  })
  // Mantener las líneas sincronizadas con cada render (pan/zoom/refresh)
  renderer.on('afterRender', updateOverlay)
}

// ¿El contenedor ya tiene un tamaño real? El panel del cluster se monta dentro de
// una transición, así que en el primer frame puede medir 0×0. Construir Sigma ahí
// hace que autoajuste el grafo contra un tamaño inválido y quede descolocado
// (arriba-izquierda, tamaño tipo ventana). Diferimos la construcción hasta tener tamaño.
function hasSize() {
  return !!container.value && container.value.offsetWidth > 0 && container.value.offsetHeight > 0
}
function syncSigma() {
  if (!hasSize()) return // aún sin layout → lo hará el ResizeObserver cuando llegue el tamaño
  if (!renderer) initSigma() // primer tamaño válido → construye y autoajusta bien
  else {
    renderer.resize()
    renderer.refresh()
  }
}

onMounted(() => {
  // El canvas cambia de tamaño al montar el panel / abrir el inspector / ocultar el árbol.
  resizeObserver = new ResizeObserver(() => syncSigma())
  if (container.value) resizeObserver.observe(container.value)
  syncSigma() // si ya tiene tamaño, construye ya; si no, espera al observer
})
onUnmounted(() => {
  resizeObserver?.disconnect()
  resizeObserver = null
  renderer?.kill()
  renderer = null
})

watch(
  () => props.graph,
  () => {
    // Sigma se ata al grafo al construirse → hay que reconstruir. Si el contenedor
    // todavía no tiene tamaño, se reconstruirá cuando el ResizeObserver lo reporte.
    if (hasSize()) initSigma()
    else {
      renderer?.kill()
      renderer = null
    }
  },
)
watch(
  () => store.hoveredKeyword,
  () => {
    renderer?.refresh()
  },
)
watch(
  () => store.searchQuery,
  () => {
    renderer?.refresh()
  },
)
watch(
  () => store.statusFilter,
  () => renderer?.refresh(),
)
// El diagnóstico de concentración llega por red después del primer render, así
// que hay que rehacer el overlay cuando aparece: el marcador vive ahí, no en el
// grafo, y sin esto no se dibujaría hasta el siguiente pan o zoom.
watch(
  () => store.hiddenTopics,
  () => {
    updateOverlay()
    renderer?.refresh()
  },
)
watch(
  () => store.componentFilter,
  () => renderer?.refresh(),
  { deep: true },
)
function focusOn(key: string, ratio: number) {
  if (!renderer) return
  try {
    const disp = renderer.getNodeDisplayData(key)
    if (disp) renderer.getCamera().animate({ x: disp.x, y: disp.y, ratio }, { duration: 550 })
  } catch {
    /* el nodo no está en este grafo */
  }
}

watch(
  () => store.selectedBug?.bug_id,
  (bid) => {
    renderer?.refresh()
    if (bid != null && mode.value === 'cluster') focusOn(String(bid), 0.35)
  },
)

// Señal de cámara desde el store (p. ej. clic en el árbol de clusters)
watch(
  () => store.focusSignal,
  (sig) => {
    if (sig) focusOn(sig.key, sig.ratio)
  },
)

// Vecinos según el árbol (recalculados al cargar el dendrograma o cambiar el bug)
watch(
  () => store.treeNeighbors,
  () => renderer?.refresh(),
)

// Realce de clusters en el mapa → reproyectar
watch(
  () => [store.primaryCluster, store.highlightedClusters, store.groupClusters],
  () => renderer?.refresh(),
  { deep: true },
)

// Cambio de tema (claro/oscuro): actualizar ajustes "globales" de Sigma (que no
// pasan por los reducers) y refrescar para que los reducers relean la paleta.
watch(isLight, () => {
  if (!renderer) return
  renderer.setSetting('labelColor', { color: palette.value.label })
  renderer.setSetting('defaultEdgeColor', palette.value.edge)
  renderer.setSetting('defaultNodeColor', palette.value.node)
  renderer.refresh()
})
</script>

<template>
  <div class="graph-wrap">
    <svg v-if="containmentBlobs.length" class="containment-layer">
      <path v-for="(b, i) in containmentBlobs" :key="'blob' + i" :d="b.path" :fill="b.color" />
    </svg>
    <div ref="container" class="graph-canvas" />
    <svg v-if="overlayLines.length || overlayNodes.length" class="tree-links">
      <line
        v-for="(l, i) in overlayLines"
        :key="'l' + i"
        :x1="l.x1"
        :y1="l.y1"
        :x2="l.x2"
        :y2="l.y2"
      />
      <g v-for="(n, i) in overlayNodes" :key="'n' + i" :transform="`translate(${n.x},${n.y})`">
        <template v-if="n.hidden">
          <circle :r="n.r" class="hidden-ring" />
          <circle :r="2" class="hidden-dot" />
          <title>Tema con concentración oculta por el campo declarado</title>
        </template>
        <template v-else>
          <circle :r="n.r" :fill="n.color" :class="{ primary: n.primary }" />
          <text :x="n.r + 4" y="4" :class="{ primary: n.primary }">{{ n.label }}</text>
        </template>
      </g>
    </svg>
  </div>
</template>

<style scoped>
.graph-wrap {
  position: relative;
  width: 100%;
  height: 100%;
  /* El fondo vive acá (no en .graph-canvas) para que la capa de contención,
     detrás del canvas de Sigma pero delante del fondo, se alcance a ver a
     través del canvas transparente. */
  background: var(--c-canvas);
}
.graph-canvas {
  position: relative;
  width: 100%;
  height: 100%;
  background: transparent;
  z-index: 1;
}
.containment-layer {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
  z-index: 0;
}
.tree-links {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
  z-index: 10;
}
.tree-links line {
  stroke: #fbbf24;
  stroke-width: 1.6;
  stroke-opacity: 0.7;
  stroke-linecap: round;
}
.tree-links circle {
  stroke: var(--c-canvas);
  stroke-width: 2;
}
.tree-links circle.primary {
  stroke: #fff;
  stroke-width: 2.5;
}
/* Marca de concentración oculta: anillo, no relleno, para no disputarle el
   color de cluster a la nube de puntos, que es lo que organiza el mapa. */
.tree-links circle.hidden-ring {
  fill: rgba(245, 158, 11, 0.12);
  stroke: #f59e0b;
  stroke-width: 2.2;
  stroke-dasharray: 5 3.5;
}
.tree-links circle.hidden-dot {
  fill: #f59e0b;
  stroke: none;
}
.tree-links text {
  fill: #cbd5e1;
  font: 11px Inter, system-ui, sans-serif;
  paint-order: stroke;
  stroke: var(--c-canvas);
  stroke-width: 3px;
}
.tree-links text.primary {
  fill: #fff;
  font-weight: 700;
  font-size: 12px;
}
</style>
