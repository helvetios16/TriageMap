<script setup lang="ts">
import { ref, onMounted, onUnmounted, watch } from 'vue'
import type Graph from 'graphology'
import Sigma from 'sigma'
import { useGraphStore } from '@/stores/graph'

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
watch(
  () => store.selectedBug?.bug_id,
  () => {
    renderer?.refresh()
  },
)
</script>

<template>
  <div ref="container" class="graph-canvas" />
</template>

<style scoped>
.graph-canvas {
  width: 100%;
  height: 100%;
  background: #0d1117;
}
</style>
