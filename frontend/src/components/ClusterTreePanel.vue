<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { api, type TopicNode, type ClusterTerm } from '@/api'
import { clusterColor } from '@/utils/colors'
import { useGraphStore } from '@/stores/graph'

const emit = defineEmits<{ select: [clusterId: number] }>()
const store = useGraphStore()

const nodes = ref<TopicNode[]>([])
const scrollEl = ref<HTMLElement>()
const loading = ref(true)
const error = ref<string | null>(null)

// ── Layout ──────────────────────────────────────────────────────────────────
const ROW_H = 22
const PAD_L = 10
const PAD_R = 210
const WIDTH = 560
const TARGET_TERMINALS = 16

interface DNode extends TopicNode {
  children: number[]
}

const model = computed(() => {
  const byId = new Map<number, DNode>()
  for (const n of nodes.value) byId.set(n.id, { ...n, children: [] })
  let rootId = -1
  for (const n of nodes.value) {
    if (n.parent == null) rootId = n.id
    else byId.get(n.parent)?.children.push(n.id)
  }
  return { byId, rootId, rootHeight: byId.get(rootId)?.height ?? 1 }
})

const expanded = ref<Set<number>>(new Set())

function isInternal(id: number): boolean {
  return (model.value.byId.get(id)?.children.length ?? 0) > 0
}

// Corte inicial: expandir las fusiones más altas hasta ~TARGET_TERMINALS ramas.
function initialExpanded(): Set<number> {
  const { byId, rootId } = model.value
  if (rootId === -1) return new Set()
  const exp = new Set<number>()
  const terminals = new Set<number>([rootId])
  while (terminals.size < TARGET_TERMINALS) {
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

watch(nodes, () => (expanded.value = initialExpanded()))

function toggle(id: number) {
  const next = new Set(expanded.value)
  if (next.has(id)) {
    const stack = [id]
    while (stack.length) {
      const cur = stack.pop()!
      next.delete(cur)
      for (const c of model.value.byId.get(cur)?.children ?? []) stack.push(c)
    }
  } else next.add(id)
  expanded.value = next
}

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
  cluster_id: number | null
  label: string | null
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
  const out: RNode[] = []
  let slot = 0
  type Frame = { id: number; idx: number; childYs: number[] }
  const stack: Frame[] = [{ id: rootId, idx: 0, childYs: [] }]
  const pushY = (y: number) => {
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
      out.push({
        id: f.id,
        x: scaleX(node.height),
        y,
        terminal: true,
        leaf: node.children.length === 0,
        cluster_id: node.cluster_id,
        label: node.label,
        count: node.count,
      })
      stack.pop()
      pushY(y)
      continue
    }
    const nextChild = node.children[f.idx]
    if (nextChild !== undefined) {
      stack.push({ id: nextChild, idx: 0, childYs: [] })
      f.idx++
    } else {
      const y = f.childYs.reduce((a, b) => a + b, 0) / f.childYs.length
      yById.set(f.id, y)
      out.push({
        id: f.id, x: scaleX(node.height), y, terminal: false, leaf: false,
        cluster_id: null, label: null, count: node.count,
      })
      stack.pop()
      pushY(y)
    }
  }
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
  return { nodes: out, links, height: Math.max(slot * ROW_H, 1) }
})

function onNodeClick(n: RNode) {
  if (n.leaf && n.cluster_id != null) emit('select', n.cluster_id)
  else if (!n.leaf) toggle(n.id)
}

// ── Hover de una rama → grupo de clusters hijos + nube c-TF-IDF agregada ─────
const groupTerms = ref<ClusterTerm[]>([])
const groupCount = ref(0)
let hoverTimer: ReturnType<typeof setTimeout> | null = null
let leaveTimer: ReturnType<typeof setTimeout> | null = null
let groupReq = 0

function descendantClusters(nodeId: number): number[] {
  const out: number[] = []
  const stack = [nodeId]
  while (stack.length) {
    const n = model.value.byId.get(stack.pop()!)
    if (!n) continue
    if (n.children.length === 0) {
      if (n.cluster_id != null) out.push(n.cluster_id)
    } else for (const c of n.children) stack.push(c)
  }
  return out
}

