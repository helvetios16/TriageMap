<script setup lang="ts">
import type { BugNode, WordCount } from '@/api'
import WordCloud from './WordCloud.vue'

defineProps<{
  bug: BugNode
  wordcloud: WordCount[]
}>()

const emit = defineEmits<{
  close: []
}>()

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
</script>

<template>
  <aside class="sidebar">
    <button class="close-btn" @click="emit('close')" title="Cerrar (Esc)">✕</button>

    <div class="bug-id">Bug #{{ bug.bug_id }}</div>
    <h2 class="summary">{{ bug.summary }}</h2>

    <div class="meta-grid">
      <span class="label">Producto</span>
      <span class="value">{{ bug.product ?? '—' }}</span>

      <span class="label">Componente</span>
      <span class="value component-val">{{ bug.component ?? '—' }}</span>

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
        <span v-else class="value-muted">—</span>
      </span>
    </div>

    <div class="section-title">Nube de palabras <span class="hint">(comentarios)</span></div>
    <WordCloud :words="wordcloud" />
  </aside>
</template>

<style scoped>
.sidebar {
  position: relative;
  width: 360px;
  min-width: 360px;
  height: 100%;
  background: #161b22;
  border-left: 1px solid #21262d;
  padding: 24px 20px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.close-btn {
  position: absolute;
  top: 16px;
  right: 16px;
  background: none;
  border: none;
  color: #8b949e;
  font-size: 16px;
  cursor: pointer;
  padding: 4px 8px;
  border-radius: 4px;
  transition:
    background 0.15s,
    color 0.15s;
}
.close-btn:hover {
  background: #21262d;
  color: #e2e8f0;
}

.bug-id {
  font-size: 12px;
  color: #6366f1;
  font-weight: 600;
  letter-spacing: 0.5px;
}

.summary {
  font-size: 14px;
  font-weight: 600;
  color: #e2e8f0;
  line-height: 1.5;
  margin: 0;
}

.meta-grid {
  display: grid;
  grid-template-columns: auto 1fr;
  gap: 8px 16px;
  align-items: center;
}

.label {
  font-size: 11px;
  color: #8b949e;
  text-transform: uppercase;
  letter-spacing: 0.5px;
  white-space: nowrap;
}

.value {
  font-size: 13px;
  color: #c9d1d9;
}

.component-val {
  font-size: 12px;
  color: #8b949e;
}

.value-muted {
  font-size: 13px;
  color: #4a5568;
}

.badge {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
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

.default {
  background: #21262d;
  color: #8b949e;
}

.section-title {
  font-size: 12px;
  font-weight: 600;
  color: #8b949e;
  text-transform: uppercase;
  letter-spacing: 0.5px;
  padding-top: 8px;
  border-top: 1px solid #21262d;
}

.hint {
  font-weight: 400;
  text-transform: none;
  letter-spacing: 0;
}
</style>
