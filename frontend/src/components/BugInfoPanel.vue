<script setup lang="ts">
import { computed } from 'vue'
import type { BugNode } from '@/api'
import { useGraphStore } from '@/stores/graph'

const props = defineProps<{ bug: BugNode; showComments: boolean; embedded?: boolean }>()
const emit = defineEmits<{ close: []; toggleComments: [] }>()

const store = useGraphStore()

const statusClass: Record<string, string> = {
  OPEN: 'st-open',
  CLOSED: 'st-closed',
  REOPENED: 'st-open',
}
const typeClass: Record<string, string> = {
  defect: 'type-defect',
  enhancement: 'type-enhancement',
  task: 'type-task',
}

function formatDate(iso?: string | null): string | null {
  if (!iso) return null
  const d = new Date(iso)
  return isNaN(d.getTime())
    ? null
    : d.toLocaleDateString('es-ES', { day: '2-digit', month: 'short', year: 'numeric' })
}

// Etiquetas de GitHub: openj9 las separa por ';' (Mozilla por ','); soportamos ambos.
const keywords = computed(() =>
  props.bug.keywords
    ? props.bug.keywords
        .split(/[;,]/)
        .map((k) => k.trim())
        .filter(Boolean)
    : [],
)
// Las etiquetas comp:* indican el subsistema → se resaltan distinto
function isComp(kw: string): boolean {
  return kw.toLowerCase().startsWith('comp:')
}
const createdAt = computed(() => formatDate(props.bug.creation_time))

const maxWeight = computed(() => Math.max(...store.features.map((f) => f.weight), 0.0001))

// ── Señales de GitHub ────────────────────────────────────────────────────────
function initial(name?: string | null): string {
  return (name || '?').charAt(0).toUpperCase()
}
function roleLabel(role?: string | null): string | null {
  if (!role || role === 'NONE') return null
  const m: Record<string, string> = {
    MEMBER: 'miembro',
    OWNER: 'owner',
    COLLABORATOR: 'colaborador',
    CONTRIBUTOR: 'contribuidor',
  }
  return m[role] ?? role.toLowerCase()
}
function reasonLabel(reason?: string | null): string | null {
  if (!reason) return null
  const m: Record<string, string> = {
    completed: 'completado',
    not_planned: 'no planificado',
    reopened: 'reabierto',
    duplicate: 'duplicado',
  }
  return m[reason] ?? reason
}
// Tiempo de resolución: cambia de unidad según la magnitud (horas/días/meses/años),
// igual que se lee en el paper (p. ej. "1 435 días (3.9 años)").
function fmtDuration(days?: number | null): string | null {
  if (days == null) return null
  if (days < 1) return `${Math.max(1, Math.round(days * 24))} h`
  if (days < 60) return `${Math.round(days)} d`
  const months = days / 30.44
  if (months < 24) return `${months.toFixed(1)} meses`
  return `${(days / 365.25).toFixed(1)} años`
}
// Asignados: lista múltiple si la hay; si no, el asignado principal
const assigneeList = computed(() => {
  const a = props.bug.assignees ?? []
  if (a.length) return a
  return props.bug.assigned_to ? [props.bug.assigned_to] : []
})
</script>

