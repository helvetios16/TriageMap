<script setup lang="ts">
import { ref, watch, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import Graph from 'graphology'
import { useGraphStore } from '@/stores/graph'
import GraphCanvas from '@/components/GraphCanvas.vue'
import ClusterTreePanel from '@/components/ClusterTreePanel.vue'
import { clusterColor, clusterRgba } from '@/utils/colors'
import { api, type ClusterTerm, type ClusterDeveloper } from '@/api'

const store = useGraphStore()
const router = useRouter()
const sigmaGraph = ref(new Graph({ type: 'undirected', multi: false }))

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

watch(
  () => store.points,
  () => {
    sigmaGraph.value = buildPointsGraph()
  },
)

function handleNodeClick(key: string) {
  const cid = sigmaGraph.value.getNodeAttribute(key, 'cluster_id') as number
  router.push(`/cluster/${cid}`)
}

function onTreeSelect(clusterId: number) {
  store.focusCluster(clusterId)
}

const hoveredClusterPreview = ref<any | null>(null)
const hoverTerms = ref<ClusterTerm[]>([])
const hoverDevs = ref<ClusterDeveloper[]>([])
const showTree = ref(false)
let hoverTimeout: any = null

watch(showTree, (open) => {
  if (!open) store.clearClusterFocus()
})

function clearHover() {
  hoveredClusterPreview.value = null
  hoverTerms.value = []
  hoverDevs.value = []
}

function handleNodeHover(key: string | null) {
  if (hoverTimeout) clearTimeout(hoverTimeout)
  if (!key) {
    clearHover()
    return
  }
  const cid = sigmaGraph.value.getNodeAttribute(key, 'cluster_id') as number
  hoverTimeout = setTimeout(async () => {
    const id = Number(cid)
    const [prev, terms, devs] = await Promise.allSettled([
      store.loadClusterPreview(id),
      api.getClusterTerms(id),
      api.getClusterDevelopers(id),
    ])
    if (prev.status !== 'fulfilled') {
      clearHover()
      return
    }
    hoveredClusterPreview.value = prev.value
    hoverTerms.value = terms.status === 'fulfilled' ? terms.value : []
    hoverDevs.value = devs.status === 'fulfilled' ? devs.value : []
  }, 150)
}

onMounted(async () => {
  await store.loadPoints()
  sigmaGraph.value = buildPointsGraph()
})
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
        <span class="crumb crumb-current">Mapa semántico</span>
      </div>

      <button
        class="tree-toggle"
        :class="{ active: showTree }"
        style="background:#1b2030;color:#cdd3e0;border:1px solid #2c3343;border-radius:6px;padding:5px 12px;cursor:pointer;font-size:12px;margin-left:8px"
        @click="showTree = !showTree"
      >
        {{ showTree ? '✕ Árbol de clusters' : '⌗ Árbol de clusters' }}
      </button>

      <div class="meta">
        <template v-if="store.points">
          <span class="stat-pill">{{ store.clusters.length }} clusters</span>
          <span class="stat-pill">{{ store.points.bug_id.length.toLocaleString() }} bugs</span>
        </template>
      </div>

      <div v-if="store.loading" class="loader">
        <span class="spinner" /><span>Cargando…</span>
      </div>
      <div v-if="store.error" class="error-msg">{{ store.error }}</div>
    </header>

    <div class="main">
      <GraphCanvas
        :graph="sigmaGraph"
        class="canvas-area"
        @click-node="handleNodeClick"
        @hover-node="handleNodeHover"
        @click-stage="store.clearClusterFocus()"
      />
    </div>

    <Transition name="tree-slide">
      <aside v-if="showTree" class="cluster-tree">
        <ClusterTreePanel @select="onTreeSelect" />
      </aside>
    </Transition>

    <Transition name="panel">
      <div
        v-if="hoveredClusterPreview"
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
          <span class="size-pill">
            {{ store.clusters.find((c) => c.cluster_id === hoveredClusterPreview.cluster_id)?.size }}
            bugs
          </span>
        </div>
        <div class="divider" />
        <div class="preview-section">
          <h4>Términos distintivos · c-TF-IDF</h4>
          <div class="preview-words">
            <span
              v-for="t in (hoverTerms.length ? hoverTerms.slice(0, 10) : hoveredClusterPreview.top_words.map((w: string) => ({ word: w })))"
              :key="t.word"
              class="word-capsule"
            >
              {{ t.word }}
            </span>
          </div>
        </div>
        <div class="divider" />
        <div class="preview-section">
          <h4>Resuelto por · capacidad</h4>
          <div v-if="hoverDevs.length" class="preview-list">
            <div v-for="d in hoverDevs.slice(0, 5)" :key="d.developer" class="preview-item">
              <span class="item-name">{{ d.developer.split('@')[0] }}</span>
              <span class="item-count">{{ d.fixed_count }}</span>
            </div>
          </div>
          <div v-else style="color:#6b7280;font-size:12px">sin bugs resueltos registrados</div>
        </div>
      </div>
    </Transition>

    <footer class="legend">
      <span class="legend-hint">
        Cada punto es un bug · color = cluster · click en una zona para explorarla
      </span>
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
  position: relative;
}
.cluster-tree {
  position: absolute;
  top: 48px;
  right: 0;
  bottom: 0;
  width: 400px;
  z-index: 20;
  border-left: 1px solid #21262d;
  box-shadow: -8px 0 24px rgba(0, 0, 0, 0.35);
  overflow: hidden;
}
.tree-slide-enter-active,
.tree-slide-leave-active {
  transition: transform 0.22s ease, opacity 0.22s ease;
}
.tree-slide-enter-from,
.tree-slide-leave-to {
  transform: translateX(20px);
  opacity: 0;
}
.tree-toggle.active {
  border-color: #6366f1 !important;
  color: #c7ccff !important;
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
  letter-spacing: 0.2px;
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
  padding: 4px 8px;
  border-radius: 4px;
}
.crumb-current {
  color: #c9d1d9;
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
.legend {
  height: 36px;
  display: flex;
  align-items: center;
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
}
.preview-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.preview-header .title {
  display: flex;
  align-items: center;
  gap: 8px;
}
.icon-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
}
.cluster-preview-card h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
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
.item-count {
  color: #818cf8;
  font-weight: 700;
  font-size: 10px;
}
.divider {
  height: 1px;
  background: #21262d;
}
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
</style>
