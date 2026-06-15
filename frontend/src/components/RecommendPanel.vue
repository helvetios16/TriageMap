<script setup lang="ts">
import { ref, computed } from 'vue'
import type { TriageRecommendation } from '@/api'

const props = defineProps<{ recommendation: TriageRecommendation | null; embedded?: boolean }>()
const emit = defineEmits<{ close: []; selectBug: [id: number] }>()

const expanded = ref<string | null>(null)

const candidates = computed(() => props.recommendation?.candidates ?? [])
const considered = computed(() => props.recommendation?.considered ?? 0)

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
    `Resolvió ${top.fixed_count} bug${top.fixed_count === 1 ? '' : 's'} similar${top.fixed_count === 1 ? '' : 'es'} ya marcados FIXED` +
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

  return { headline: `Recomiendo asignar este bug a ${topName}.`, reasons, confidence }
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
      resueltos (FIXED), ponderado por similitud y recencia.
    </p>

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
          :class="{ open: expanded === c.developer }"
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
            <span class="dev-name" :title="c.developer">{{ shortName(c.developer) }}</span>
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
      Sin bugs similares resueltos (FIXED) con responsable — no hay evidencia suficiente para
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
  background: #161b22;
  border: 1px solid #30363d;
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
  color: #e2e8f0;
}

.close-btn {
  background: none;
  border: none;
  color: #8b949e;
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
  background: #21262d;
  color: #e2e8f0;
}

.subtitle {
  margin: 0;
  font-size: 11px;
  color: #8b949e;
  line-height: 1.5;
}
.subtitle strong {
  color: #c9d1d9;
}

.divider {
  height: 1px;
  background: #21262d;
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
  background: #1c2030;
}
.dev-row.open {
  background: #1c2030;
}

.rank {
  font-size: 11px;
  color: #6b7280;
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
  color: #0d1117;
}

.dev-info {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.dev-name {
  font-size: 12px;
  color: #c9d1d9;
  font-weight: 500;
  text-align: left;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.dev-bar-track {
  height: 5px;
  background: #21262d;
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
  color: #8b949e;
  text-align: right;
}
.dev-score.top {
  color: #818cf8;
}

.chevron {
  font-size: 14px;
  color: #6b7280;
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
  color: #6b7280;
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
  background: #0d1117;
  border: 1px solid #21262d;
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
  background: #161b22;
}

.ev-id {
  font-size: 10px;
  color: #6366f1;
  font-weight: 700;
}
.ev-summary {
  font-size: 11px;
  color: #c9d1d9;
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
  color: #6b7280;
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
  color: #6b7280;
  text-transform: uppercase;
  letter-spacing: 0.5px;
  border: 1px solid #30363d;
  border-radius: 999px;
  padding: 1px 6px;
}
.llm-headline {
  margin: 0;
  font-size: 12px;
  color: #e2e8f0;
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
  color: #8b949e;
}
.llm-conf strong {
  color: #a5b4fc;
  text-transform: capitalize;
}
</style>
