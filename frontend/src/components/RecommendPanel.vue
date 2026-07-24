<script setup lang="ts">
import { ref, computed } from 'vue'
import type { TriageRecommendation } from '@/api'
import { useGraphStore } from '@/stores/graph'

const props = defineProps<{ recommendation: TriageRecommendation | null; embedded?: boolean }>()
const emit = defineEmits<{ close: []; selectBug: [id: number] }>()

const store = useGraphStore()
const expanded = ref<string | null>(null)

const candidates = computed(() => props.recommendation?.candidates ?? [])
const considered = computed(() => props.recommendation?.considered ?? 0)

// Realidad del bug: quién lo cerró (ground truth) y si está cerrado. Permite
// CONTRASTAR la recomendación con quien realmente lo resolvió.
// Contraste con el ground truth: el cerrador real llega APARTE del ranking s_d
// (campo actual_closer del endpoint), con su posición real y su capacidad en el
// tópico. No se inyecta en `candidates`, que es la recomendación pura.
const actualCloser = computed(() => props.recommendation?.actual_closer ?? null)
const closer = computed(() => actualCloser.value?.developer ?? store.selectedBug?.closer ?? null)
const isClosed = computed(() => (store.selectedBug?.status ?? '').toLowerCase() === 'closed')

function toggle(dev: string) {
  expanded.value = expanded.value === dev ? null : dev
}

// jdoe@mozilla.org → jdoe
function shortName(email: string): string {
  return email.split('@')[0] || email
}

// ISO → "mar 2024"
function fmtMonth(iso: string | null): string | null {
  if (!iso) return null
  const d = new Date(iso)
  if (isNaN(d.getTime())) return null
  return d.toLocaleDateString('es', { month: 'short', year: 'numeric' })
}

// Resumen "del LLM" — SIMULADO: se redacta localmente a partir del ranking real,
// sin llamar a ningún modelo. Convierte scores + evidencia en una narrativa auditable.
const llm = computed(() => {
  const cs = candidates.value
  const top = cs[0]
  if (!top) return null

  const second = cs[1]
  const topName = shortName(top.developer)
  const best = [...top.evidence].sort((a, b) => b.similarity - a.similarity)[0]
  const reasons: string[] = []

  reasons.push(
    `Resolvió ${top.fixed_count} bug${top.fixed_count === 1 ? '' : 's'} similar${top.fixed_count === 1 ? '' : 'es'} ya resueltos` +
      (best ? `, el más cercano #${best.bug_id} (similitud ${best.similarity.toFixed(2)})` : '') +
      '.',
  )

  if (second) {
    const gap = top.score - second.score
    const lead = gap >= 0.15 ? 'una ventaja clara' : 'una ventaja ajustada'
    reasons.push(
      `Su afinidad (${top.score.toFixed(2)}) supera a ${shortName(second.developer)} (${second.score.toFixed(2)}) — ${lead}.`,
    )
  }

  const when = best ? fmtMonth(best.last_change_time) : null
  if (when)
    reasons.push(`Actividad reciente sobre el tema: su último fix relacionado es de ${when}.`)

  const confidence = top.score >= 0.6 ? 'alta' : top.score >= 0.35 ? 'media' : 'baja'

  // Bug ya cerrado → no tiene sentido "asignar": enmarcamos como predicción del resolutor.
  const headline = isClosed.value
    ? `Para bugs así, ${topName} es quien más los ha resuelto.`
    : `Recomiendo asignar este bug a ${topName}.`

  return { headline, reasons, confidence }
})
</script>

