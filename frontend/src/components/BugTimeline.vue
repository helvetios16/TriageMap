<script setup lang="ts">
import { ref, computed } from 'vue'
import { useGraphStore } from '@/stores/graph'
import type { TimelineEvent } from '@/api'

const store = useGraphStore()

// Las etiquetas (labeled/unlabeled) son secundarias y suelen ser muchas → ocultas
// por defecto; el ciclo de vida (apertura/asignación/cierre) es la historia.
const LIFECYCLE = new Set(['opened', 'assigned', 'unassigned', 'reopened', 'closed'])
const showLabels = ref(false)

const events = computed<TimelineEvent[]>(() =>
  showLabels.value ? store.timeline : store.timeline.filter((e) => LIFECYCLE.has(e.kind)),
)

const hasLabels = computed(() => store.timeline.some((e) => e.kind === 'labeled' || e.kind === 'unlabeled'))

// Resumen: quién abrió, cuántas (re)asignaciones (= bug tossing), quién cerró, duración.
const summary = computed(() => {
  const tl = store.timeline
  const opened = tl.find((e) => e.kind === 'opened')
  const closed = [...tl].reverse().find((e) => e.kind === 'closed')
  const assignees = new Set(tl.filter((e) => e.kind === 'assigned' && e.subject).map((e) => e.subject))
  const reopened = tl.filter((e) => e.kind === 'reopened').length
  let days: number | null = null
  if (opened && closed) {
    const a = new Date(opened.ts).getTime()
    const b = new Date(closed.ts).getTime()
    if (!isNaN(a) && !isNaN(b)) days = Math.max(0, Math.round((b - a) / 86400000))
  }
  return {
    openedBy: opened?.actor ?? null,
    closedBy: closed?.actor ?? null,
    tossing: assignees.size, // nº de personas distintas a las que se asignó
    reopened,
    days,
  }
})

const KIND_LABEL: Record<string, string> = {
  opened: 'Abierto',
  assigned: 'Asignado',
  unassigned: 'Desasignado',
  reopened: 'Reabierto',
  closed: 'Cerrado',
  labeled: 'Etiqueta +',
  unlabeled: 'Etiqueta −',
}

function meta(e: TimelineEvent): string {
  switch (e.kind) {
    case 'opened':
    case 'reopened':
      return e.actor ? `por ${e.actor}` : ''
    case 'assigned':
      return e.subject ? `→ ${e.subject}` + (e.actor ? ` · por ${e.actor}` : '') : ''
    case 'unassigned':
      return e.subject ? `${e.subject} (quitado${e.actor ? ` por ${e.actor}` : ''})` : ''
    case 'closed':
      return (e.actor ? `por ${e.actor}` : '') + (e.detail ? ` · ${e.detail.slice(0, 9)}` : '')
    case 'labeled':
    case 'unlabeled':
      return (e.detail ?? '') + (e.actor ? ` · ${e.actor}` : '')
    default:
      return ''
  }
}

function fmt(iso: string): string {
  const d = new Date(iso)
  return isNaN(d.getTime())
    ? ''
    : d.toLocaleDateString('es-ES', { day: '2-digit', month: 'short', year: 'numeric' })
}
</script>

