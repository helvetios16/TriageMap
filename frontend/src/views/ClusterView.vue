<script setup lang="ts">
import { ref, watch, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Graph from 'graphology'
import { useGraphStore } from '@/stores/graph'
import GraphCanvas from '@/components/GraphCanvas.vue'
import WordCloud from '@/components/WordCloud.vue'
import DendrogramTree from '@/components/DendrogramTree.vue'
import BugInspector from '@/components/BugInspector.vue'
import { priorityColor } from '@/utils/colors'

const store = useGraphStore()
const route = useRoute()
const router = useRouter()
const sigmaGraph = ref(new Graph({ type: 'undirected', multi: false }))
const dendroOpen = ref(true)

// Grafo del cluster: las coords (x,y) vienen del LAYOUT LOCAL force-directed del
// backend (spring sobre kNN MiniLM), que vive en el mismo espacio que el árbol →
// los bugs cercanos en el dendrograma quedan cercanos aquí. El linking se resalta
// contra el dendrograma vía store.selectedBug / treeNeighbors.
function buildBugGraph(): Graph {
  const g = new Graph({ type: 'undirected', multi: false })
  if (!store.clusterGraph) return g
  store.clusterGraph.nodes.forEach((n) => {
    g.addNode(String(n.bug_id), {
      x: n.x,
      y: n.y,
      size: 4,
      color: priorityColor(n.priority),
      label: '',
      keywords: n.keywords || '',
      summary: n.summary,
      product: n.product || '',
      component: n.component || '',
    })
  })
  return g
}

watch(
  () => store.clusterGraph,
  () => {
    sigmaGraph.value = buildBugGraph()
  },
)

// ── Routing ↔ estado ────────────────────────────────────────────────────────
async function syncFromRoute() {
  const id = Number(route.params.id)
  if (Number.isNaN(id)) return
  if (store.selectedClusterId !== id) {
    await store.loadCluster(id)
  }
  const bugId = route.params.bugId != null ? Number(route.params.bugId) : null
  if (bugId != null) {
    if (store.selectedBug?.bug_id !== bugId) await store.selectBug(bugId)
  } else if (store.selectedBug) {
    store.clearSelectedBug()
  }
}

watch(
  () => [route.params.id, route.params.bugId],
  () => syncFromRoute(),
  { immediate: true },
)

// Refleja en la URL cualquier selección (click en árbol, grafo o evidencia)
watch(
  () => store.selectedBug?.bug_id,
  (bid) => {
    const id = route.params.id
    if (id == null) return
    const target = bid != null ? `/cluster/${id}/bug/${bid}` : `/cluster/${id}`
    if (route.fullPath !== target) router.push(target)
  },
)

// ── Interacción ─────────────────────────────────────────────────────────────
function handleNodeClick(key: string) {
  store.selectBug(Number(key))
}

function closeBug() {
  store.clearSelectedBug()
}

function handleKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') {
    if (store.selectedBug) closeBug()
    else router.push('/')
  }
}

onMounted(() => window.addEventListener('keydown', handleKeydown))
onUnmounted(() => window.removeEventListener('keydown', handleKeydown))
</script>

<template>
  <div class="explorer">
    <header class="topbar">
      <div class="brand">
        <span class="brand-dot" />
        <span class="brand-name">Bug Explorer</span>
      </div>
      <span class="sep-v" />
      <div class="breadcrumb">
        <button class="crumb" @click="router.push('/')">Mapa semántico</button>
        <span class="sep">›</span>
        <span class="crumb crumb-current">Cluster {{ store.selectedClusterId }}</span>
      </div>

      <button
        v-if="store.dendrogram"
        class="crumb tree-toggle"
        @click="dendroOpen = !dendroOpen"
      >
        {{ dendroOpen ? '⮜ Ocultar árbol' : '⮞ Mostrar árbol' }}
      </button>

      <div class="search-box">
        <svg
          width="12"
          height="12"
          viewBox="0 0 24 24"
          fill="none"
          stroke="#8b949e"
          stroke-width="2.5"
          stroke-linecap="round"
          stroke-linejoin="round"
          class="search-icon"
        >
          <circle cx="11" cy="11" r="8" />
          <line x1="21" y1="21" x2="16.65" y2="16.65" />
        </svg>
        <input
          v-model="store.searchQuery"
          type="text"
          placeholder="Buscar bug (summary, ID, producto, kw)..."
          class="search-input"
        />
        <button v-if="store.searchQuery" class="clear-search" @click="store.searchQuery = ''">
          ✕
        </button>
      </div>

      <div class="meta">
        <span v-if="store.clusterGraph" class="stat-pill">
          {{ store.clusterGraph.nodes.length.toLocaleString() }} bugs
        </span>
      </div>

      <div v-if="store.loading" class="loader">
        <span class="spinner" /><span>Cargando…</span>
      </div>
      <div v-if="store.error" class="error-msg">{{ store.error }}</div>
    </header>

    <div class="main">
      <DendrogramTree
        v-if="store.dendrogram && dendroOpen"
        :key="`dendro-${store.selectedClusterId}`"
        :tree="store.dendrogram"
        :cluster-id="store.selectedClusterId"
        class="dendro-panel"
      />
      <GraphCanvas
        :graph="sigmaGraph"
        class="canvas-area"
        @click-node="handleNodeClick"
        @click-stage="closeBug"
      />
      <BugInspector v-if="store.selectedBug" class="inspector-panel" @close="closeBug" />
    </div>

    <Transition name="panel-left-slide">
      <div
        v-if="!store.selectedBug && store.clusterWordcloud.length"
        :key="`cluster-wc-${store.selectedClusterId}`"
        class="cluster-wordcloud-card"
      >
        <div class="card-header">
          <div class="title">
            <svg
              width="12"
              height="12"
              viewBox="0 0 24 24"
              fill="none"
              stroke="#6366f1"
              stroke-width="2.5"
              stroke-linecap="round"
              stroke-linejoin="round"
            >
              <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
            </svg>
            <h3>Temas del Cluster #{{ store.selectedClusterId }}</h3>
          </div>
        </div>
        <div class="divider" />
        <p class="card-desc">
          Términos más frecuentes en este cluster.
          <strong>Haz clic en una palabra para filtrar el grafo:</strong>
        </p>
        <WordCloud :words="store.clusterWordcloud" />
      </div>
    </Transition>

    <footer class="legend">
      <div class="priority-legend">
        <span
          v-for="[p, c] in [
            ['P1', '#fc5c65'],
            ['P2', '#fd9644'],
            ['P3', '#fed330'],
            ['P4', '#26de81'],
            ['P5', '#2bcbba'],
            ['—', '#778ca3'],
          ]"
          :key="p"
          class="legend-item"
        >
          <span class="dot" :style="{ background: c }" />{{ p }}
        </span>
      </div>
      <span class="legend-hint">Click en un bug (árbol o grafo) para inspeccionarlo</span>
    </footer>
  </div>
