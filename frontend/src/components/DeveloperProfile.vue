<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { api, type UserProfile, type TopicNode } from '@/api'
import { clusterColor } from '@/utils/colors'

const emit = defineEmits<{ close: []; selectCluster: [id: number] }>()

const devs = ref<UserProfile[]>([])
const labels = ref<Record<number, string>>({}) // cluster_id → etiqueta c-TF-IDF
const loading = ref(true)
const error = ref<string | null>(null)
const query = ref('')
const expanded = ref<string | null>(null)

// jdoe@mozilla.org → jdoe
function shortName(email: string): string {
  return email.split('@')[0] || email
}

// Etiqueta legible del tópico (cae a "Cluster #N" si no hay c-TF-IDF)
function topicLabel(clusterId: string): string {
  const id = Number(clusterId)
  return labels.value[id] || `Cluster #${id}`
}

// top_topics / top_components son fracciones normalizadas: las ordenamos desc
function entries(rec: Record<string, number>): [string, number][] {
  return Object.entries(rec).sort((a, b) => b[1] - a[1])
}

// "comp:vm" → "vm" (los componentes vienen con prefijo en el dataset)
function compName(c: string): string {
  return c.replace(/^comp:/, '')
}

const filtered = computed(() => {
  const q = query.value.trim().toLowerCase()
  if (!q) return devs.value
  return devs.value.filter((d) => d.user.toLowerCase().includes(q))
})

function toggle(user: string) {
  expanded.value = expanded.value === user ? null : user
}

function openCluster(clusterId: string) {
  emit('selectCluster', Number(clusterId))
}

onMounted(async () => {
  try {
    const [profiles, tree] = await Promise.allSettled([api.getDevelopers(50), api.getTopicTree()])
    if (profiles.status !== 'fulfilled') throw new Error('perfiles')
    devs.value = profiles.value
    if (tree.status === 'fulfilled') {
      const map: Record<number, string> = {}
      tree.value.forEach((n: TopicNode) => {
        if (n.cluster_id != null && n.label) map[n.cluster_id] = n.label
      })
      labels.value = map
    }
  } catch {
    error.value = 'No hay perfiles de capacidad para este dataset (tabla user_profiles ausente).'
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div class="dev-panel">
    <!-- Header -->
    <div class="panel-header">
      <div class="title">
        <svg
          width="14"
          height="14"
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
        <h3>Perfiles de desarrollador</h3>
      </div>
      <button class="close-btn" @click="emit('close')" title="Cerrar">✕</button>
    </div>

    <p class="subtitle">
      Capacidad por <strong>fusión tardía</strong>: de qué tópicos y subsistemas es experto cada
      contribuidor, según los bugs que ha resuelto. Ranking por nº de resoluciones.
    </p>

    <div class="search-box">
      <input v-model="query" type="text" placeholder="Buscar desarrollador…" class="search-input" />
      <button v-if="query" class="clear" @click="query = ''">✕</button>
    </div>

    <div v-if="loading" class="state"><span class="spinner" /> Cargando perfiles…</div>
    <div v-else-if="error" class="state err">{{ error }}</div>
    <div v-else-if="!filtered.length" class="state">Sin desarrolladores que coincidan.</div>

    <!-- Lista de perfiles -->
    <div v-else class="list">
      <div v-for="(d, i) in filtered" :key="d.user" class="dev-block">
        <button class="dev-row" :class="{ open: expanded === d.user }" @click="toggle(d.user)">
          <span class="rank">{{ i + 1 }}</span>
          <span
            class="avatar"
            :style="{ background: `hsl(${(d.user.length * 47) % 360}, 60%, 55%)` }"
          >
            {{ shortName(d.user).charAt(0).toUpperCase() }}
          </span>
          <span class="info">
            <span class="name" :title="d.user">{{ shortName(d.user) }}</span>
            <span class="caps">
              <span
                v-for="[cid] in entries(d.top_topics).slice(0, 3)"
                :key="cid"
                class="cap-dot"
                :style="{ background: clusterColor(Number(cid)) }"
                :title="topicLabel(cid)"
              />
              <span class="caps-label">{{ entries(d.top_topics).length }} tópicos · {{ entries(d.top_components).length }} subsistemas</span>
            </span>
          </span>
          <span class="resolved" title="bugs resueltos">{{ d.n_resolved }}</span>
          <span class="chevron" :class="{ open: expanded === d.user }">›</span>
        </button>

        <!-- Detalle del perfil: capacidad temática + de subsistema -->
        <Transition name="exp">
          <div v-if="expanded === d.user" class="detail">
            <div class="cap-section">
              <p class="cap-head">Tópicos que domina</p>
              <button
                v-for="[cid, w] in entries(d.top_topics)"
                :key="cid"
                class="bar-row clickable"
                @click="openCluster(cid)"
                :title="`Abrir ${topicLabel(cid)}`"
              >
                <span class="bar-dot" :style="{ background: clusterColor(Number(cid)) }" />
                <span class="bar-label">{{ topicLabel(cid) }}</span>
                <span class="bar-track">
                  <span class="bar-fill" :style="{ width: w * 100 + '%', background: clusterColor(Number(cid)) }" />
                </span>
                <span class="bar-pct">{{ Math.round(w * 100) }}%</span>
              </button>
            </div>

            <div class="cap-section">
              <p class="cap-head">Subsistemas / componentes</p>
              <div
                v-for="[comp, w] in entries(d.top_components)"
                :key="comp"
                class="bar-row"
              >
                <span class="bar-label comp">{{ compName(comp) }}</span>
                <span class="bar-track">
                  <span class="bar-fill comp" :style="{ width: w * 100 + '%' }" />
                </span>
                <span class="bar-pct">{{ Math.round(w * 100) }}%</span>
              </div>
            </div>
          </div>
        </Transition>
      </div>
    </div>
  </div>
</template>

<style scoped>
.dev-panel {
  display: flex;
  flex-direction: column;
  height: 100%;
  background: var(--c-bg2);
  font-family: Inter, system-ui, sans-serif;
  padding: 14px 14px 0;
  gap: 10px;
  overflow: hidden;
}

.panel-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-shrink: 0;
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
  transition: background 0.15s, color 0.15s;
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
  flex-shrink: 0;
}
.subtitle strong {
  color: var(--c-tx2);
}

.search-box {
  position: relative;
  display: flex;
  align-items: center;
  flex-shrink: 0;
}
.search-input {
  width: 100%;
  height: 28px;
  background: var(--c-bg);
  border: 1px solid var(--c-line2);
  border-radius: 6px;
  padding: 0 26px 0 10px;
  font-size: 12px;
  color: var(--c-tx2);
}
.search-input:focus {
  outline: none;
  border-color: #6366f1;
  box-shadow: 0 0 0 2px rgba(99, 102, 241, 0.25);
  background: var(--c-panel);
}
.clear {
  position: absolute;
  right: 8px;
  background: none;
  border: none;
  color: var(--c-mut);
  cursor: pointer;
  font-size: 10px;
}

.state {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--c-dim);
  padding: 16px 4px;
  line-height: 1.5;
}
.state.err {
  color: #fbbf24;
  font-style: italic;
}
.spinner {
  width: 12px;
  height: 12px;
  border: 2px solid #6366f1;
  border-top-color: transparent;
  border-radius: 50%;
  animation: spin 0.7s linear infinite;
}
@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

.list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding-bottom: 14px;
}