<template>
  <section v-if="store.timeline.length" class="timeline">
    <div class="tl-head">
      <h4>Historia del issue</h4>
      <button
        v-if="hasLabels"
        class="tl-toggle"
        :class="{ on: showLabels }"
        @click="showLabels = !showLabels"
      >
        {{ showLabels ? '− etiquetas' : '+ etiquetas' }}
      </button>
    </div>

    <!-- Resumen: bug tossing + closer -->
    <div class="tl-summary">
      <span v-if="summary.openedBy" class="chip">abrió <b>{{ summary.openedBy }}</b></span>
      <span v-if="summary.tossing >= 2" class="chip toss">↻ {{ summary.tossing }} reasignaciones</span>
      <span v-else-if="summary.tossing === 1" class="chip">1 asignación</span>
      <span v-if="summary.reopened" class="chip warn">{{ summary.reopened }}× reabierto</span>
      <span v-if="summary.closedBy" class="chip close">cerró <b>{{ summary.closedBy }}</b></span>
      <span v-if="summary.days != null" class="chip">{{ summary.days }} días</span>
    </div>

    <ol class="tl-list">
      <li v-for="(e, i) in events" :key="i" class="tl-item" :class="`k-${e.kind}`">
        <span class="tl-dot" />
        <div class="tl-body">
          <div class="tl-row">
            <span class="tl-kind">{{ KIND_LABEL[e.kind] ?? e.kind }}</span>
            <span class="tl-date">{{ fmt(e.ts) }}</span>
          </div>
          <div v-if="meta(e)" class="tl-meta">{{ meta(e) }}</div>
        </div>
      </li>
    </ol>
  </section>
</template>

<style scoped>
.timeline {
  font-family: Inter, system-ui, sans-serif;
  border-top: 1px solid var(--c-line);
  padding-top: 14px;
}
.tl-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}
.tl-head h4 {
  margin: 0;
  font-size: 11px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.4px;
  color: var(--c-mut);
}
.tl-toggle {
  background: none;
  border: 1px solid var(--c-line2);
  color: var(--c-mut);
  font-size: 10px;
  cursor: pointer;
  padding: 2px 8px;
  border-radius: 999px;
}
.tl-toggle:hover { color: #a5b4fc; border-color: #6366f1; }
.tl-toggle.on { color: #c7ccff; border-color: #6366f1; }

.tl-summary {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  margin-bottom: 14px;
}
.chip {
  font-size: 11px;
  color: var(--c-tx2);
  background: var(--c-bg);
  border: 1px solid var(--c-line);
  border-radius: 999px;
  padding: 2px 9px;
}
.chip b { color: var(--c-tx); font-weight: 600; }
.chip.toss { color: #fbbf24; border-color: #5b4720; background: rgba(251, 191, 36, 0.08); }
.chip.warn { color: #fb923c; border-color: #5b3320; background: rgba(251, 146, 60, 0.08); }
.chip.close { color: #34d399; border-color: #1e4d3a; background: rgba(52, 211, 153, 0.08); }

.tl-list {
  list-style: none;
  margin: 0;
  padding: 0;
}
.tl-item {
  position: relative;
  display: flex;
  gap: 12px;
  padding: 0 0 14px 4px;
}
/* línea vertical que conecta los hitos */
.tl-item::before {
  content: '';
  position: absolute;
  left: 8px;
  top: 12px;
  bottom: -2px;
  width: 1.5px;
  background: var(--c-line);
}
.tl-item:last-child::before { display: none; }
.tl-dot {
  position: relative;
  z-index: 1;
  width: 9px;
  height: 9px;
  margin-top: 3px;
  border-radius: 50%;
  flex-shrink: 0;
  background: #4b5563;
  box-shadow: 0 0 0 3px var(--c-panel);
}
.k-opened .tl-dot { background: #60a5fa; }
.k-assigned .tl-dot { background: #818cf8; }
.k-unassigned .tl-dot { background: var(--c-dim); }
.k-reopened .tl-dot { background: #fb923c; }
.k-closed .tl-dot { background: #34d399; }
.k-labeled .tl-dot,
.k-unlabeled .tl-dot { background: #3a4250; width: 7px; height: 7px; }

.tl-body { flex: 1; min-width: 0; }
.tl-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}
.tl-kind { font-size: 12px; font-weight: 600; color: var(--c-tx); }
.k-labeled .tl-kind,
.k-unlabeled .tl-kind { font-weight: 500; color: var(--c-mut); }
.tl-date { font-size: 10px; color: var(--c-dim); flex-shrink: 0; }
.tl-meta {
  font-size: 11px;
  color: #9aa4b2;
  margin-top: 1px;
  word-break: break-word;
}
</style>
