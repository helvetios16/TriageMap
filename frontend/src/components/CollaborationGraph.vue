<script setup lang="ts">
import { ref, computed, watch, onMounted, onUnmounted } from 'vue'
import Graph from 'graphology'
import forceAtlas2 from 'graphology-layout-forceatlas2'
import Sigma from 'sigma'
import { useGraphStore } from '@/stores/graph'
import { graphColors } from '@/utils/colors'
import { useTheme } from '@/composables/useTheme'
import type { CollabNode, CollabEdge } from '@/api'

const store = useGraphStore()
const { isLight } = useTheme()
const palette = computed(() => graphColors(isLight.value))
const container = ref<HTMLElement>()
let renderer: Sigma | null = null
let ro: ResizeObserver | null = null

const hover = ref<{ x: number; y: number; html: string } | null>(null)
// Las aristas se ocultan por defecto; solo se muestran las del nodo en hover o
// el dev seleccionado (red más limpia, exploración bajo demanda).
const hoveredNode = ref<string | null>(null)

function roleColor(role: string | null): string {
  if (role === 'MEMBER' || role === 'OWNER') return '#34d399'
  if (role === 'CONTRIBUTOR') return '#60a5fa'
  if (role === 'COLLABORATOR') return '#fbbf24'
  return '#8b949e'
}

function build(): Graph {
  const g = new Graph({ type: 'undirected', multi: false })
  const data = store.collaboration
  if (!data) return g
  const maxAct = Math.max(1, ...data.nodes.map((n) => n.activity))
  const N = data.nodes.length
  data.nodes.forEach((n: CollabNode, i) => {
    const ang = (i / Math.max(1, N)) * Math.PI * 2
    g.addNode(n.login, {
      x: Math.cos(ang) + (i % 3) * 0.01,
      y: Math.sin(ang) + (i % 2) * 0.01,
      size: 3 + (n.activity / maxAct) * 13,
      color: roleColor(n.role),
      label: n.login,
      role: n.role,
      activity: n.activity,
      closed: n.closed,
    })
  })
  const maxW = Math.max(1, ...data.edges.map((e) => e.weight))
  data.edges.forEach((e: CollabEdge) => {
    if (g.hasNode(e.source) && g.hasNode(e.target) && !g.hasEdge(e.source, e.target)) {
      g.addEdge(e.source, e.target, { weight: e.weight, size: 0.4 + (e.weight / maxW) * 3 })
    }
  })
  if (g.order > 2) {
    forceAtlas2.assign(g, { iterations: 220, settings: { gravity: 1.4, scalingRatio: 8, barnesHutOptimize: true } })
  }
  return g
}

function init() {
  if (!container.value) return
  if (container.value.offsetWidth === 0 || container.value.offsetHeight === 0) return
  renderer?.kill()
  const g = build()
  renderer = new Sigma(g, container.value, {
    minCameraRatio: 0.08,
    maxCameraRatio: 12,
    labelFont: 'Inter, sans-serif',
    labelSize: 11,
    labelColor: { color: palette.value.label },
    labelRenderedSizeThreshold: 9,
    defaultEdgeColor: palette.value.edge,
    nodeReducer: (node, data) => {
      const res = { ...data }
      const focus = hoveredNode.value ?? store.selectedDev
      if (focus) {
        if (node === focus) {
          res.size = (data.size || 4) * 1.4
          res.highlighted = true
          res.zIndex = 10
        } else if (!g.areNeighbors(node, focus)) {
          res.color = palette.value.dim(0.25)
          res.label = ''
        }
      }
      return res
    },
    edgeReducer: (edge, data) => {
      const res = { ...data }
      const focus = hoveredNode.value ?? store.selectedDev
      // Sin foco: red sin aristas. Con foco: solo las aristas de ese nodo.
      if (!focus || !g.extremities(edge).includes(focus)) {
        res.hidden = true
      } else {
        res.color = palette.value.edgeHi
        res.zIndex = 1
      }
      return res
    },
  })
  renderer.on('clickNode', ({ node }) => store.selectDev(node === store.selectedDev ? null : node))
  renderer.on('clickStage', () => store.selectDev(null))
  renderer.on('enterNode', ({ node }) => {
    hoveredNode.value = node // revela las aristas de este nodo
    renderer?.refresh()
    const a = g.getNodeAttributes(node)
    const role = a.role ? ` · ${a.role.toLowerCase()}` : ''
    hover.value = {
      x: 0,
      y: 0,
      html: `<b>${node}</b>${role}<br>${a.activity} issues · cerró ${a.closed}`,
    }
  })
  renderer.on('leaveNode', () => {
    hoveredNode.value = null
    renderer?.refresh()
    hover.value = null
  })
  renderer.on('enterEdge', ({ edge }) => {
    const [a, b] = g.extremities(edge)
    const w = g.getEdgeAttribute(edge, 'weight')
    hover.value = { x: 0, y: 0, html: `<b>${a}</b> ↔ <b>${b}</b><br>${w} issues en común` }
  })
  renderer.on('leaveEdge', () => (hover.value = null))
  renderer.getMouseCaptor().on('mousemovebody', (e: { x: number; y: number }) => {
    if (hover.value) hover.value = { ...hover.value, x: e.x, y: e.y }
  })
}

