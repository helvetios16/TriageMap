<script setup lang="ts">
import { computed, ref, watch, nextTick } from 'vue'
import type { Dendrogram } from '@/api'
import { useGraphStore } from '@/stores/graph'

const store = useGraphStore()

const props = defineProps<{
  tree: Dendrogram
  clusterId: number | null
}>()

// ── Layout constants ────────────────────────────────────────────────────────
const ROW_H = 21
const PAD_L = 10 // izquierda (raíz)
const PAD_R = 170 // derecha (hojas + etiquetas)
const WIDTH = 640 // viewBox width; el SVG escala al ancho del panel
const TARGET_TERMINALS = 28 // corte inicial del dendrograma (subclusters visibles)

interface DNode {
  id: number
  parent: number | null
  height: number
  count: number
  bug_id?: number
  summary?: string
  children: number[]
}

// ── Parse flat node list → adjacency ────────────────────────────────────────
const model = computed(() => {
  const byId = new Map<number, DNode>()
  for (const n of props.tree.nodes) {
    byId.set(n.id, { ...n, children: [] })
  }
  let rootId = -1
  for (const n of props.tree.nodes) {
    if (n.parent == null) rootId = n.id
    else byId.get(n.parent)?.children.push(n.id)
  }
  const leafByBug = new Map<number, number>()
  for (const n of byId.values()) {
    if (n.children.length === 0 && n.bug_id != null) leafByBug.set(n.bug_id, n.id)
  }
  return { byId, rootId, leafByBug, rootHeight: byId.get(rootId)?.height ?? 1 }
})

// ── Expand/collapse state ───────────────────────────────────────────────────
const expanded = ref<Set<number>>(new Set())

function isInternal(id: number): boolean {
  return (model.value.byId.get(id)?.children.length ?? 0) > 0
}

// Corte inicial: expandir desde la raíz por altura (las fusiones más altas
// primero) hasta tener ~TARGET_TERMINALS terminales visibles.
function initialExpanded(): Set<number> {
  const { byId, rootId } = model.value
  const exp = new Set<number>()
  const terminals = new Set<number>([rootId])
  while (terminals.size < TARGET_TERMINALS) {
    // terminal interno con mayor altura, aún sin expandir
    let best = -1
    let bestH = -Infinity
    for (const id of terminals) {
      if (isInternal(id) && !exp.has(id)) {
        const h = byId.get(id)!.height
        if (h > bestH) {
          bestH = h
          best = id
        }
      }
    }
    if (best === -1) break
    exp.add(best)
    terminals.delete(best)
    for (const c of byId.get(best)!.children) terminals.add(c)
  }
  return exp
}

watch(
  () => props.tree,
  () => {
    expanded.value = initialExpanded()
  },
  { immediate: true },
)

function toggle(id: number) {
  const next = new Set(expanded.value)
  if (next.has(id)) {
    // colapsar: quitar el nodo y todos sus descendientes del set
    const stack = [id]
    while (stack.length) {
      const cur = stack.pop()!
      next.delete(cur)
      for (const c of model.value.byId.get(cur)?.children ?? []) stack.push(c)
    }
  } else {
    next.add(id)
  }
  expanded.value = next
}

// ── Layout (iterative, stack-safe) ──────────────────────────────────────────
const scaleX = (h: number) => {
  const rh = model.value.rootHeight || 1
  return PAD_L + (1 - h / rh) * (WIDTH - PAD_L - PAD_R)
}

interface RNode {
  id: number
  x: number
  y: number
  terminal: boolean
  leaf: boolean
  bug_id?: number
  summary?: string
  count: number
}
interface RLink {
  px: number
  py: number
  cx: number
  cy: number
}

