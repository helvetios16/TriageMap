<script setup lang="ts">
import { ref, computed, watch, onMounted, onUnmounted } from 'vue'
import Graph from 'graphology'
import forceAtlas2 from 'graphology-layout-forceatlas2'
import Sigma from 'sigma'
import { EdgeArrowProgram } from 'sigma/rendering'
import { createNodeBorderProgram } from '@sigma/node-border'
import { useGraphStore } from '@/stores/graph'
import { graphColors } from '@/utils/colors'
import { blobPath, hexToRgba } from '@/utils/blobs'
import { useTheme } from '@/composables/useTheme'
import type { CollabNode, CollabEdge, CollabHandoff } from '@/api'

// Color de las aristas de REASIGNACIÓN (asignatario nominal != cerrador real,
// PI3): mismo ámbar que usa BugTimeline.vue para el chip "toss", para que el
// código de color sea consistente en toda la app.
const HANDOFF_COLOR = '#fbbf24'

const store = useGraphStore()
const { isLight } = useTheme()
const palette = computed(() => graphColors(isLight.value))
const container = ref<HTMLElement>()
let renderer: Sigma | null = null
let ro: ResizeObserver | null = null

// Halos de CONTENCIÓN por rol (mismo mecanismo que la Vista de cluster, pero
// agrupando por rol en vez de por subgrupo del dendrograma): reutiliza el color
// de rol ya establecido en la leyenda, solo que translúcido, para no introducir
// una segunda paleta que el usuario deba aprender.
interface Blob { path: string; color: string }
const containmentBlobs = ref<Blob[]>([])
const MIN_MEMBERS_FOR_CONTAINMENT = 3
type RoleGroup = 'member' | 'contributor' | 'collaborator' | 'external'
function roleGroup(role: string | null): RoleGroup {
  if (role === 'MEMBER' || role === 'OWNER') return 'member'
  if (role === 'CONTRIBUTOR') return 'contributor'
  if (role === 'COLLABORATOR') return 'collaborator'
  return 'external'
}
const ROLE_GROUP_REPR: Record<RoleGroup, string | null> = {
  member: 'MEMBER',
  contributor: 'CONTRIBUTOR',
  collaborator: 'COLLABORATOR',
  external: null,
}

const hover = ref<{ x: number; y: number; html: string } | null>(null)
// Las aristas se ocultan por defecto; solo se muestran las del nodo en hover o
// el dev seleccionado (red más limpia, exploración bajo demanda).
const hoveredNode = ref<string | null>(null)

// Colores de rol según el tema: en claro se usan variantes más oscuras/saturadas,
// porque los tonos claros (ámbar, verde y gris) casi no contrastan con el canvas claro.
function roleColor(role: string | null): string {
  const light = isLight.value
  if (role === 'MEMBER' || role === 'OWNER') return light ? '#059669' : '#34d399'
  if (role === 'CONTRIBUTOR') return light ? '#2563eb' : '#60a5fa'
  if (role === 'COLLABORATOR') return light ? '#d97706' : '#fbbf24'
  return light ? '#64748b' : '#8b949e'
}

