<script setup lang="ts">
import { ref, onMounted, onUnmounted, watch } from 'vue'
import type Graph from 'graphology'
import Sigma from 'sigma'
import { useGraphStore } from '@/stores/graph'
import { clusterColor } from '@/utils/colors'

const store = useGraphStore()

const props = defineProps<{
  graph: Graph
}>()

const emit = defineEmits<{
  clickNode: [key: string]
  clickStage: []
  hoverNode: [key: string | null]
}>()

const container = ref<HTMLElement>()
const hoveredNode = ref<string | null>(null)
let renderer: Sigma | null = null
let resizeObserver: ResizeObserver | null = null

// Overlay SVG sobre el canvas: líneas + marcadores de cluster (en el mapa).
interface OLine { x1: number; y1: number; x2: number; y2: number }
interface ONode { x: number; y: number; r: number; color: string; label: string; primary: boolean }
const overlayLines = ref<OLine[]>([])
const overlayNodes = ref<ONode[]>([])

function updateOverlay() {
  const lines: OLine[] = []
  const nodes: ONode[] = []
  if (renderer) {
    if (store.viewMode === 'cluster' && store.selectedBug) {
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
      store.viewMode === 'clusters' &&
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
  }
  overlayLines.value = lines
  overlayNodes.value = nodes
}

function initSigma() {
  if (!container.value) return
  renderer?.kill()
  hoveredNode.value = null // evita que un nodo "hover" obsoleto atenúe el grafo nuevo
  renderer = new Sigma(props.graph, container.value, {
    minCameraRatio: 0.05,
    maxCameraRatio: 20,
    labelFont: 'Inter, sans-serif',
    labelSize: 11,
    labelColor: { color: '#e2e8f0' },
    defaultEdgeColor: 'rgba(150,160,255,0.12)',
    defaultNodeColor: '#6366f1',
    renderEdgeLabels: false,
    renderLabels: false,
    allowInvalidContainer: true,
    defaultDrawNodeLabel: () => {},
    defaultDrawNodeHover: () => {},
    nodeReducer: (node, data) => {
      const res = { ...data }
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
              res.color = 'rgba(40, 50, 70, 0.25)'
              res.label = null
            }
          } else if (store.hoveredKeyword) {
            const nodeKeywords = (data.keywords || '')
              .split(',')
              .map((k: string) => k.trim().toLowerCase())
            const targetKw = store.hoveredKeyword.toLowerCase()
            if (nodeKeywords.includes(targetKw)) {
              res.size = data.size * 1.3
              res.highlighted = true
            } else {
              res.color = 'rgba(40, 50, 70, 0.25)'
              res.label = null
            }
          } else {
            res.size = data.size * 1.2
            res.highlighted = true
          }
        } else {
          res.color = 'rgba(40, 50, 70, 0.25)' // Dim unmatched nodes
          res.label = null
        }
      } else if (store.hoveredKeyword) {
        const nodeKeywords = (data.keywords || '')
          .split(',')
          .map((k: string) => k.trim().toLowerCase())
        const targetKw = store.hoveredKeyword.toLowerCase()
        if (nodeKeywords.includes(targetKw)) {
          res.size = data.size * 1.3
          res.highlighted = true
        } else {
          res.color = 'rgba(40, 50, 70, 0.25)' // Dim unmatched nodes
          res.label = null
        }
      } else if (hoveredNode.value) {
        if (node === hoveredNode.value) {
          res.highlighted = true
          res.size = data.size * 1.4
        } else if (store.viewMode === 'clusters') {
          // Vista de clusters: sin aristas → no atenuar, todos visibles
        } else if (props.graph.areNeighbors(node, hoveredNode.value)) {
          res.size = data.size * 1.15
          res.highlighted = false
        } else {
          res.color = 'rgba(40, 50, 70, 0.25)' // Dim unconnected nodes
          res.label = null // Hide labels for unconnected nodes
        }
      }
      // Mapa: realce de clusters. El GRUPO (hover de una rama del árbol) tiene
      // prioridad; si no, el cluster primario + cercanos (clic en el árbol).
      if (store.viewMode === 'clusters' && !store.searchQuery) {
        const cid = (data as any).cluster_id
        if (store.groupClusters.size) {
          if (store.groupClusters.has(cid)) {
            res.size = (data.size || 2) * 1.7
            res.highlighted = true
            res.zIndex = 18
          } else {
            res.color = 'rgba(40, 50, 70, 0.08)'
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
            res.color = 'rgba(40, 50, 70, 0.10)'
          }
        }
      }

      // Cluster: al SELECCIONAR un bug, resaltar sus vecinos SEGÚN EL ÁRBOL
      // (dendrograma, distancia cofenética) — no según las aristas del grafo.
      if (
        store.viewMode === 'cluster' &&
        store.selectedBug &&
        !hoveredNode.value &&
        !store.searchQuery &&
        node !== String(store.selectedBug.bug_id)
      ) {
        if (store.treeNeighbors.has(Number(node))) {
          res.size = (data.size || 4) * 1.6
          res.highlighted = true
        } else {
          res.color = 'rgba(40, 50, 70, 0.18)'
          res.label = null
        }
      }

      // Resaltado cruzado: el bug seleccionado (en el árbol o aquí) siempre destaca
      if (store.selectedBug && node === String(store.selectedBug.bug_id)) {
        res.size = (data.size || 4) * 2.8
        res.highlighted = true
        res.color = '#ffffff'
        res.zIndex = 30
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
          res.color = '#6366f1' // High contrast theme color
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
    if (store.viewMode === 'cluster') renderer?.refresh()
  })
  renderer.on('leaveNode', () => {
    hoveredNode.value = null
    emit('hoverNode', null)
    if (store.viewMode === 'cluster') renderer?.refresh()
  })
  // Mantener las líneas sincronizadas con cada render (pan/zoom/refresh)
  renderer.on('afterRender', updateOverlay)
}

onMounted(() => {
  initSigma()
  // El canvas cambia de ancho al abrir el inspector / ocultar el árbol → reproyectar
  resizeObserver = new ResizeObserver(() => {
    renderer?.resize()
    renderer?.refresh()
  })
  if (container.value) resizeObserver.observe(container.value)
})
onUnmounted(() => {
  resizeObserver?.disconnect()
  resizeObserver = null
  renderer?.kill()
  renderer = null
})

watch(
  () => props.graph,
  () => initSigma(),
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
    if (bid != null && store.viewMode === 'cluster') focusOn(String(bid), 0.35)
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
</script>

<template>
  <div class="graph-wrap">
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
        <circle :r="n.r" :fill="n.color" :class="{ primary: n.primary }" />
        <text :x="n.r + 4" y="4" :class="{ primary: n.primary }">{{ n.label }}</text>
      </g>
    </svg>
  </div>
</template>

<style scoped>
.graph-wrap {
  position: relative;
  width: 100%;
  height: 100%;
}
.graph-canvas {
  width: 100%;
  height: 100%;
  background: #0d1117;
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
  stroke: #0d1117;
  stroke-width: 2;
}
.tree-links circle.primary {
  stroke: #fff;
  stroke-width: 2.5;
}
.tree-links text {
  fill: #cbd5e1;
  font: 11px Inter, system-ui, sans-serif;
  paint-order: stroke;
  stroke: #0d1117;
  stroke-width: 3px;
}
.tree-links text.primary {
  fill: #fff;
  font-weight: 700;
  font-size: 12px;
}
</style>