function onNodeHover(n: RNode) {
  if (leaveTimer) {
    clearTimeout(leaveTimer)
    leaveTimer = null
  }
  const ids = n.leaf && n.cluster_id != null ? [n.cluster_id] : descendantClusters(n.id)
  if (!ids.length) return
  store.setGroup(ids)
  groupCount.value = ids.length
  if (hoverTimer) clearTimeout(hoverTimer)
  const req = ++groupReq
  hoverTimer = setTimeout(async () => {
    try {
      const t = await api.getAggregatedTerms(ids)
      if (req === groupReq) groupTerms.value = t
    } catch {
      if (req === groupReq) groupTerms.value = []
    }
  }, 90)
}

function onNodeLeave() {
  if (leaveTimer) clearTimeout(leaveTimer)
  leaveTimer = setTimeout(() => {
    store.clearGroup()
    groupTerms.value = []
    groupCount.value = 0
  }, 160)
}

const maxGroupWeight = computed(() => Math.max(1e-6, ...groupTerms.value.map((t) => t.weight)))
function gcSize(w: number): string {
  return (0.78 + 0.85 * (w / maxGroupWeight.value)).toFixed(2) + 'rem'
}

// ── Realce sincronizado con el mapa (primario + cercanos) ───────────────────
const clusterToNode = computed(() => {
  const m = new Map<number, number>()
  for (const n of nodes.value) if (n.cluster_id != null) m.set(n.cluster_id, n.id)
  return m
})

function expandAncestors(leafNodeId: number, set: Set<number>) {
  let cur = model.value.byId.get(leafNodeId)?.parent ?? null
  while (cur != null) {
    set.add(cur)
    cur = model.value.byId.get(cur)?.parent ?? null
  }
}

watch(
  () => store.primaryCluster,
  async (cid) => {
    if (cid == null) return
    const next = new Set(expanded.value)
    for (const c of [cid, ...store.highlightedClusters]) {
      const nid = clusterToNode.value.get(c)
      if (nid != null) expandAncestors(nid, next)
    }
    expanded.value = next
    await nextTick()
    scrollEl.value
      ?.querySelector(`[data-cluster="${cid}"]`)
      ?.scrollIntoView({ block: 'center', behavior: 'smooth' })
  },
)