function build(): Graph {
  // 'mixed' porque conviven dos relaciones distintas: co-participación (no
  // dirigida, bajo demanda) y reasignación asignatario→cerrador (dirigida,
  // siempre visible). graphology exige el método explícito en grafos mixtos.
  const g = new Graph({ type: 'mixed', multi: false })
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
    if (g.hasNode(e.source) && g.hasNode(e.target) && !g.hasUndirectedEdge(e.source, e.target)) {
      g.addUndirectedEdge(e.source, e.target, { weight: e.weight, size: 0.4 + (e.weight / maxW) * 3 })
    }
  })
  ;(data.handoffs ?? []).forEach((h: CollabHandoff) => {
    if (!g.hasNode(h.assignee) || !g.hasNode(h.closer) || h.assignee === h.closer) return
    if (g.hasDirectedEdge(h.assignee, h.closer)) return
    g.addDirectedEdge(h.assignee, h.closer, {
      type: 'handoff',
      color: HANDOFF_COLOR,
      count: h.count,
      bugs: h.bugs,
      size: Math.min(1.4 + h.count * 0.8, 5),
      zIndex: 2,
    })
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

  function updateContainment() {
    const blobs: Blob[] = []
    if (renderer && g.order >= MIN_MEMBERS_FOR_CONTAINMENT) {
      const byGroup = new Map<RoleGroup, { x: number; y: number }[]>()
      g.forEachNode((node, attrs) => {
        const grp = roleGroup(attrs.role ?? null)
        const p = renderer!.graphToViewport({ x: attrs.x as number, y: attrs.y as number })
        if (!byGroup.has(grp)) byGroup.set(grp, [])
        byGroup.get(grp)!.push(p)
      })
      for (const [grp, pts] of byGroup) {
        const path = blobPath(pts, 22)
        if (path) blobs.push({ path, color: hexToRgba(roleColor(ROLE_GROUP_REPR[grp]), isLight.value ? 0.14 : 0.12) })
      }
    }
    containmentBlobs.value = blobs
  }

  renderer = new Sigma(g, container.value, {
    minCameraRatio: 0.08,
    maxCameraRatio: 12,
    labelFont: 'Inter, sans-serif',
    labelSize: 11,
    labelColor: { color: palette.value.label },
    labelRenderedSizeThreshold: 9,
    defaultEdgeColor: palette.value.edge,
    // Nodos con anillo de contraste para que sean perceptibles sobre el canvas.
    defaultNodeType: 'bordered',
    nodeProgramClasses: {
      bordered: createNodeBorderProgram({
        borders: [
          {
            size: { value: 1.4, mode: 'pixels' },
            color: { attribute: 'borderColor', defaultValue: palette.value.label },
          },
          { size: { fill: true }, color: { attribute: 'color' } },
        ],
      }),
    },
    // Aristas de reasignación: tipo 'handoff' con flecha (asignatario → cerrador),
    // distinto del tipo por defecto (línea simple, sin dirección) de co-participación.
    edgeProgramClasses: {
      handoff: EdgeArrowProgram,
    },
    nodeReducer: (node, data) => {
      const res = { ...data }
      // Recolor base según el tema en cada refresh (el color horneado en build() no
      // basta: al alternar tema se refresca sin reconstruir para no recolocar nodos).
      res.color = roleColor(data.role)
      res.borderColor = palette.value.label // anillo de contraste por defecto
      const focus = hoveredNode.value ?? store.selectedDev
      if (focus) {
        if (node === focus) {
          res.size = (data.size || 4) * 1.4
          res.highlighted = true
          res.zIndex = 10
        } else if (!g.areNeighbors(node, focus)) {
          res.color = palette.value.dim(0.25)
          res.borderColor = res.color // atenuado: borde = relleno, sin resaltar
          res.label = ''
        }
      }
      return res
    },
    edgeReducer: (edge, data) => {
      const res = { ...data }
      const focus = hoveredNode.value ?? store.selectedDev
      // Reasignación (PI3): siempre visible, es la señal rara y significativa,
      // no ruido a limpiar como la co-participación bajo demanda.
      if (data.type === 'handoff') {
        if (focus && g.extremities(edge).includes(focus)) {
          res.zIndex = 3
          res.size = (data.size || 1.4) * 1.6
        }
        return res
      }
      // Co-participación: sin foco, red sin aristas. Con foco, solo las de ese nodo.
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
    const attrs = g.getEdgeAttributes(edge)
    if (attrs.type === 'handoff') {
      const bugs = (attrs.bugs as number[]) ?? []
      const shown = bugs.slice(0, 4).map((id) => `#${id}`).join(', ')
      const more = bugs.length > 4 ? ` … (+${bugs.length - 4})` : ''
      hover.value = {
        x: 0,
        y: 0,
        html: `<b>${a}</b> asignado → cerró <b>${b}</b><br>${attrs.count} incidencia${attrs.count === 1 ? '' : 's'}: ${shown}${more}`,
      }
      return
    }
    const w = attrs.weight
    hover.value = { x: 0, y: 0, html: `<b>${a}</b> ↔ <b>${b}</b><br>${w} issues en común` }
  })
  renderer.on('leaveEdge', () => (hover.value = null))
  renderer.getMouseCaptor().on('mousemovebody', (e: { x: number; y: number }) => {
    if (hover.value) hover.value = { ...hover.value, x: e.x, y: e.y }
  })
  // Mantener los halos sincronizados con cada render (pan/zoom/refresh)
  renderer.on('afterRender', updateContainment)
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
    <svg v-if="containmentBlobs.length" class="containment-layer">
      <path v-for="(b, i) in containmentBlobs" :key="'blob' + i" :d="b.path" :fill="b.color" />
    </svg>
    <div ref="container" class="canvas" />
    <div
      v-if="hover"
      class="tip"
      :style="{ left: hover.x + 14 + 'px', top: hover.y + 14 + 'px' }"
      v-html="hover.html"
    />
    <div class="leg">
      <span><i :style="{ background: roleColor('MEMBER') }" />miembro</span>
      <span><i :style="{ background: roleColor('CONTRIBUTOR') }" />contribuidor</span>
      <span><i :style="{ background: roleColor(null) }" />externo</span>
      <span><i class="arrow" />asignado → cerró otro</span>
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
  /* El fondo vive acá, no en .canvas, para que la capa de contención (detrás
     del canvas de Sigma pero delante del fondo) se vea a través del canvas
     transparente. */
  background: var(--c-canvas);
}
.canvas {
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
  z-index: 2;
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
.leg i.arrow {
  width: 14px;
  height: 2px;
  border-radius: 0;
  background: v-bind(HANDOFF_COLOR);
  position: relative;
}
.leg i.arrow::after {
  content: '';
  position: absolute;
  right: -1px;
  top: -2px;
  border: 3px solid transparent;
  border-left-color: v-bind(HANDOFF_COLOR);
}
.leg .hint {
  color: var(--c-dim2);
}
</style>
