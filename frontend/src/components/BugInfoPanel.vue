<script setup lang="ts">
import { computed } from 'vue'
import type { BugNode } from '@/api'
import { useGraphStore } from '@/stores/graph'

const props = defineProps<{ bug: BugNode; showComments: boolean; embedded?: boolean }>()
const emit = defineEmits<{ close: []; toggleComments: [] }>()

const store = useGraphStore()

const priorityClass: Record<string, string> = {
  P1: 'p1',
  P2: 'p2',
  P3: 'p3',
  P4: 'p4',
  P5: 'p5',
}
const severityClass: Record<string, string> = {
  blocker: 'sev-blocker',
  critical: 'sev-critical',
  major: 'sev-major',
  normal: 'sev-normal',
  minor: 'sev-minor',
  trivial: 'sev-trivial',
}
const statusClass: Record<string, string> = {
  NEW: 'st-new',
  UNCONFIRMED: 'st-new',
  ASSIGNED: 'st-assigned',
  'IN PROGRESS': 'st-assigned',
  RESOLVED: 'st-resolved',
  VERIFIED: 'st-resolved',
  CLOSED: 'st-closed',
  REOPENED: 'st-new',
}
const resolutionClass: Record<string, string> = {
  FIXED: 'res-fixed',
  DUPLICATE: 'res-duplicate',
  WONTFIX: 'res-wontfix',
  WORKSFORME: 'res-wontfix',
  INVALID: 'res-invalid',
  INCOMPLETE: 'res-incomplete',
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

const keywords = computed(() =>
  props.bug.keywords
    ? props.bug.keywords
        .split(',')
        .map((k) => k.trim())
        .filter(Boolean)
    : [],
)
const createdAt = computed(() => formatDate(props.bug.creation_time))
const updatedAt = computed(() => formatDate(props.bug.last_change_time))

const maxWeight = computed(() => Math.max(...store.features.map((f) => f.weight), 0.0001))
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
      </div>
      <div class="header-actions">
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

    <!-- Description — most prominent section -->
    <div v-if="bug.description" class="description-block">
      <p class="description-text">{{ bug.description }}</p>
    </div>
    <p v-else class="no-desc">Sin descripción disponible</p>

    <div class="divider" />

    <!-- Keywords -->
    <div v-if="keywords.length" class="keywords">
      <span
        v-for="kw in keywords"
        :key="kw"
        class="kw-pill"
        :class="{ active: store.hoveredKeyword === kw }"
        @mouseenter="store.hoveredKeyword = kw"
        @mouseleave="store.hoveredKeyword = null"
      >
        {{ kw }}
      </span>
    </div>

    <!-- Vector de características (TF-IDF) -->
    <div v-if="store.features.length" class="features">
      <h4 class="features-title">Vector de características · TF-IDF</h4>
      <div class="feature-list">
        <div v-for="f in store.features" :key="f.term" class="feature-row">
          <span class="feature-term" :title="f.term">{{ f.term }}</span>
          <span class="feature-bar-track">
            <span class="feature-bar" :style="{ width: (f.weight / maxWeight) * 100 + '%' }" />
          </span>
          <span class="feature-weight">{{ f.weight.toFixed(2) }}</span>
        </div>
      </div>
    </div>

    <div v-if="store.features.length" class="divider" />

    <!-- Metadata grid -->
    <div class="meta-grid">
      <span class="label">Producto</span>
      <span class="value">{{ bug.product ?? '—' }}</span>

      <span class="label">Componente</span>
      <span class="value dim">{{ bug.component ?? '—' }}</span>

      <template v-if="bug.version">
        <span class="label">Versión</span>
        <span class="value">{{ bug.version }}</span>
      </template>

      <span class="label">Prioridad</span>
      <span class="value">
        <span class="badge" :class="priorityClass[bug.priority ?? ''] ?? 'default'">
          {{ bug.priority ?? '—' }}
        </span>
      </span>

      <span class="label">Severidad</span>
      <span class="value">
        <span class="badge" :class="severityClass[(bug.severity ?? '').toLowerCase()] ?? 'default'">
          {{ bug.severity ?? '—' }}
        </span>
      </span>

      <span class="label">Estado</span>
      <span class="value">
        <span class="badge" :class="statusClass[bug.status ?? ''] ?? 'default'">
          {{ bug.status ?? '—' }}
        </span>
      </span>

      <span class="label">Resolución</span>
      <span class="value">
        <span
          v-if="bug.resolution"
          class="badge"
          :class="resolutionClass[bug.resolution] ?? 'default'"
        >
          {{ bug.resolution }}
        </span>
        <span v-else class="value dim">—</span>
      </span>

      <template v-if="bug.creator">
        <span class="label">Creador</span>
        <span class="value dim small">{{ bug.creator }}</span>
      </template>

      <template v-if="bug.assigned_to">
        <span class="label">Asignado</span>
        <span class="value dim small">{{ bug.assigned_to }}</span>
      </template>

      <template v-if="createdAt">
        <span class="label">Creado</span>
        <span class="value">{{ createdAt }}</span>
      </template>

      <template v-if="updatedAt">
        <span class="label">Actualizado</span>
        <span class="value">{{ updatedAt }}</span>
      </template>

      <template v-if="bug.comment_count != null">
        <span class="label">Comentarios</span>
        <span class="value">{{ bug.comment_count }}</span>
      </template>
    </div>
  </div>
</template>

<style scoped>
.card {
  position: fixed;
  top: 64px;
  right: 16px;
  width: 340px;
  max-height: calc(55vh);
  background: #161b22;
  border: 1px solid #30363d;
  border-radius: 12px;
  box-shadow: 0 8px 40px rgba(0, 0, 0, 0.55);
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 12px;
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
  padding: 0;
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
  gap: 8px;
}

.bug-id {
  font-size: 11px;
  color: #6366f1;
  font-weight: 700;
  letter-spacing: 0.5px;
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
  background: #21262d;
  border: 1px solid #30363d;
  color: #8b949e;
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
  background: #1c1f35;
  border-color: #6366f1;
  color: #6366f1;
}

.close-btn {
  background: none;
  border: none;
  color: #8b949e;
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
  background: #21262d;
  color: #e2e8f0;
}

.summary {
  font-size: 13px;
  font-weight: 600;
  color: #e2e8f0;
  line-height: 1.5;
  margin: 0;
}

.description-block {
  background: #0d1117;
  border: 1px solid #21262d;
  border-radius: 8px;
  padding: 10px 12px;
  max-height: 130px;
  overflow-y: auto;
}

.description-text {
  font-size: 12px;
  color: #c9d1d9;
  line-height: 1.65;
  white-space: pre-wrap;
  word-break: break-word;
  margin: 0;
}

.no-desc {
  font-size: 12px;
  color: #4a5568;
  margin: 0;
  font-style: italic;
}

.divider {
  height: 1px;
  background: #21262d;
  flex-shrink: 0;
}

.keywords {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.kw-pill {
  font-size: 10px;
  color: #8b949e;
  background: #21262d;
  border: 1px solid #30363d;
  border-radius: 999px;
  padding: 2px 7px;
  cursor: pointer;
  transition: all 0.2s cubic-bezier(0.25, 0.8, 0.25, 1);
}

.kw-pill:hover,
.kw-pill.active {
  color: #6366f1;
  background: rgba(99, 102, 241, 0.12);
  border-color: rgba(99, 102, 241, 0.45);
  box-shadow: 0 0 8px rgba(99, 102, 241, 0.25);
  transform: scale(1.04);
}

.features {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.features-title {
  margin: 0;
  font-size: 9px;
  font-weight: 700;
  color: #8b949e;
  text-transform: uppercase;
  letter-spacing: 0.5px;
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
  color: #c9d1d9;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.feature-bar-track {
  height: 6px;
  background: #21262d;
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
  color: #6b7280;
  text-transform: uppercase;
  letter-spacing: 0.5px;
  white-space: nowrap;
}

.value {
  font-size: 12px;
  color: #c9d1d9;
}
.value.dim {
  color: #8b949e;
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

/* Priority */
.p1 {
  background: #3d1219;
  color: #fc5c65;
}
.p2 {
  background: #3d2010;
  color: #fd9644;
}
.p3 {
  background: #3d2e00;
  color: #fed330;
}
.p4 {
  background: #0d3320;
  color: #26de81;
}
.p5 {
  background: #0d2e30;
  color: #2bcbba;
}

/* Severity */
.sev-blocker {
  background: #3d1219;
  color: #fc5c65;
}
.sev-critical {
  background: #3d2010;
  color: #fd9644;
}
.sev-major {
  background: #3d2e00;
  color: #fed330;
}
.sev-normal {
  background: #0d1f3c;
  color: #58a6ff;
}
.sev-minor {
  background: #0d2e30;
  color: #2bcbba;
}
.sev-trivial {
  background: #1c2128;
  color: #6b7280;
}

/* Status */
.st-new {
  background: #3d2e00;
  color: #fed330;
}
.st-assigned {
  background: #0d1f3c;
  color: #58a6ff;
}
.st-resolved {
  background: #0d3320;
  color: #26de81;
}
.st-closed {
  background: #1c2128;
  color: #6b7280;
}

/* Resolution */
.res-fixed {
  background: #0d3320;
  color: #26de81;
}
.res-duplicate {
  background: #1e1035;
  color: #a78bfa;
}
.res-wontfix {
  background: #1c2128;
  color: #6b7280;
}
.res-invalid {
  background: #3d1219;
  color: #fc5c65;
}
.res-incomplete {
  background: #3d2e00;
  color: #fed330;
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
  background: #21262d;
  color: #8b949e;
}
</style>
