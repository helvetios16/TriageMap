<script setup lang="ts">
import { ref, watch, onMounted, onUnmounted } from 'vue'
import Graph from 'graphology'
import { useGraphStore } from '@/stores/graph'
import GraphCanvas from '@/components/GraphCanvas.vue'
import BugInfoPanel from '@/components/BugInfoPanel.vue'
import WordCloudPanel from '@/components/WordCloudPanel.vue'
import CommentsPanel from '@/components/CommentsPanel.vue'
import RecommendPanel from '@/components/RecommendPanel.vue'
import WordCloud from '@/components/WordCloud.vue'

const store = useGraphStore()
const sigmaGraph = ref(new Graph({ type: 'undirected', multi: false }))
const commentsOpen = ref(false)

function toggleComments() {
  commentsOpen.value = !commentsOpen.value
  if (commentsOpen.value && store.selectedBug && (!store.comments || !store.comments.length)) {
    store.loadComments(store.selectedBug.bug_id)
  }
}

function closeBug() {
  store.clearSelectedBug()
  commentsOpen.value = false
}

// ---------------------------------------------------------------------------
// Color helpers
// ---------------------------------------------------------------------------
// Sigma (WebGL) NO parsea `hsl()` → hay que devolver hex.
function hslToHex(h: number, s: number, l: number): string {
  s /= 100
  l /= 100
  const k = (n: number) => (n + h / 30) % 12
  const a = s * Math.min(l, 1 - l)
  const f = (n: number) => l - a * Math.max(-1, Math.min(k(n) - 3, 9 - k(n), 1))
  const toHex = (x: number) =>
    Math.round(255 * x)
      .toString(16)
      .padStart(2, '0')
  return `#${toHex(f(0))}${toHex(f(8))}${toHex(f(4))}`
}

function clusterColor(id: number): string {
  // Luminosidad alta + saturación alta → colores vivos y claros, nunca oscuros
  return hslToHex((id * 137.508) % 360, 75, 68)
}

// rgba con alfa → puntos semitransparentes; la densidad crea el efecto "nebulosa"
function clusterRgba(id: number, alpha: number): string {
  const h = (id * 137.508) % 360
  const s = 0.78
  const l = 0.66
  const k = (n: number) => (n + h / 30) % 12
  const a = s * Math.min(l, 1 - l)
  const f = (n: number) => Math.round(255 * (l - a * Math.max(-1, Math.min(k(n) - 3, 9 - k(n), 1))))
  return `rgba(${f(0)},${f(8)},${f(4)},${alpha})`
}

function priorityColor(priority: string | null): string {
  const map: Record<string, string> = {
    P1: '#fc5c65',
    P2: '#fd9644',
    P3: '#fed330',
    P4: '#26de81',
    P5: '#2bcbba',
  }
  return map[priority ?? ''] ?? '#778ca3'
}

// ---------------------------------------------------------------------------
// Graph builders
// ---------------------------------------------------------------------------
// Mapa semántico estilo RepoTale: cada bug es un punto coloreado por cluster
function buildPointsGraph(): Graph {
  const g = new Graph({ type: 'undirected', multi: false })
  const p = store.points
  if (!p) return g
  for (let i = 0; i < p.bug_id.length; i++) {
    const cid = p.cluster_id[i] ?? 0
    g.addNode(String(p.bug_id[i]), {
      x: p.x[i] ?? 0,
      y: p.y[i] ?? 0,
      size: 2.2,
      color: clusterRgba(cid, 0.62),
      label: '',
      cluster_id: cid,
    })
  }
  return g
}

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

  const nodeSet = new Set(store.clusterGraph.nodes.map((n) => String(n.bug_id)))
  store.clusterGraph.edges.forEach((e) => {
    const src = String(e.bug_id_a)
    const tgt = String(e.bug_id_b)
    if (nodeSet.has(src) && nodeSet.has(tgt) && !g.hasEdge(src, tgt)) {
      g.addEdge(src, tgt, {
        size: 0.5,
        color: `rgba(150,160,255,${(e.similarity * 0.4).toFixed(2)})`,
      })
    }
  })

  return g
}