</template>

<style scoped>
.explorer {
  display: flex;
  flex-direction: column;
  height: 100vh;
  background: #0d1117;
  color: #e2e8f0;
  font-family: Inter, system-ui, sans-serif;
}
.topbar {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 0 20px;
  height: 48px;
  background: #161b22;
  border-bottom: 1px solid #21262d;
  flex-shrink: 0;
}
.brand {
  display: flex;
  align-items: center;
  gap: 8px;
}
.brand-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #6366f1;
  box-shadow: 0 0 6px #6366f180;
}
.brand-name {
  font-size: 13px;
  font-weight: 600;
}
.sep-v {
  width: 1px;
  height: 18px;
  background: #21262d;
}
.breadcrumb {
  display: flex;
  align-items: center;
  gap: 6px;
}
.crumb {
  background: none;
  border: none;
  color: #8b949e;
  font-size: 13px;
  cursor: pointer;
  padding: 4px 8px;
  border-radius: 4px;
  transition:
    color 0.15s,
    background 0.15s;
}
.crumb:hover {
  color: #6366f1;
  background: #1c1f35;
}
.crumb-current {
  color: #c9d1d9;
  cursor: default;
}
.sep {
  color: #4a5568;
}
.tree-toggle {
  border: 1px solid #30363d;
  color: #818cf8;
  font-size: 12px;
}
.tree-toggle:hover {
  background: #1c1f35;
  color: #a5b4fc;
}
.meta {
  display: flex;
  align-items: center;
  gap: 6px;
}
.stat-pill {
  font-size: 11px;
  color: #8b949e;
  background: #21262d;
  padding: 2px 8px;
  border-radius: 999px;
  border: 1px solid #30363d;
}
.loader {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: #6366f1;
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
.error-msg {
  font-size: 12px;
  color: #fc5c65;
}

.main {
  display: flex;
  flex: 1;
  overflow: hidden;
}
.canvas-area {
  flex: 1;
  min-width: 0;
}
.dendro-panel {
  width: 320px;
  flex-shrink: 0;
}
.inspector-panel {
  width: 440px;
}

.search-box {
  position: relative;
  display: flex;
  align-items: center;
  margin-left: 12px;
  width: 280px;
}
.search-icon {
  position: absolute;
  left: 10px;
  pointer-events: none;
}
.search-input {
  width: 100%;
  height: 28px;
  background: #0d1117;
  border: 1px solid #30363d;
  border-radius: 6px;
  padding: 0 10px 0 28px;
  font-size: 12px;
  color: #c9d1d9;
}
.search-input:focus {
  outline: none;
  border-color: #6366f1;
  box-shadow: 0 0 0 2px rgba(99, 102, 241, 0.25);
  background: #161b22;
}
.clear-search {
  position: absolute;
  right: 8px;
  background: none;
  border: none;
  color: #8b949e;
  cursor: pointer;
  font-size: 10px;
}

.legend {
  height: 36px;
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 0 20px;
  background: #161b22;
  border-top: 1px solid #21262d;
  flex-shrink: 0;
}
.priority-legend {
  display: flex;
  gap: 12px;
  align-items: center;
}
.legend-item {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  color: #8b949e;
}
.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
}
.legend-hint {
  font-size: 12px;
  color: #4a5568;
  margin-left: auto;
}

.cluster-wordcloud-card {
  position: fixed;
  bottom: 52px;
  left: 16px;
  width: 340px;
  background: #161b22;
  border: 1px solid #30363d;
  border-radius: 12px;
  box-shadow: 0 8px 40px rgba(0, 0, 0, 0.55);
  display: flex;
  flex-direction: column;
  padding: 16px;
  gap: 12px;
  z-index: 30;
}
.cluster-wordcloud-card h3 {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.3px;
}
.card-header .title {
  display: flex;
  align-items: center;
  gap: 7px;
}
.card-desc {
  margin: 0;
  font-size: 11px;
  color: #8b949e;
  line-height: 1.5;
}
.divider {
  height: 1px;
  background: #21262d;
}
.panel-left-slide-enter-active,
.panel-left-slide-leave-active {
  transition:
    transform 0.25s cubic-bezier(0.25, 0.8, 0.25, 1),
    opacity 0.25s ease;
}
.panel-left-slide-enter-from,
.panel-left-slide-leave-to {
  transform: translateX(-30px);
  opacity: 0;
}
</style>