<template>
  <div class="card" :class="{ embedded }">
    <!-- Header -->
    <div class="card-header">
      <div class="title">
        <svg
          width="13"
          height="13"
          viewBox="0 0 24 24"
          fill="none"
          stroke="#818cf8"
          stroke-width="2.2"
          stroke-linecap="round"
          stroke-linejoin="round"
        >
          <path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" />
          <circle cx="9" cy="7" r="4" />
          <path d="M22 21v-2a4 4 0 0 0-3-3.87" />
          <path d="M16 3.13a4 4 0 0 1 0 7.75" />
        </svg>
        <h3>Desarrolladores recomendados</h3>
      </div>
      <button class="close-btn" @click="emit('close')" title="Cerrar (Esc)">✕</button>
    </div>

    <p class="subtitle">
      Triaje explicable · ranking a partir de <strong>{{ considered }}</strong> bugs similares ya
      resueltos, ponderado por similitud y recencia.
    </p>

    <!-- Realidad del bug: quién lo cerró, contrastado con la recomendación -->
    <div v-if="actualCloser" class="closer-banner" :class="{ match: actualCloser.rank === 1 }">
      <span class="cb-who">
        <span class="cb-dot" /> Lo cerró <strong>{{ shortName(actualCloser.developer) }}</strong>
      </span>
      <span v-if="actualCloser.rank === 1" class="cb-tag ok">✓ es el recomendado #1</span>
      <span v-else-if="actualCloser.rank" class="cb-tag">
        está en el ranking · #{{ actualCloser.rank }}
      </span>
      <span v-else class="cb-tag warn">
        no salió por incidencias similares · cierra el
        {{ Math.round(actualCloser.cluster_share * 100) }}% del tópico
      </span>
    </div>

    <!-- Resumen del LLM (simulado) -->
    <div v-if="llm" class="llm">
      <div class="llm-head">
        <span class="llm-badge">✦ Resumen del LLM</span>
        <span class="llm-sim" title="Salida simulada — no se llamó a ningún modelo">simulado</span>
      </div>
      <p class="llm-headline">{{ llm.headline }}</p>
      <ul class="llm-reasons">
        <li v-for="(r, i) in llm.reasons" :key="i">{{ r }}</li>
      </ul>
      <p class="llm-conf">
        Confianza estimada: <strong>{{ llm.confidence }}</strong>
      </p>
    </div>

    <div class="divider" />

    <!-- Ranking -->
    <div v-if="candidates.length" class="ranking">
      <div v-for="(c, i) in candidates" :key="c.developer" class="dev-block">
        <button
          class="dev-row"
          :class="{ open: expanded === c.developer, 'is-closer': c.developer === closer }"
          @click="toggle(c.developer)"
        >
          <span class="rank">{{ i + 1 }}</span>
          <span
            class="dev-avatar"
            :style="{ background: `hsl(${(c.developer.length * 47) % 360}, 60%, 55%)` }"
          >
            {{ shortName(c.developer).charAt(0).toUpperCase() }}
          </span>
          <span class="dev-info">
            <span class="dev-name-row">
              <span class="dev-name" :title="c.developer">{{ shortName(c.developer) }}</span>
              <span v-if="c.developer === closer" class="closed-chip">✓ cerró este</span>
            </span>
            <span class="dev-bar-track">
              <span
                class="dev-bar"
                :class="{ top: i === 0 }"
                :style="{ width: c.score * 100 + '%' }"
              />
            </span>
          </span>
          <span class="dev-score" :class="{ top: i === 0 }">{{ c.score.toFixed(2) }}</span>
          <span class="chevron" :class="{ open: expanded === c.developer }">›</span>
        </button>

        <!-- Evidencia: el "por qué" -->
        <Transition name="evidence">
          <div v-if="expanded === c.developer" class="evidence">
            <p class="evidence-label">
              Por qué · {{ c.fixed_count }} bug{{ c.fixed_count === 1 ? '' : 's' }} similar{{
                c.fixed_count === 1 ? '' : 'es'
              }}
              que resolvió:
            </p>
            <button
              v-for="e in c.evidence"
              :key="e.bug_id"
              class="evidence-item"
              @click="emit('selectBug', e.bug_id)"
              :title="e.summary"
            >
              <span class="ev-id">#{{ e.bug_id }}</span>
              <span class="ev-summary">{{ e.summary }}</span>
              <span class="ev-sim">{{ e.similarity.toFixed(2) }}</span>
            </button>
          </div>
        </Transition>
      </div>
    </div>

    <div v-else class="empty">
      Sin bugs similares resueltos con responsable — no hay evidencia suficiente para
      recomendar.
    </div>
  </div>
</template>

<style scoped>
.card {
  position: fixed;
  top: 64px;
  left: 16px;
  width: 340px;
  max-height: calc(100vh - 116px);
  background: var(--c-panel);
  border: 1px solid var(--c-line2);
  border-radius: 12px;
  box-shadow: 0 8px 40px rgba(0, 0, 0, 0.55);
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 16px;
  z-index: 45;
  font-family: Inter, system-ui, sans-serif;
}

/* Modo embebido: dentro del inspector central */
.card.embedded {
  position: static;
  width: 100%;
  max-height: none;
  box-shadow: none;
  border: none;
  border-radius: 0;
  padding: 0;
}
.card.embedded .close-btn {
  display: none;
}

.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.title {
  display: flex;
  align-items: center;
  gap: 7px;
}
.title h3 {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--c-tx);
}

.close-btn {
  background: none;
  border: none;
  color: var(--c-mut);
  font-size: 14px;
  cursor: pointer;
  padding: 3px 7px;
  border-radius: 4px;
  line-height: 1;
  transition:
    background 0.15s,
    color 0.15s;
}
.close-btn:hover {
  background: var(--c-line);
  color: var(--c-tx);
}

.subtitle {
  margin: 0;
  font-size: 11px;
  color: var(--c-mut);
  line-height: 1.5;
}
.subtitle strong {
  color: var(--c-tx2);
}

.divider {
  height: 1px;
  background: var(--c-line);
}