// ---------------------------------------------------------------------------
// Watchers
// ---------------------------------------------------------------------------
watch(
  () => store.points,
  () => {
    if (store.viewMode === 'clusters') sigmaGraph.value = buildPointsGraph()
  },
)

// Reconstruir el mapa de puntos al volver a la vista general
watch(
  () => store.viewMode,
  (mode) => {
    if (mode === 'clusters' && store.points) sigmaGraph.value = buildPointsGraph()
  },
)

watch(
  () => store.clusterGraph,
  () => {
    if (store.viewMode === 'cluster') sigmaGraph.value = buildBugGraph()
  },
)

watch(
  () => store.commentFilterWord,
  (newWord) => {
    if (newWord) {
      commentsOpen.value = true
      if (store.selectedBug && (!store.comments || !store.comments.length)) {
        store.loadComments(store.selectedBug.bug_id)
      }
    }
  },
)

// ---------------------------------------------------------------------------
// Interaction
// ---------------------------------------------------------------------------
function handleNodeClick(key: string) {
  if (store.viewMode === 'clusters') {
    // En el mapa semántico el nodo es un bug; entramos a su cluster
    const cid = sigmaGraph.value.getNodeAttribute(key, 'cluster_id') as number
    store.loadCluster(Number(cid))
  } else {
    commentsOpen.value = false
    store.selectBug(Number(key))
  }
}

const hoveredClusterPreview = ref<any | null>(null)
let hoverTimeout: any = null

function handleNodeHover(key: string | null) {
  if (store.viewMode !== 'clusters') return

  if (hoverTimeout) clearTimeout(hoverTimeout)

  if (!key) {
    hoveredClusterPreview.value = null
    return
  }

  const cid = sigmaGraph.value.getNodeAttribute(key, 'cluster_id') as number
  hoverTimeout = setTimeout(async () => {
    try {
      hoveredClusterPreview.value = await store.loadClusterPreview(Number(cid))
    } catch {
      hoveredClusterPreview.value = null
    }
  }, 150)
}

function handleKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') store.clearSelectedBug()
}

onMounted(() => {
  store.loadPoints()
  window.addEventListener('keydown', handleKeydown)
})
onUnmounted(() => window.removeEventListener('keydown', handleKeydown))
</script>