onMounted(() => {
  ro = new ResizeObserver(() => {
    if (!renderer) init()
    else {
      renderer.resize()
      renderer.refresh()
    }
  })
  if (container.value) ro.observe(container.value)
  init()
})
onUnmounted(() => {
  ro?.disconnect()
  renderer?.kill()
  renderer = null
})

watch(() => store.collaboration, () => init())
watch(() => store.selectedDev, () => renderer?.refresh())
// Cambio de tema: actualizar ajustes globales de Sigma y refrescar reducers.
watch(isLight, () => {
  if (!renderer) return
  renderer.setSetting('labelColor', { color: palette.value.label })
  renderer.setSetting('defaultEdgeColor', palette.value.edge)
  renderer.refresh()
})
</script>

<template>
  <div class="collab">
    <div v-if="store.collabLoading" class="overlay">Cargando red de colaboración…</div>
    <div ref="container" class="canvas" />
    <div
      v-if="hover"
      class="tip"
      :style="{ left: hover.x + 14 + 'px', top: hover.y + 14 + 'px' }"
      v-html="hover.html"
    />
    <div class="leg">
      <span><i style="background:#34d399" />miembro</span>
      <span><i style="background:#60a5fa" />contribuidor</span>
      <span><i style="background:#8b949e" />externo</span>
      <span class="hint">tamaño = actividad · hover/clic en un dev para ver sus conexiones</span>
    </div>
  </div>
</template>

<style scoped>
.collab {
  position: relative;
  width: 100%;
  height: 100%;
  overflow: hidden;
}
.canvas {
  width: 100%;
  height: 100%;
  background: var(--c-canvas);
}
.overlay {
  position: absolute;
  inset: 0;
  display: grid;
  place-items: center;
  color: var(--c-mut);
  font-size: 13px;
  z-index: 5;
}
.tip {
  position: absolute;
  z-index: 6;
  pointer-events: none;
  background: var(--c-panel);
  border: 1px solid var(--c-line2);
  border-radius: 7px;
  padding: 6px 9px;
  font-size: 11px;
  color: var(--c-tx2);
  box-shadow: 0 6px 20px rgba(0, 0, 0, 0.5);
  max-width: 220px;
}
.tip :deep(b) {
  color: #818cf8;
}
.leg {
  position: absolute;
  bottom: 8px;
  left: 10px;
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  font-size: 10px;
  color: var(--c-mut);
  pointer-events: none;
}
.leg span {
  display: flex;
  align-items: center;
  gap: 5px;
}
.leg i {
  width: 9px;
  height: 9px;
  border-radius: 50%;
  display: inline-block;
}
.leg .hint {
  color: var(--c-dim2);
}
</style>