onMounted(async () => {
  try {
    nodes.value = await api.getTopicTree()
  } catch {
    error.value = 'Árbol de clusters no disponible (¿build_topics_users.py corrido?).'
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div class="ctree">
    <div class="ctree-head">
      <span class="ctree-title">Árbol de clusters</span>
      <span class="ctree-sub">Ward sobre centroides · hojas = clusters</span>
    </div>
    <div v-if="loading" class="ctree-msg">Cargando…</div>
    <div v-else-if="error" class="ctree-msg err">{{ error }}</div>
    <div v-else ref="scrollEl" class="ctree-scroll">
      <svg
        :viewBox="`0 0 ${WIDTH} ${layout.height}`"
        :height="layout.height"
        width="100%"
        preserveAspectRatio="xMinYMin meet"
      >
        <path
          v-for="(l, i) in layout.links"
          :key="'l' + i"
          :d="`M${l.px},${l.py} C${(l.px + l.cx) / 2},${l.py} ${(l.px + l.cx) / 2},${l.cy} ${l.cx},${l.cy}`"
          class="link"
        />
        <g
          v-for="n in layout.nodes"
          :key="n.id"
          :data-cluster="n.cluster_id ?? undefined"
          :transform="`translate(${n.x},${n.y})`"
          :class="{
            leaf: n.leaf,
            collapsed: n.terminal && !n.leaf,
            primary: n.leaf && n.cluster_id === store.primaryCluster,
            near: n.leaf && n.cluster_id != null && store.highlightedClusters.has(n.cluster_id),
            group: n.leaf && n.cluster_id != null && store.groupClusters.has(n.cluster_id),
            dim:
              n.leaf &&
              store.primaryCluster != null &&
              n.cluster_id !== store.primaryCluster &&
              !(n.cluster_id != null && store.highlightedClusters.has(n.cluster_id)),
          }"
          @click="onNodeClick(n)"
          @mouseenter="onNodeHover(n)"
          @mouseleave="onNodeLeave()"
        >
          <template v-if="n.terminal && !n.leaf">
            <circle r="4" class="collapse-dot" />
            <text x="9" y="3.5" class="collapse-label">▸ {{ n.count }} bugs</text>
          </template>
          <template v-else-if="n.leaf">
            <circle r="4" :style="{ fill: clusterColor(n.cluster_id ?? 0) }" class="leaf-dot" />
            <text x="9" y="3.5" class="leaf-label">
              <tspan class="cid">#{{ n.cluster_id }}</tspan>
              {{ (n.label || '—') }} · {{ n.count }}
            </text>
          </template>
          <template v-else>
            <circle r="2" class="junction" />
          </template>
        </g>
      </svg>
    </div>

    <div v-if="groupTerms.length" class="group-cloud">
      <div class="gc-head">Nube del grupo · {{ groupCount }} clusters</div>
      <div class="gc-words">
        <span v-for="t in groupTerms" :key="t.word" class="gc-term" :style="{ fontSize: gcSize(t.weight) }">
          {{ t.word }}
        </span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.ctree { display: flex; flex-direction: column; height: 100%; background: var(--c-bg); }
.ctree-head { padding: 10px 14px; border-bottom: 1px solid var(--c-line); flex-shrink: 0; display: flex; flex-direction: column; gap: 2px; }
.ctree-title { font-size: 12px; font-weight: 600; color: var(--c-tx); }
.ctree-sub { font-size: 10px; color: var(--c-dim); }
.ctree-scroll { overflow: auto; flex: 1; padding: 8px 0; }
.ctree-msg { color: var(--c-mut); padding: 16px 14px; font-size: 12px; }
.ctree-msg.err { color: #ff9b9b; }
.link { fill: none; stroke: rgba(150, 165, 255, 0.4); stroke-width: 1.2; }
g { cursor: pointer; }
.collapse-dot { fill: var(--c-line2); stroke: #6366f1; stroke-width: 1.4; }
g.collapsed:hover .collapse-dot { fill: #6366f1; }
.collapse-label { fill: var(--c-mut); font-size: 10px; font-family: Inter, system-ui, sans-serif; }
g.collapsed:hover .collapse-label { fill: var(--c-tx2); }
.junction { fill: rgba(150, 160, 255, 0.5); }
.leaf-dot { stroke: var(--c-bg); stroke-width: 0.5; }
.leaf-label { fill: var(--c-tx2); font-size: 11px; font-family: Inter, system-ui, sans-serif; }
.leaf-label .cid { fill: var(--c-dim); }
g.leaf:hover .leaf-label { fill: #fff; }
g.leaf:hover .leaf-dot { stroke: #fff; stroke-width: 1; }
/* Realce sincronizado con el mapa */
g.primary .leaf-label { fill: #fff; font-weight: 700; }
g.primary .leaf-dot { stroke: #fff; stroke-width: 1.6; r: 5.5; }
g.near .leaf-label { fill: #c7d2fe; }
g.near .leaf-dot { stroke: #c7d2fe; stroke-width: 1; r: 4.5; }
g.dim .leaf-label { fill: #475063; }
g.dim .leaf-dot { opacity: 0.3; }
g.group .leaf-label { fill: #7fd1a0; }
g.group .leaf-dot { stroke: #7fd1a0; stroke-width: 1.2; opacity: 1; }
.group-cloud {
  flex-shrink: 0;
  border-top: 1px solid var(--c-line);
  padding: 9px 12px 11px;
  max-height: 33%;
  overflow: auto;
  background: #0b0e13;
}
.gc-head {
  font-size: 10px;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: #7fd1a0;
  margin-bottom: 6px;
}
.gc-words { display: flex; flex-wrap: wrap; gap: 4px 10px; align-items: baseline; }
.gc-term { color: #9ecbff; line-height: 1.35; }
</style>