.dev-row {
  display: grid;
  grid-template-columns: 16px 28px 1fr auto 12px;
  align-items: center;
  gap: 9px;
  width: 100%;
  background: none;
  border: none;
  padding: 7px 4px;
  border-radius: 6px;
  cursor: pointer;
  transition: background 0.15s;
}
.dev-row:hover,
.dev-row.open {
  background: var(--c-hover);
}
.rank {
  font-size: 11px;
  color: var(--c-dim);
  font-weight: 700;
  text-align: center;
}
.avatar {
  width: 28px;
  height: 28px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  font-weight: 700;
  color: var(--c-bg);
}
.info {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
  text-align: left;
}
.name {
  font-size: 12.5px;
  color: var(--c-tx);
  font-weight: 600;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.caps {
  display: flex;
  align-items: center;
  gap: 5px;
}
.cap-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  flex-shrink: 0;
}
.caps-label {
  font-size: 10px;
  color: var(--c-dim);
  white-space: nowrap;
}
.resolved {
  font-size: 11px;
  font-weight: 700;
  color: #818cf8;
  background: rgba(99, 102, 241, 0.12);
  border: 1px solid rgba(99, 102, 241, 0.25);
  border-radius: 999px;
  padding: 1px 8px;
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

.detail {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 4px 4px 12px 40px;
}
.cap-section {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.cap-head {
  margin: 0 0 2px;
  font-size: 9px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.4px;
  color: var(--c-dim);
}

.bar-row {
  display: grid;
  grid-template-columns: auto 1fr 34px;
  align-items: center;
  gap: 8px;
  width: 100%;
  background: none;
  border: none;
  padding: 3px 4px;
  border-radius: 5px;
  text-align: left;
}
.bar-row.clickable {
  cursor: pointer;
  grid-template-columns: 8px auto 1fr 34px;
  transition: background 0.15s;
}
.bar-row.clickable:hover {
  background: var(--c-hover);
}
.bar-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
}
.bar-label {
  font-size: 11px;
  color: var(--c-tx2);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 130px;
}
.bar-label.comp {
  color: #b6c2cf;
}
.bar-track {
  height: 6px;
  background: var(--c-line);
  border-radius: 999px;
  overflow: hidden;
}
.bar-fill {
  display: block;
  height: 100%;
  border-radius: 999px;
  transition: width 0.3s ease;
}
.bar-fill.comp {
  background: linear-gradient(90deg, #475569, #64748b);
}
.bar-pct {
  font-size: 10px;
  font-weight: 700;
  color: var(--c-mut);
  text-align: right;
}

.exp-enter-active,
.exp-leave-active {
  transition: opacity 0.18s ease;
}
.exp-enter-from,
.exp-leave-to {
  opacity: 0;
}
</style>