<template>
  <div class="explorer">
    <!-- Top bar -->
    <header class="topbar">
      <div class="brand">
        <span class="brand-dot" />
        <span class="brand-name">Bug Explorer</span>
      </div>

      <span class="sep-v" />

      <div class="breadcrumb">
        <button class="crumb" @click="store.loadPoints()">Mapa semántico</button>
        <template v-if="store.viewMode === 'cluster'">
          <span class="sep">›</span>
          <span class="crumb crumb-current">Cluster {{ store.selectedClusterId }}</span>
        </template>
      </div>

      <!-- Search Box (only visible in cluster view) -->
      <div v-if="store.viewMode === 'cluster'" class="search-box">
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
        <button
          v-if="store.searchQuery"
          class="clear-search"
          @click="store.searchQuery = ''"
          title="Limpiar búsqueda"
        >
          ✕
        </button>
      </div>

      <div class="meta">
        <template v-if="store.viewMode === 'clusters' && store.points">
          <span class="stat-pill">{{ store.clusters.length }} clusters</span>
          <span class="stat-pill">{{ store.points.bug_id.length.toLocaleString() }} bugs</span>
        </template>
        <template v-else-if="store.clusterGraph">
          <span class="stat-pill">{{ store.clusterGraph.nodes.length.toLocaleString() }} bugs</span>
          <span class="stat-pill"
            >{{ store.clusterGraph.edges.length.toLocaleString() }} aristas</span
          >
        </template>
      </div>

      <div v-if="store.loading" class="loader">
        <span class="spinner" />
        <span>Cargando…</span>
      </div>
      <div v-if="store.error" class="error-msg">{{ store.error }}</div>
    </header>

    <!-- Main area -->
    <div class="main">
      <GraphCanvas
        :graph="sigmaGraph"
        class="canvas-area"
        @click-node="handleNodeClick"
        @click-stage="store.clearSelectedBug()"
        @hover-node="handleNodeHover"
      />
    </div>

    <!-- Tarjeta info del reporte -->
    <Transition name="panel">
      <BugInfoPanel
        v-if="store.selectedBug"
        :key="`bug-info-${store.selectedBug.bug_id}`"
        :bug="store.selectedBug"
        :show-comments="commentsOpen"
        @close="closeBug"
        @toggle-comments="toggleComments"
      />
    </Transition>

    <!-- Tarjeta nube de palabras -->
    <Transition name="panel">
      <WordCloudPanel
        v-if="store.selectedBug"
        :key="`word-cloud-${store.selectedBug.bug_id}`"
        :words="store.wordcloud"
        :bug-id="store.selectedBug?.bug_id ?? 0"
        @close="closeBug"
      />
    </Transition>

    <!-- Panel de recomendación de triaje (izquierda) -->
    <Transition name="panel-left">
      <RecommendPanel
        v-if="store.selectedBug && !commentsOpen"
        :key="`recommend-${store.selectedBug.bug_id}`"
        :recommendation="store.recommendations"
        @close="closeBug"
        @select-bug="(id: number) => store.selectBug(id)"
      />
    </Transition>

    <!-- Tarjeta comentarios -->
    <Transition name="panel-left">
      <CommentsPanel
        v-if="store.selectedBug && commentsOpen"
        :key="`comments-${store.selectedBug.bug_id}`"
        :comments="store.comments || []"
        :bug-id="store.selectedBug?.bug_id ?? 0"
        :loading="store.commentsLoading"
        @close="commentsOpen = false"
      />
    </Transition>

    <!-- Floating Cluster Preview Card -->
    <Transition name="panel">
      <div
        v-if="store.viewMode === 'clusters' && hoveredClusterPreview"
        :key="`cluster-preview-${hoveredClusterPreview.cluster_id}`"
        class="cluster-preview-card"
      >
        <div class="preview-header">
          <div class="title">
            <span
              class="icon-dot"
              :style="{
                background: clusterColor(hoveredClusterPreview.cluster_id),
                boxShadow: `0 0 8px ${clusterColor(hoveredClusterPreview.cluster_id)}`,
              }"
            />
            <h3>Cluster #{{ hoveredClusterPreview.cluster_id }}</h3>
          </div>
          <span class="size-pill"
            >{{
              store.clusters.find((c) => c.cluster_id === hoveredClusterPreview.cluster_id)?.size
            }}
            bugs</span
          >
        </div>

        <div class="divider" />

        <!-- Top Words -->
        <div class="preview-section">
          <h4>Conceptos Clave</h4>
          <div class="preview-words">
            <span v-for="word in hoveredClusterPreview.top_words" :key="word" class="word-capsule">
              {{ word }}
            </span>
          </div>
        </div>

        <div class="divider" />

        <!-- Top Products -->
        <div class="preview-section">
          <h4>Productos Más Afectados</h4>
          <div class="preview-list">
            <div v-for="p in hoveredClusterPreview.top_products" :key="p.name" class="preview-item">
              <span class="item-name">{{ p.name }}</span>
              <span class="item-count">{{ p.count }}</span>
            </div>
          </div>
        </div>

        <div class="divider" />

        <!-- Top Components -->
        <div class="preview-section">
          <h4>Componentes Más Afectados</h4>
          <div class="preview-list">
            <div
              v-for="c in hoveredClusterPreview.top_components"
              :key="c.name"
              class="preview-item"
            >
              <span class="item-name dim">{{ c.name }}</span>
              <span class="item-count">{{ c.count }}</span>
            </div>
          </div>
        </div>
      </div>
    </Transition>

    <!-- Floating Cluster Word Cloud Card -->
    <Transition name="panel-left-slide">
      <div
        v-if="store.viewMode === 'cluster' && !store.selectedBug && store.clusterWordcloud.length"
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

    <!-- Legend -->
    <footer class="legend">
      <template v-if="store.viewMode === 'clusters'">
        <span class="legend-hint"
          >Cada punto es un bug · color = cluster · click en una zona para explorarla</span
        >
      </template>
      <template v-else>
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
        <span class="legend-hint">Click en un bug para ver sus comentarios</span>
      </template>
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
  flex-shrink: 0;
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
  color: #e2e8f0;
  letter-spacing: 0.2px;
}

