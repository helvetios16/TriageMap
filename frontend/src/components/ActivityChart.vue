<script setup lang="ts">
import { ref, computed } from 'vue'
import { useGraphStore } from '@/stores/graph'

const store = useGraphStore()

// Actividad y crecimiento del cluster en el tiempo: líneas por mes (abiertos /
// comentarios / cierres) + área de crecimiento ACUMULADO. Hover/clic muestra los
// datos del mes en ese punto.
const W = 240
const H = 110
const PAD = { l: 6, r: 6, t: 8, b: 16 }
const innerW = W - PAD.l - PAD.r
const innerH = H - PAD.t - PAD.b

const series = [
  { key: 'opened', label: 'abiertos', color: '#818cf8' },
  { key: 'closed', label: 'cierres', color: '#34d399' },
  { key: 'comments', label: 'comentarios', color: '#60a5fa' },
] as const

const data = computed(() => store.activity)

const cumulative = computed(() => {
  const o = data.value?.opened ?? []
  let s = 0
  return o.map((v) => (s += v))
})
const total = computed(() => cumulative.value[cumulative.value.length - 1] ?? 0)

const maxMonth = computed(() => {
  const a = data.value
  if (!a) return 1
  return Math.max(1, ...a.opened, ...a.closed, ...a.comments)
})
const maxCum = computed(() => Math.max(1, total.value))

function x(i: number, n: number): number {
  return PAD.l + (n <= 1 ? innerW / 2 : (i / (n - 1)) * innerW)
}
function y(v: number, max: number): number {
  return PAD.t + innerH - (v / max) * innerH
}
function line(values: number[], max: number): string {
  const n = values.length
  if (!n) return ''
  return values
    .map((v, i) => `${i === 0 ? 'M' : 'L'}${x(i, n).toFixed(1)},${y(v, max).toFixed(1)}`)
    .join(' ')
}
const cumArea = computed(() => {
  const c = cumulative.value
  const n = c.length
  if (!n) return ''
  const top = c
    .map((v, i) => `${i === 0 ? 'M' : 'L'}${x(i, n).toFixed(1)},${y(v, maxCum.value).toFixed(1)}`)
    .join(' ')
  const base = (PAD.t + innerH).toFixed(1)
  return `${top} L${x(n - 1, n).toFixed(1)},${base} L${x(0, n).toFixed(1)},${base} Z`
})

const labels = computed(() => {
  const a = data.value
  if (!a || !a.months.length) return []
  return [a.months[0], a.months[a.months.length - 1]]
})

// ── Interacción (hover / clic) ────────────────────────────────────────────────
const svgEl = ref<SVGSVGElement>()
const hoverIdx = ref<number | null>(null)
const pinnedIdx = ref<number | null>(null)
const markerPx = ref(0)
const shownIdx = computed(() => hoverIdx.value ?? pinnedIdx.value)

function idxFromEvent(e: MouseEvent): number | null {
  const a = data.value
  if (!a || !a.months.length || !svgEl.value) return null
  const rect = svgEl.value.getBoundingClientRect()
  const n = a.months.length
  const vbx = ((e.clientX - rect.left) / rect.width) * W
  const frac = Math.min(1, Math.max(0, (vbx - PAD.l) / innerW))
  const i = Math.round(frac * (n - 1))
  const px = (x(i, n) / W) * rect.width
  markerPx.value = Math.min(Math.max(px, 52), rect.width - 52) // mantener el tooltip dentro
  return i
}
function onMove(e: MouseEvent) {
  hoverIdx.value = idxFromEvent(e)
}
function onLeave() {
  hoverIdx.value = null
}
function onClick(e: MouseEvent) {
  const i = idxFromEvent(e)
  pinnedIdx.value = pinnedIdx.value === i ? null : i
}
</script>

