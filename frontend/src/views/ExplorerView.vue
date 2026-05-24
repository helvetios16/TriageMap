<script setup lang="ts">
import { ref, watch, onMounted, onUnmounted } from 'vue'
import Graph from 'graphology'
import { useGraphStore } from '@/stores/graph'
import GraphCanvas from '@/components/GraphCanvas.vue'
import BugInfoPanel from '@/components/BugInfoPanel.vue'
import WordCloudPanel from '@/components/WordCloudPanel.vue'
import CommentsPanel from '@/components/CommentsPanel.vue'

const store = useGraphStore()
const sigmaGraph = ref(new Graph({ type: 'undirected', multi: false }))
const commentsOpen = ref(false)

function toggleComments() {
  commentsOpen.value = !commentsOpen.value
  if (commentsOpen.value && store.selectedBug && (!store.comments || !store.comments.length)) {
    store.loadComments(store.selectedBug.bug_id)
  }
}

// ---------------------------------------------------------------------------
// Color helpers
// ---------------------------------------------------------------------------
function clusterColor(id: number): string {
  return `hsl(${(id * 137.508) % 360}, 65%, 55%)`
}

function priorityColor(priority: string | null): string {
  const map: Record<string, string> = {
    P1: '#fc5c65', P2: '#fd9644', P3: '#fed330', P4: '#26de81', P5: '#2bcbba',
  }
  return map[priority ?? ''] ?? '#778ca3'
}

// ---------------------------------------------------------------------------
// Graph builders
// ---------------------------------------------------------------------------
function buildClusterGraph(): Graph {
  const g = new Graph({ type: 'undirected', multi: false })
  store.clusters.forEach((c) => {
    g.addNode(String(c.cluster_id), {
      x: c.x,
      y: c.y,
      size: Math.max(6, Math.log(c.size) * 3),
      color: clusterColor(c.cluster_id),
      label: `Cluster ${c.cluster_id} (${c.size})`,
    })
  })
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
      label: n.summary.length > 60 ? n.summary.slice(0, 60) + '…' : n.summary,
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
watch(() => store.clusters, () => {
  if (store.viewMode === 'clusters') sigmaGraph.value = buildClusterGraph()
})

watch(() => store.clusterGraph, () => {
  if (store.viewMode === 'cluster') sigmaGraph.value = buildBugGraph()
})

// ---------------------------------------------------------------------------
// Interaction
// ---------------------------------------------------------------------------
function handleNodeClick(key: string) {
  if (store.viewMode === 'clusters') {
    store.loadCluster(Number(key))
  } else {
    commentsOpen.value = false
    store.selectBug(Number(key))
  }
}

function handleKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') store.clearSelectedBug()
}

onMounted(() => {
  store.loadClusters()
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
        <button class="crumb" @click="store.loadClusters()">Clusters</button>
        <template v-if="store.viewMode === 'cluster'">
          <span class="sep">›</span>
          <span class="crumb crumb-current">Cluster {{ store.selectedClusterId }}</span>
        </template>
      </div>

      <div class="meta">
        <template v-if="store.viewMode === 'clusters' && store.clusters.length">
          <span class="stat-pill">{{ store.clusters.length }} clusters</span>
          <span class="stat-pill">{{ store.clusters.reduce((s, c) => s + c.size, 0).toLocaleString() }} bugs</span>
        </template>
        <template v-else-if="store.clusterGraph">
          <span class="stat-pill">{{ store.clusterGraph.nodes.length.toLocaleString() }} bugs</span>
          <span class="stat-pill">{{ store.clusterGraph.edges.length.toLocaleString() }} aristas</span>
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
      />
    </div>

    <!-- Tarjeta info del reporte -->
    <Transition name="panel">
      <BugInfoPanel
        v-if="store.selectedBug"
        :bug="store.selectedBug"
        :show-comments="commentsOpen"
        @close="store.clearSelectedBug(); commentsOpen = false"
        @toggle-comments="toggleComments"
      />
    </Transition>

    <!-- Tarjeta nube de palabras -->
    <Transition name="panel">
      <WordCloudPanel
        v-if="store.selectedBug"
        :words="store.wordcloud"
        :bug-id="store.selectedBug.bug_id"
        @close="store.clearSelectedBug(); commentsOpen = false"
      />
    </Transition>

    <!-- Tarjeta comentarios -->
    <Transition name="panel-left">
      <CommentsPanel
        v-if="store.selectedBug && commentsOpen"
        :comments="store.comments || []"
        :bug-id="store.selectedBug.bug_id"
        :loading="store.commentsLoading"
        @close="commentsOpen = false"
      />
    </Transition>

    <!-- Legend -->
    <footer class="legend">
      <template v-if="store.viewMode === 'clusters'">
        <span class="legend-hint">Click en un cluster para explorar sus bugs</span>
      </template>
      <template v-else>
        <div class="priority-legend">
          <span v-for="[p, c] in [['P1','#fc5c65'],['P2','#fd9644'],['P3','#fed330'],['P4','#26de81'],['P5','#2bcbba'],['—','#778ca3']]"
                :key="p" class="legend-item">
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
  transition: color 0.15s, background 0.15s;
}
.crumb:hover { color: #6366f1; background: #1c1f35; }
.crumb-current { color: #c9d1d9; cursor: default; }
.crumb-current:hover { background: none; color: #c9d1d9; }

.sep { color: #4a5568; font-size: 16px; }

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

@keyframes spin { to { transform: rotate(360deg); } }

.error-msg { font-size: 12px; color: #fc5c65; }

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

.legend-hint { font-size: 12px; color: #4a5568; margin-left: auto; }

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
  transition: transform 0.22s ease, opacity 0.22s ease;
}
.panel-enter-from,
.panel-leave-to {
  transform: translateX(100%);
  opacity: 0;
}

/* Panel comentarios: slide desde la izquierda */
.panel-left-enter-active,
.panel-left-leave-active {
  transition: transform 0.22s ease, opacity 0.22s ease;
}
.panel-left-enter-from,
.panel-left-leave-to {
  transform: translateX(100%);
  opacity: 0;
}
</style>