.sep-v {
  width: 1px;
  height: 18px;
  background: #21262d;
  flex-shrink: 0;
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
.crumb-current:hover {
  background: none;
  color: #c9d1d9;
}

.sep {
  color: #4a5568;
  font-size: 16px;
}

.meta {
  margin-left: auto;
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
  display: inline-block;
  width: 12px;
  height: 12px;
  border: 2px solid #6366f1;
  border-top-color: transparent;
  border-radius: 50%;
  animation: spin 0.7s linear infinite;
  flex-shrink: 0;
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

.legend-hint {
  font-size: 12px;
  color: #4a5568;
  margin-left: auto;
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

/* Panel slide desde la derecha */
.panel-enter-active,
.panel-leave-active {
  transition:
    transform 0.22s ease,
    opacity 0.22s ease;
}
.panel-enter-from,
.panel-leave-to {
  transform: translateX(100%);
  opacity: 0;
}

/* Panel comentarios: slide desde la izquierda */
.panel-left-enter-active,
.panel-left-leave-active {
  transition:
    transform 0.22s ease,
    opacity 0.22s ease;
}
.panel-left-enter-from,
.panel-left-leave-to {
  transform: translateX(100%);
  opacity: 0;
}

/* Search Box Styles */
.search-box {
  position: relative;
  display: flex;
  align-items: center;
  margin-left: 24px;
  width: 320px;
  max-width: 40%;
  animation: fadeIn 0.2s ease-in-out;
}

@keyframes fadeIn {
  from {
    opacity: 0;
    transform: translateX(-4px);
  }
  to {
    opacity: 1;
    transform: translateX(0);
  }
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
  transition: all 0.2s cubic-bezier(0.25, 0.8, 0.25, 1);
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
  padding: 2px;
  font-size: 10px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 14px;
  height: 14px;
  transition:
    background 0.15s,
    color 0.15s;
}

.clear-search:hover {
  background: #30363d;
  color: #c9d1d9;
}

/* Floating Cluster Preview Card Styles */
.cluster-preview-card {
  position: fixed;
  top: 64px;
  right: 16px;
  width: 340px;
  background: #161b22;
  border: 1px solid #30363d;
  border-radius: 12px;
  box-shadow: 0 8px 40px rgba(0, 0, 0, 0.55);
  display: flex;
  flex-direction: column;
  padding: 16px;
  gap: 12px;
  z-index: 40;
  font-family: Inter, system-ui, sans-serif;
}

.preview-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
}

.preview-header .title {
  display: flex;
  align-items: center;
  gap: 8px;
}

.icon-dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
}

.cluster-preview-card h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  color: #e2e8f0;
}

.size-pill {
  background: rgba(99, 102, 241, 0.12);
  border: 1px solid rgba(99, 102, 241, 0.25);
  color: #818cf8;
  font-size: 11px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 999px;
}

.preview-section {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.preview-section h4 {
  margin: 0;
  font-size: 9px;
  font-weight: 700;
  color: #8b949e;
  text-transform: uppercase;
  letter-spacing: 0.5px;
}

.preview-words {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.word-capsule {
  font-size: 10px;
  color: #c9d1d9;
  background: #21262d;
  border: 1px solid #30363d;
  border-radius: 4px;
  padding: 2px 6px;
}

.preview-list {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.preview-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 11px;
}

.item-name {
  color: #e2e8f0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 220px;
}

.item-name.dim {
  color: #8b949e;
}

.item-count {
  color: #818cf8;
  font-weight: 700;
  font-size: 10px;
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
  font-family: Inter, system-ui, sans-serif;
}

.cluster-wordcloud-card h3 {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  color: #e2e8f0;
  text-transform: uppercase;
  letter-spacing: 0.3px;
}

.card-desc {
  margin: 0;
  font-size: 11px;
  color: #8b949e;
  line-height: 1.5;
}

/* Panel flotante izquierdo: slide sutil desde la izquierda */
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