const layout = computed(() => {
  const { byId, rootId } = model.value
  if (rootId === -1) return { nodes: [] as RNode[], links: [] as RLink[], height: 0 }

  const yById = new Map<number, number>()
  const nodes: RNode[] = []
  let slot = 0

  type Frame = { id: number; idx: number; childYs: number[] }
  const stack: Frame[] = [{ id: rootId, idx: 0, childYs: [] }]

  const pushParentY = (y: number) => {
    const top = stack[stack.length - 1]
    if (top) top.childYs.push(y)
  }

  while (stack.length) {
    const f = stack[stack.length - 1]!
    const node = byId.get(f.id)!
    const open = expanded.value.has(f.id) && node.children.length > 0

    if (!open) {
      const y = slot * ROW_H + ROW_H / 2
      slot++
      yById.set(f.id, y)
      nodes.push({
        id: f.id,
        x: scaleX(node.height),
        y,
        terminal: true,
        leaf: node.children.length === 0,
        bug_id: node.bug_id,
        summary: node.summary,
        count: node.count,
      })
      stack.pop()
      pushParentY(y)
      continue
    }

    const nextChild = node.children[f.idx]
    if (nextChild !== undefined) {
      stack.push({ id: nextChild, idx: 0, childYs: [] })
      f.idx++
    } else {
      const y = f.childYs.reduce((a, b) => a + b, 0) / f.childYs.length
      yById.set(f.id, y)
      nodes.push({
        id: f.id,
        x: scaleX(node.height),
        y,
        terminal: false,
        leaf: false,
        count: node.count,
      })
      stack.pop()
      pushParentY(y)
    }
  }

  // Links: cada nodo interno expandido → sus hijos visibles
  const links: RLink[] = []
  for (const id of expanded.value) {
    const node = byId.get(id)
    if (!node) continue
    const py = yById.get(id)
    if (py == null) continue
    const px = scaleX(node.height)
    for (const cid of node.children) {
      const cy = yById.get(cid)
      if (cy == null) continue
      links.push({ px, py, cx: scaleX(byId.get(cid)!.height), cy })
    }
  }

  return { nodes, links, height: Math.max(slot * ROW_H, 1) }
})

// ── Selection linking ───────────────────────────────────────────────────────
const selectedBugId = computed(() => store.selectedBug?.bug_id ?? null)

const scrollEl = ref<HTMLElement>()

// Al seleccionar un bug (en el grafo, el árbol o la evidencia): expandir el árbol
// hasta su hoja y hacer scroll para que sea visible.
watch(selectedBugId, async (bid) => {
  if (bid == null) return
  const leafId = model.value.leafByBug.get(bid)
  if (leafId == null) return
  const next = new Set(expanded.value)
  let cur = model.value.byId.get(leafId)?.parent ?? null
  let changed = false
  while (cur != null) {
    if (!next.has(cur)) {
      next.add(cur)
      changed = true
    }
    cur = model.value.byId.get(cur)?.parent ?? null
  }
  if (changed) expanded.value = next
  await nextTick()
  scrollEl.value?.querySelector('.selected')?.scrollIntoView({ block: 'center', behavior: 'smooth' })
})

// Color de hoja por SEVERIDAD del bug (más informativo que un color plano).
const SEV_COLORS: Record<string, string> = {
  S1: '#f87171', S2: '#fb923c', S3: '#fbbf24', S4: '#34d399',
  CRITICAL: '#f87171', MAJOR: '#fb923c', NORMAL: '#fbbf24', MINOR: '#34d399',
}
const SEV_FALLBACK = '#7c93ff'

const sevByBug = computed(() => {
  const m = new Map<number, string>()
  for (const n of store.clusterGraph?.nodes ?? []) {
    m.set(n.bug_id, (n.severity || '').toUpperCase())
  }
  return m
})

function leafColorFor(bug?: number): string {
  if (bug == null) return SEV_FALLBACK
  return SEV_COLORS[sevByBug.value.get(bug) ?? ''] ?? SEV_FALLBACK
}

const severityLegend = computed(() => {
  const present = new Set<string>()
  for (const s of sevByBug.value.values()) if (s in SEV_COLORS) present.add(s)
  return [...present].sort().map((s) => ({ sev: s, color: SEV_COLORS[s] }))
})

function onLeafClick(n: RNode) {
  if (n.leaf && n.bug_id != null) store.selectBug(n.bug_id)
}
</script>