<template>
  <div class="card" :class="{ embedded }">
    <!-- Header -->
    <div class="card-header">
      <div class="header-left">
        <span class="bug-id">Bug #{{ bug.bug_id }}</span>
        <span v-if="bug.type" class="badge" :class="typeClass[bug.type.toLowerCase()] ?? 'default'">
          {{ bug.type }}
        </span>
        <span v-if="createdAt" class="created">creado {{ createdAt }}</span>
        <span v-if="bug.reactions" class="reactions" title="reacciones al issue">♥ {{ bug.reactions }}</span>
      </div>
      <!-- Embebido en BugDetail: el cerrar y los comentarios ya viven en la barra
           de pestañas, así que ocultamos estos controles (evita la doble X). -->
      <div v-if="!embedded" class="header-actions">
        <button
          class="comments-btn"
          :class="{ active: showComments }"
          @click="emit('toggleComments')"
          title="Ver comentarios"
        >
          <svg
            width="11"
            height="11"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2.5"
            stroke-linecap="round"
            stroke-linejoin="round"
          >
            <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
          </svg>
          <span>{{ bug.comment_count ?? 0 }}</span>
        </button>
        <button class="close-btn" @click="emit('close')" title="Cerrar (Esc)">✕</button>
      </div>
    </div>

    <!-- Summary -->
    <h2 class="summary">{{ bug.summary }}</h2>

    <!-- Estado del issue (open/closed). Los campos de Bugzilla (prioridad,
         severidad, resolución) se retiraron: openj9 no los usa. -->
    <div class="status-strip">
      <div class="chip">
        <em>Estado</em>
        <span class="badge" :class="statusClass[(bug.status ?? '').toUpperCase()] ?? 'default'">
          {{ bug.status ?? '—' }}
        </span>
      </div>
      <div v-if="reasonLabel(bug.state_reason)" class="chip">
        <em>Motivo</em>
        <span class="badge default">{{ reasonLabel(bug.state_reason) }}</span>
      </div>
      <div v-if="fmtDuration(bug.ttr_days)" class="chip" title="Tiempo de resolución: de apertura a cierre">
        <em>Resuelto en</em>
        <span class="badge default">{{ fmtDuration(bug.ttr_days) }}</span>
      </div>
    </div>

    <!-- Descripción -->
    <section class="section">
      <h4 class="section-title">Descripción</h4>
      <div v-if="bug.description" class="description-block">
        <p class="description-text">{{ bug.description }}</p>
      </div>
      <p v-else class="no-desc">Sin descripción disponible</p>
    </section>

    <!-- Ubicación -->
    <section class="section">
      <h4 class="section-title">Ubicación</h4>
      <div class="meta-grid">
        <span class="label">Producto</span>
        <span class="value">{{ bug.product ?? '—' }}</span>

        <span class="label">Componente</span>
        <span class="value dim">{{ bug.component ?? '—' }}</span>

        <template v-if="bug.version">
          <span class="label">Versión</span>
          <span class="value">{{ bug.version }}</span>
        </template>

        <template v-if="bug.milestone">
          <span class="label">Milestone</span>
          <span class="value">{{ bug.milestone }}</span>
        </template>
      </div>
    </section>

    <!-- Personas (reportó · asignados · cerró) -->
    <section v-if="bug.creator || assigneeList.length || bug.closer" class="section">
      <h4 class="section-title">Personas</h4>
      <div class="people">
        <div v-if="bug.creator" class="person">
          <span class="avatar">{{ initial(bug.creator) }}</span>
          <span class="person-meta">
            <em>
              Reportó
              <span v-if="roleLabel(bug.author_assoc)" class="role-tag"
                >· {{ roleLabel(bug.author_assoc) }}</span
              >
            </em>
            <span class="person-name">{{ bug.creator }}</span>
          </span>
        </div>
        <div v-for="(a, i) in assigneeList" :key="a" class="person">
          <span class="avatar assigned">{{ initial(a) }}</span>
          <span class="person-meta">
            <em>{{ assigneeList.length > 1 ? `Asignado ${i + 1}` : 'Asignado' }}</em>
            <span class="person-name">{{ a }}</span>
          </span>
        </div>
        <div v-if="bug.closer" class="person">
          <span class="avatar closer">{{ initial(bug.closer) }}</span>
          <span class="person-meta">
            <em>Cerró</em>
            <span class="person-name">{{ bug.closer }}</span>
          </span>
        </div>
      </div>
    </section>

    <!-- Etiquetas (términos clave) -->
    <section v-if="keywords.length" class="section">
      <h4 class="section-title">
        Etiquetas <span class="kw-count">{{ keywords.length }}</span>
      </h4>
      <div class="keywords">
        <span
          v-for="kw in keywords"
          :key="kw"
          class="kw-pill"
          :class="{ active: store.hoveredKeyword === kw, comp: isComp(kw) }"
          :title="isComp(kw) ? 'Subsistema · resaltar bugs con esta etiqueta' : 'Resaltar bugs con esta etiqueta'"
          @mouseenter="store.hoveredKeyword = kw"
          @mouseleave="store.hoveredKeyword = null"
        >
          {{ kw }}
        </span>
      </div>
    </section>

    <!-- Vector de características (TF-IDF) -->
    <section v-if="store.features.length" class="section">
      <h4 class="section-title">Vector de características · TF-IDF</h4>
      <div class="feature-list">
        <div v-for="f in store.features" :key="f.term" class="feature-row">
          <span class="feature-term" :title="f.term">{{ f.term }}</span>
          <span class="feature-bar-track">
            <span class="feature-bar" :style="{ width: (f.weight / maxWeight) * 100 + '%' }" />
          </span>
          <span class="feature-weight">{{ f.weight.toFixed(2) }}</span>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.card {
  position: fixed;
  top: 64px;
  right: 16px;
  width: 340px;
  max-height: calc(55vh);
  background: var(--c-panel);
  border: 1px solid var(--c-line2);
  border-radius: 12px;
  box-shadow: 0 8px 40px rgba(0, 0, 0, 0.55);
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 16px;
  z-index: 50;
  font-family: Inter, system-ui, sans-serif;
}