<template>
  <section class="act">
    <h4 class="act-h">Actividad y crecimiento</h4>
    <div v-if="data && data.months.length" class="act-body">
      <!-- Tooltip del punto activo -->
      <div v-if="shownIdx != null" class="tip" :style="{ left: markerPx + 'px' }">
        <strong>{{ data.months[shownIdx] }}</strong>
        <span><i style="background: #818cf8" />abiertos&nbsp;{{ data.opened[shownIdx] }}</span>
        <span><i style="background: #34d399" />cierres&nbsp;{{ data.closed[shownIdx] }}</span>
        <span><i style="background: #60a5fa" />coment.&nbsp;{{ data.comments[shownIdx] }}</span>
        <span><i class="acc" />acumulado&nbsp;{{ cumulative[shownIdx] }}</span>
      </div>

      <svg
        ref="svgEl"
        :viewBox="`0 0 ${W} ${H}`"
        width="100%"
        @mousemove="onMove"
        @mouseleave="onLeave"
        @click="onClick"
      >
        <line :x1="PAD.l" :y1="H - PAD.b" :x2="W - PAD.r" :y2="H - PAD.b" stroke="#21262d" />
        <!-- Crecimiento acumulado (área, escala propia) -->
        <path :d="cumArea" fill="rgba(129,140,248,0.13)" stroke="rgba(129,140,248,0.45)" stroke-width="1" />
        <!-- Series por mes -->
        <path
          v-for="s in series"
          :key="s.key"
          :d="line(data[s.key], maxMonth)"
          fill="none"
          :stroke="s.color"
          stroke-width="1.6"
          stroke-linejoin="round"
        />
        <!-- Guía + puntos del mes activo -->
        <template v-if="shownIdx != null">
          <line
            :x1="x(shownIdx, data.months.length)"
            :y1="PAD.t"
            :x2="x(shownIdx, data.months.length)"
            :y2="PAD.t + innerH"
            stroke="#4a5568"
            stroke-dasharray="2 2"
          />
          <circle :cx="x(shownIdx, data.months.length)" :cy="y(cumulative[shownIdx] ?? 0, maxCum)" r="2.2" fill="#a5b4fc" />
          <circle :cx="x(shownIdx, data.months.length)" :cy="y(data.opened[shownIdx] ?? 0, maxMonth)" r="2.2" fill="#818cf8" />
          <circle :cx="x(shownIdx, data.months.length)" :cy="y(data.closed[shownIdx] ?? 0, maxMonth)" r="2.2" fill="#34d399" />
          <circle :cx="x(shownIdx, data.months.length)" :cy="y(data.comments[shownIdx] ?? 0, maxMonth)" r="2.2" fill="#60a5fa" />
        </template>
        <text :x="PAD.l" :y="H - 4" font-size="8" fill="#6b7280">{{ labels[0] }}</text>
        <text :x="W - PAD.r" :y="H - 4" font-size="8" fill="#6b7280" text-anchor="end">{{ labels[1] }}</text>
      </svg>
      <div class="act-legend">
        <span class="cum"><span class="sw area" />acumulado · {{ total }} issues</span>
        <span v-for="s in series" :key="s.key"><span class="sw" :style="{ background: s.color }" />{{ s.label }}</span>
      </div>
    </div>
    <p v-else class="act-empty">Sin actividad temporal.</p>
  </section>
</template>

<style scoped>
.act {
  display: flex;
  flex-direction: column;
  font-family: Inter, system-ui, sans-serif;
}
.act-h {
  margin: 0 0 4px;
  font-size: 10px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.4px;
  color: var(--c-mut);
}
.act-body {
  position: relative;
  background: var(--c-bg2);
  border: 1px solid var(--c-line);
  border-radius: 8px;
  padding: 6px 8px;
}
.act-body svg {
  cursor: crosshair;
  display: block;
}
.tip {
  position: absolute;
  top: 4px;
  transform: translateX(-50%);
  z-index: 5;
  pointer-events: none;
  display: flex;
  flex-direction: column;
  gap: 1px;
  background: var(--c-panel);
  border: 1px solid var(--c-line2);
  border-radius: 6px;
  padding: 5px 7px;
  font-size: 9.5px;
  color: var(--c-tx2);
  white-space: nowrap;
  box-shadow: 0 4px 14px rgba(0, 0, 0, 0.5);
}
.tip strong {
  color: var(--c-tx);
  font-size: 10px;
  margin-bottom: 1px;
}
.tip span {
  display: flex;
  align-items: center;
  gap: 4px;
}
.tip i {
  width: 7px;
  height: 7px;
  border-radius: 2px;
  display: inline-block;
  flex-shrink: 0;
}
.tip i.acc {
  background: rgba(129, 140, 248, 0.55);
}
.act-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 10px;
  margin-top: 4px;
  font-size: 9.5px;
  color: var(--c-mut);
}
.act-legend span {
  display: flex;
  align-items: center;
  gap: 4px;
}
.act-legend .cum {
  color: #a5b4fc;
  font-weight: 600;
}
.sw {
  width: 9px;
  height: 3px;
  border-radius: 2px;
}
.sw.area {
  height: 8px;
  background: rgba(129, 140, 248, 0.45);
  border-radius: 2px;
}
.act-empty {
  margin: 0;
  font-size: 11px;
  color: var(--c-dim);
  font-style: italic;
}
</style>