/* Banner del closer real, contrastado con la recomendación */
.closer-banner {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 10px;
  background: var(--c-bg);
  border: 1px solid var(--c-line2);
  border-left: 3px solid #c084fc;
  border-radius: 8px;
  padding: 7px 10px;
}
.closer-banner.match {
  border-left-color: #34d399;
}
.cb-who {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--c-tx2);
}
.cb-who strong {
  color: var(--c-tx);
}
.cb-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #c084fc;
}
.closer-banner.match .cb-dot {
  background: #34d399;
}
.cb-tag {
  font-size: 10px;
  font-weight: 700;
  color: var(--c-mut);
  background: var(--c-panel);
  border: 1px solid var(--c-line2);
  border-radius: 999px;
  padding: 1px 7px;
}
.cb-tag.ok {
  color: #34d399;
  border-color: #1e4d3a;
}
.cb-tag.warn {
  color: #fbbf24;
  border-color: #5b4720;
}

.dev-name-row {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}
.closed-chip {
  font-size: 8.5px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.3px;
  color: #c084fc;
  background: rgba(192, 132, 252, 0.12);
  border: 1px solid rgba(192, 132, 252, 0.3);
  border-radius: 999px;
  padding: 1px 6px;
  white-space: nowrap;
  flex-shrink: 0;
}
.dev-row.is-closer {
  background: rgba(192, 132, 252, 0.06);
}

.ranking {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.dev-row {
  display: grid;
  grid-template-columns: 16px 24px 1fr 30px 12px;
  align-items: center;
  gap: 8px;
  width: 100%;
  background: none;
  border: none;
  padding: 6px 4px;
  border-radius: 6px;
  cursor: pointer;
  transition: background 0.15s;
}
.dev-row:hover {
  background: var(--c-hover);
}
.dev-row.open {
  background: var(--c-hover);
}

.rank {
  font-size: 11px;
  color: var(--c-dim);
  font-weight: 700;
  text-align: center;
}

.dev-avatar {
  width: 24px;
  height: 24px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 11px;
  font-weight: 700;
  color: var(--c-bg);
}

.dev-info {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.dev-name {
  font-size: 12px;
  color: var(--c-tx2);
  font-weight: 500;
  text-align: left;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.dev-bar-track {
  height: 5px;
  background: var(--c-line);
  border-radius: 999px;
  overflow: hidden;
}
.dev-bar {
  display: block;
  height: 100%;
  background: #4b5563;
  border-radius: 999px;
  transition: width 0.3s ease;
}
.dev-bar.top {
  background: linear-gradient(90deg, #6366f1, #818cf8);
}

.dev-score {
  font-size: 11px;
  font-weight: 700;
  color: var(--c-mut);
  text-align: right;
}
.dev-score.top {
  color: #818cf8;
}

.chevron {
  font-size: 14px;
  color: var(--c-dim);
  transition: transform 0.2s;
  text-align: center;
}
.chevron.open {
  transform: rotate(90deg);
  color: #818cf8;
}

.evidence {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 6px 4px 10px 40px;
}

.evidence-label {
  margin: 0 0 4px;
  font-size: 10px;
  color: var(--c-dim);
  text-transform: uppercase;
  letter-spacing: 0.4px;
  font-weight: 700;
}

.evidence-item {
  display: grid;
  grid-template-columns: auto 1fr auto;
  align-items: center;
  gap: 8px;
  width: 100%;
  background: var(--c-bg);
  border: 1px solid var(--c-line);
  border-radius: 6px;
  padding: 5px 8px;
  cursor: pointer;
  text-align: left;
  transition:
    border-color 0.15s,
    background 0.15s;
}
.evidence-item:hover {
  border-color: #6366f1;
  background: var(--c-panel);
}

.ev-id {
  font-size: 10px;
  color: #6366f1;
  font-weight: 700;
}
.ev-summary {
  font-size: 11px;
  color: var(--c-tx2);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.ev-sim {
  font-size: 10px;
  color: #818cf8;
  font-weight: 700;
}

.empty {
  font-size: 12px;
  color: var(--c-dim);
  line-height: 1.6;
  font-style: italic;
}

.evidence-enter-active,
.evidence-leave-active {
  transition: opacity 0.18s ease;
}
.evidence-enter-from,
.evidence-leave-to {
  opacity: 0;
}

/* Resumen del LLM (simulado) */
.llm {
  border: 1px solid #2d3553;
  background: linear-gradient(180deg, rgba(99, 102, 241, 0.1), rgba(99, 102, 241, 0.03));
  border-radius: 10px;
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.llm-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.llm-badge {
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.4px;
  color: #a5b4fc;
  text-transform: uppercase;
}
.llm-sim {
  font-size: 9px;
  font-weight: 700;
  color: var(--c-dim);
  text-transform: uppercase;
  letter-spacing: 0.5px;
  border: 1px solid var(--c-line2);
  border-radius: 999px;
  padding: 1px 6px;
}
.llm-headline {
  margin: 0;
  font-size: 12px;
  color: var(--c-tx);
  font-weight: 600;
  line-height: 1.5;
}
.llm-reasons {
  margin: 2px 0 0;
  padding-left: 16px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.llm-reasons li {
  font-size: 11px;
  color: #b6c2cf;
  line-height: 1.5;
}
.llm-conf {
  margin: 2px 0 0;
  font-size: 10px;
  color: var(--c-mut);
}
.llm-conf strong {
  color: #a5b4fc;
  text-transform: capitalize;
}
</style>