/* Modo embebido: dentro del inspector central, sin posición fija */
.card.embedded {
  position: static;
  width: 100%;
  max-height: none;
  box-shadow: none;
  border: none;
  border-radius: 0;
  padding: 14px 16px 22px;
}

.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.header-left {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 8px;
}

.bug-id {
  font-size: 11px;
  color: #6366f1;
  font-weight: 700;
  letter-spacing: 0.5px;
}

.created {
  font-size: 11px;
  color: var(--c-dim);
}
.created::before {
  content: '·';
  margin-right: 6px;
  color: var(--c-dim2);
}

.reactions {
  font-size: 11px;
  color: #fb7185;
  font-weight: 600;
}
.reactions::before {
  content: '·';
  margin-right: 6px;
  color: var(--c-dim2);
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}

.comments-btn {
  display: flex;
  align-items: center;
  gap: 4px;
  background: var(--c-line);
  border: 1px solid var(--c-line2);
  color: var(--c-mut);
  font-size: 11px;
  font-weight: 600;
  cursor: pointer;
  padding: 3px 8px;
  border-radius: 999px;
  transition:
    background 0.15s,
    color 0.15s,
    border-color 0.15s;
  line-height: 1;
}
.comments-btn:hover,
.comments-btn.active {
  background: var(--c-hover);
  border-color: #6366f1;
  color: #6366f1;
}

.close-btn {
  background: none;
  border: none;
  color: var(--c-mut);
  font-size: 14px;
  cursor: pointer;
  padding: 3px 7px;
  border-radius: 4px;
  transition:
    background 0.15s,
    color 0.15s;
  line-height: 1;
  flex-shrink: 0;
}
.close-btn:hover {
  background: var(--c-line);
  color: var(--c-tx);
}

.summary {
  font-size: 15px;
  font-weight: 600;
  color: var(--c-tx);
  line-height: 1.45;
  margin: 0;
}

/* ── Estado del issue ─────────────────────────────────────────────────── */
.status-strip {
  display: flex;
  gap: 8px;
}

.chip {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 5px;
  background: var(--c-bg);
  border: 1px solid var(--c-line);
  border-radius: 8px;
  padding: 8px 10px;
}
.chip em {
  font-style: normal;
  font-size: 9px;
  font-weight: 700;
  color: var(--c-dim);
  text-transform: uppercase;
  letter-spacing: 0.5px;
}