<template>
  <div class="dendro">
    <div class="dendro-head">
      <span class="dendro-title">Clustering jerárquico</span>
      <span class="dendro-sub">{{ tree.n_leaves.toLocaleString() }} bugs · click para expandir</span>
      <div v-if="severityLegend.length" class="sev-legend">
        <span v-for="s in severityLegend" :key="s.sev" class="sev-item">
          <span class="sev-dot" :style="{ background: s.color }" />{{ s.sev }}
        </span>
      </div>
    </div>
    <div ref="scrollEl" class="dendro-scroll">
      <svg
        :viewBox="`0 0 ${WIDTH} ${layout.height}`"
        :height="layout.height"
        width="100%"
        preserveAspectRatio="xMinYMin meet"
      >
        <!-- links -->
        <path
          v-for="(l, i) in layout.links"
          :key="'l' + i"
          :d="`M${l.px},${l.py} C${(l.px + l.cx) / 2},${l.py} ${(l.px + l.cx) / 2},${l.cy} ${l.cx},${l.cy}`"
          class="link"
        />
        <!-- nodes -->
        <g
          v-for="n in layout.nodes"
          :key="n.id"
          :transform="`translate(${n.x},${n.y})`"
          :class="{
            leaf: n.leaf,
            collapsed: n.terminal && !n.leaf,
            selected: n.leaf && n.bug_id === selectedBugId,
          }"
          @click="n.terminal && !n.leaf ? toggle(n.id) : onLeafClick(n)"
        >
          <!-- collapsed internal node -->
          <template v-if="n.terminal && !n.leaf">
            <circle r="4" class="collapse-dot" />
            <text x="9" y="3.5" class="collapse-label">▸ {{ n.count }} bugs</text>
          </template>
          <!-- leaf (bug) -->
          <template v-else-if="n.leaf">
            <circle r="3.5" :style="{ fill: leafColorFor(n.bug_id) }" class="leaf-dot" />
            <text x="8" y="3.5" class="leaf-label">
              #{{ n.bug_id }} · {{ (n.summary || '').slice(0, 28) }}
            </text>
          </template>
          <!-- expanded internal junction -->
          <template v-else>
            <circle r="2" class="junction" @click.stop="toggle(n.id)" />
          </template>
        </g>
      </svg>
    </div>
  </div>
</template>

<style scoped>
.dendro {
  display: flex;
  flex-direction: column;
  height: 100%;
  background: var(--c-bg);
  border-right: 1px solid var(--c-line);
  min-width: 0;
}
.dendro-head {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 10px 14px;
  border-bottom: 1px solid var(--c-line);
  flex-shrink: 0;
}
.dendro-title {
  font-size: 12px;
  font-weight: 600;
  color: var(--c-tx);
}
.dendro-sub {
  font-size: 10px;
  color: var(--c-dim);
}
.dendro-scroll {
  overflow: auto;
  flex: 1;
  padding: 8px 0;
}
.sev-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 5px;
}
.sev-item {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 9px;
  color: var(--c-mut);
}
.sev-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
}
.link {
  fill: none;
  stroke: rgba(150, 165, 255, 0.4);
  stroke-width: 1.2;
}
g {
  cursor: pointer;
}
.collapse-dot {
  fill: var(--c-line2);
  stroke: #6366f1;
  stroke-width: 1.4;
}
g.collapsed:hover .collapse-dot {
  fill: #6366f1;
}
.collapse-label {
  fill: var(--c-mut);
  font-size: 10px;
  font-family: Inter, system-ui, sans-serif;
}
g.collapsed:hover .collapse-label {
  fill: var(--c-tx2);
}
.junction {
  fill: rgba(150, 160, 255, 0.5);
}
.leaf-dot {
  stroke: var(--c-bg);
  stroke-width: 0.5;
}
.leaf-label {
  fill: var(--c-mut);
  font-size: 10px;
  font-family: Inter, system-ui, sans-serif;
}
g.leaf:hover .leaf-label {
  fill: var(--c-tx);
}
g.selected .leaf-dot {
  r: 5.5;
  stroke: #fff;
  stroke-width: 1.2;
}
g.selected .leaf-label {
  fill: #fff;
  font-weight: 700;
}
</style>
