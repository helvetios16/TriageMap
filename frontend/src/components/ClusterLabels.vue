<script setup lang="ts">
import { computed } from 'vue'
import { useGraphStore } from '@/stores/graph'

const store = useGraphStore()

// Etiquetas de GitHub agregadas en el cluster: burbujas empaquetadas, tamaño =
// nº de bugs con esa etiqueta, color = tipo (comp:* índigo, resto verde).
// Hover → resalta esos bugs en el grafo (reusa store.hoveredKeyword).

function isComp(l: string): boolean {
  return l.toLowerCase().startsWith('comp:')
}
function shortLabel(l: string): string {
  const s = isComp(l) ? l.slice(5) : l // quita "comp:"
  return s.length > 11 ? s.slice(0, 10) + '…' : s
}

const labels = computed(() => {
  const nodes = store.clusterGraph?.nodes ?? []
  const counts = new Map<string, number>()
  for (const n of nodes) {
    const kws = (n.keywords || '')
      .split(/[;,]/)
      .map((k) => k.trim())
      .filter(Boolean)
    for (const k of kws) counts.set(k, (counts.get(k) ?? 0) + 1)
  }
  return [...counts.entries()]
    .map(([label, count]) => ({ label, count }))
    .sort((a, b) => b.count - a.count)
    .slice(0, 26)
})

// Empaquetado de círculos: espiral greedy desde el centro (determinista).
const packed = computed(() => {
  const items = labels.value
  if (!items.length) return { circles: [] as any[], vb: '0 0 100 100' }
  const max = items[0]!.count
  const sized = items.map((it) => ({ ...it, r: 10 + Math.sqrt(it.count / max) * 28 }))
  const placed: { label: string; count: number; r: number; x: number; y: number }[] = []
  for (const it of sized) {
    let x = 0
    let y = 0
    let a = 0
    let rad = 0
    for (let t = 0; t < 4000; t++) {
      x = rad * Math.cos(a)
      y = rad * Math.sin(a)
      if (!placed.some((p) => Math.hypot(p.x - x, p.y - y) < p.r + it.r + 2)) break
      a += 0.35
      rad += 0.45
    }
    placed.push({ ...it, x, y })
  }
  // Ajustar viewBox al extent real (+ padding)
  const pad = 6
  const minX = Math.min(...placed.map((c) => c.x - c.r)) - pad
  const minY = Math.min(...placed.map((c) => c.y - c.r)) - pad
  const maxX = Math.max(...placed.map((c) => c.x + c.r)) + pad
  const maxY = Math.max(...placed.map((c) => c.y + c.r)) + pad
  return { circles: placed, vb: `${minX} ${minY} ${maxX - minX} ${maxY - minY}` }
})
</script>

<template>
  <div class="cl">
    <svg v-if="packed.circles.length" :viewBox="packed.vb" width="100%" class="cl-svg">
      <g
        v-for="c in packed.circles"
        :key="c.label"
        :transform="`translate(${c.x},${c.y})`"
        class="bub"
        :class="{ comp: isComp(c.label), on: store.hoveredKeyword === c.label }"
        @mouseenter="store.hoveredKeyword = c.label"
        @mouseleave="store.hoveredKeyword = null"
      >
        <title>{{ c.label }} · {{ c.count }} bug{{ c.count === 1 ? '' : 's' }}</title>
        <circle :r="c.r" />
        <text v-if="c.r >= 15" text-anchor="middle" dy="0.32em" :font-size="Math.max(7, c.r * 0.34)">
          {{ shortLabel(c.label) }}
        </text>
      </g>
    </svg>
    <p v-else class="cl-empty">Este cluster no tiene etiquetas.</p>
    <div v-if="packed.circles.length" class="cl-leg">
      <span><i class="comp" /> subsistema (comp:*)</span>
      <span><i /> otras · tamaño = nº de bugs</span>
    </div>
  </div>
</template>

<style scoped>
.cl {
  display: flex;
  flex-direction: column;
  min-height: 0;
  height: 100%;
  font-family: Inter, system-ui, sans-serif;
}
.cl-svg {
  flex: 1;
  min-height: 0;
  display: block;
}
.bub circle {
  fill: rgba(52, 211, 153, 0.16);
  stroke: rgba(52, 211, 153, 0.55);
  stroke-width: 1;
  transition:
    fill 0.15s,
    stroke 0.15s;
}
.bub.comp circle {
  fill: rgba(129, 140, 248, 0.16);
  stroke: rgba(129, 140, 248, 0.6);
}
.bub text {
  fill: var(--c-tx2);
  pointer-events: none;
  font-weight: 600;
}
.bub {
  cursor: pointer;
}
.bub:hover circle,
.bub.on circle {
  fill: rgba(52, 211, 153, 0.34);
  stroke: #34d399;
}
.bub.comp:hover circle,
.bub.comp.on circle {
  fill: rgba(129, 140, 248, 0.34);
  stroke: #818cf8;
}
.cl-empty {
  margin: 0;
  font-size: 12px;
  color: var(--c-dim);
  font-style: italic;
}
.cl-leg {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 12px;
  margin-top: 4px;
  font-size: 9.5px;
  color: var(--c-mut);
}
.cl-leg span {
  display: flex;
  align-items: center;
  gap: 5px;
}
.cl-leg i {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: rgba(52, 211, 153, 0.6);
  display: inline-block;
}
.cl-leg i.comp {
  background: rgba(129, 140, 248, 0.7);
}
</style>