/* ── Secciones con título ─────────────────────────────────────────────── */
.section {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.section-title {
  margin: 0;
  font-size: 10px;
  font-weight: 700;
  color: var(--c-mut);
  text-transform: uppercase;
  letter-spacing: 0.6px;
  padding-left: 8px;
  border-left: 2px solid #6366f1;
}

.description-block {
  background: var(--c-bg);
  border: 1px solid var(--c-line);
  border-radius: 8px;
  padding: 12px 14px;
  max-height: 230px;
  overflow-y: auto;
}

.description-text {
  font-size: 13px;
  color: var(--c-tx2);
  line-height: 1.7;
  white-space: pre-wrap;
  word-break: break-word;
  margin: 0;
}

.no-desc {
  font-size: 12px;
  color: var(--c-dim2);
  margin: 0;
  font-style: italic;
}

.divider {
  height: 1px;
  background: var(--c-line);
  flex-shrink: 0;
}

/* ── Personas ─────────────────────────────────────────────────────────── */
.people {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.person {
  display: flex;
  align-items: center;
  gap: 10px;
  background: var(--c-bg);
  border: 1px solid var(--c-line);
  border-radius: 8px;
  padding: 8px 10px;
}
.avatar {
  flex-shrink: 0;
  width: 28px;
  height: 28px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  font-size: 12px;
  font-weight: 700;
  color: #c7d2fe;
  background: rgba(99, 102, 241, 0.18);
  border: 1px solid rgba(99, 102, 241, 0.4);
}
.avatar.assigned {
  color: #99f6e4;
  background: rgba(43, 203, 186, 0.16);
  border-color: rgba(43, 203, 186, 0.4);
}
.avatar.closer {
  color: #c084fc;
  background: rgba(192, 132, 252, 0.16);
  border-color: rgba(192, 132, 252, 0.4);
}
.role-tag {
  color: #818cf8;
  font-weight: 600;
  text-transform: none;
  letter-spacing: 0;
}
.person-meta {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}
.person-meta em {
  font-style: normal;
  font-size: 9px;
  font-weight: 700;
  color: var(--c-dim);
  text-transform: uppercase;
  letter-spacing: 0.5px;
}
.person-name {
  font-size: 12px;
  color: var(--c-tx2);
  word-break: break-all;
  line-height: 1.3;
}

/* ── Fechas y actividad ───────────────────────────────────────────────── */
.stats-row {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 8px;
}
.stat {
  display: flex;
  flex-direction: column;
  gap: 4px;
  background: var(--c-bg);
  border: 1px solid var(--c-line);
  border-radius: 8px;
  padding: 8px 10px;
}
.stat em {
  font-style: normal;
  font-size: 9px;
  font-weight: 700;
  color: var(--c-dim);
  text-transform: uppercase;
  letter-spacing: 0.5px;
}
.stat-value {
  font-size: 12px;
  color: var(--c-tx);
  font-weight: 600;
}

.kw-count {
  font-size: 9px;
  font-weight: 700;
  color: var(--c-dim);
  background: var(--c-line);
  border-radius: 999px;
  padding: 1px 6px;
  margin-left: 4px;
}

.keywords {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}

.kw-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 11px;
  color: var(--c-tx2);
  background: var(--c-bg2);
  border: 1px solid var(--c-line2);
  border-radius: 999px;
  padding: 3px 9px 3px 8px;
  cursor: pointer;
  transition:
    background 0.15s,
    border-color 0.15s,
    color 0.15s;
}
.kw-pill::before {
  content: '';
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--c-mut);
  flex-shrink: 0;
}
/* Etiquetas de subsistema (comp:*) → punto índigo */
.kw-pill.comp::before {
  background: #818cf8;
}

.kw-pill:hover,
.kw-pill.active {
  color: #818cf8;
  background: rgba(99, 102, 241, 0.12);
  border-color: rgba(99, 102, 241, 0.5);
}
.kw-pill.active::before,
.kw-pill:hover::before {
  background: #818cf8;
}

.feature-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.feature-row {
  display: grid;
  grid-template-columns: 96px 1fr 30px;
  align-items: center;
  gap: 8px;
}

.feature-term {
  font-size: 11px;
  color: var(--c-tx2);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.feature-bar-track {
  height: 6px;
  background: var(--c-line);
  border-radius: 999px;
  overflow: hidden;
}

.feature-bar {
  display: block;
  height: 100%;
  background: linear-gradient(90deg, #6366f1, #818cf8);
  border-radius: 999px;
}

.feature-weight {
  font-size: 10px;
  color: #818cf8;
  font-weight: 700;
  text-align: right;
}

.meta-grid {
  display: grid;
  grid-template-columns: auto 1fr;
  gap: 8px 14px;
  align-items: center;
}

.label {
  font-size: 10px;
  color: var(--c-dim);
  text-transform: uppercase;
  letter-spacing: 0.5px;
  white-space: nowrap;
}

.value {
  font-size: 12px;
  color: var(--c-tx2);
}
.value.dim {
  color: var(--c-mut);
}
.value.small {
  font-size: 11px;
  word-break: break-all;
}

.badge {
  display: inline-block;
  padding: 2px 7px;
  border-radius: 999px;
  font-size: 10px;
  font-weight: 700;
}

/* Status (open/closed de GitHub) */
.st-open {
  background: #0d3320;
  color: #26de81;
}
.st-closed {
  background: #3a1442;
  color: #c084fc;
}

/* Type */
.type-defect {
  background: #3d1219;
  color: #fc5c65;
}
.type-enhancement {
  background: #0d1f3c;
  color: #58a6ff;
}
.type-task {
  background: #1e1035;
  color: #a78bfa;
}

.default {
  background: var(--c-line);
  color: var(--c-mut);
}
</style>
