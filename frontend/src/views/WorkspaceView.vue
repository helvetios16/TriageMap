<script setup lang="ts">
import { ref, computed, watch, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Graph from 'graphology'
import { useGraphStore } from '@/stores/graph'
import GraphCanvas from '@/components/GraphCanvas.vue'
import CollaborationGraph from '@/components/CollaborationGraph.vue'
import ClusterTreePanel from '@/components/ClusterTreePanel.vue'
import DendrogramTree from '@/components/DendrogramTree.vue'
import BugDetail from '@/components/BugDetail.vue'
import RecommendPanel from '@/components/RecommendPanel.vue'
import DeveloperProfile from '@/components/DeveloperProfile.vue'
import ClusterOverview from '@/components/ClusterOverview.vue'
import WordcloudTabs from '@/components/WordcloudTabs.vue'
import { clusterColor, clusterRgba } from '@/utils/colors'
import { useTheme } from '@/composables/useTheme'
import { api, type ClusterTerm, type ClusterDeveloper } from '@/api'

const store = useGraphStore()
const route = useRoute()
const router = useRouter()

// ── Vista única ───────────────────────────────────────────────────────────────
// Todo vive en UN componente Y en UN solo armazón: los dos rieles, el lienzo
// central y el detalle bajo el lienzo están presentes desde el primer render y
// nunca se montan ni se desmontan. Abrir un cluster o una incidencia solo
// rellena paneles que ya ocupaban su sitio, así que la geometría de la pantalla
// no cambia y el analista no pierde el punto de referencia.
// El router solo refleja el estado en la URL (deep-linking).
const hasCluster = computed(() => store.selectedClusterId != null)

// ── Tema claro/oscuro ─────────────────────────────────────────────────────────
// Fuente única de verdad compartida (los lienzos Sigma también la observan).
const { isLight, toggle: toggleTheme } = useTheme()

// ── Mapa semántico (nube de puntos, todos los bugs) ───────────────────────────
const mapGraph = ref(new Graph({ type: 'undirected', multi: false }))
function buildPointsGraph(): Graph {
  const g = new Graph({ type: 'undirected', multi: false })
  const p = store.points
  if (!p) return g
  // En claro los puntos semitransparentes se lavan sobre el canvas claro: se sube
  // la opacidad (casi opacos) y un poco el tamaño para que la nebulosa siga legible.
  const alpha = isLight.value ? 0.9 : 0.62
  const dotSize = isLight.value ? 2.6 : 2.2
  for (let i = 0; i < p.bug_id.length; i++) {
    const cid = p.cluster_id[i] ?? 0
    g.addNode(String(p.bug_id[i]), {
      x: p.x[i] ?? 0,
      y: p.y[i] ?? 0,
      size: dotSize,
      color: clusterRgba(cid, alpha),
      label: '',
      cluster_id: cid,
    })
  }
  return g
}
watch(() => store.points, () => (mapGraph.value = buildPointsGraph()))

// ── Grafo del cluster (layout cofenético force-directed del backend) ───────────
const clusterSigmaGraph = ref(new Graph({ type: 'undirected', multi: false }))
function buildBugGraph(): Graph {
  const g = new Graph({ type: 'undirected', multi: false })
  if (!store.clusterGraph) return g
  store.clusterGraph.nodes.forEach((n) => {
    g.addNode(String(n.bug_id), {
      x: n.x,
      y: n.y,
      // En claro los nodos se agrandan un poco para ganar presencia sobre el canvas claro.
      size: isLight.value ? 5 : 4,
      // Color = cluster (coherente con el mapa); ya no por prioridad (openj9 no la usa)
      color: clusterColor(store.selectedClusterId ?? 0),
      label: '',
      keywords: n.keywords || '',
      summary: n.summary,
      product: n.product || '',
      component: n.component || '',
      status: (n.status || '').toLowerCase(),
    })
  })
  return g
}
watch(() => store.clusterGraph, () => (clusterSigmaGraph.value = buildBugGraph()))

// Al cambiar de tema, los colores de cluster (clusterColor/clusterRgba) cambian de
// luminosidad. Como van horneados en los atributos del grafo, hay que reconstruirlo
// para que el lienzo Sigma adopte la nueva paleta (GraphCanvas reinicia al cambiar
// la instancia de grafo).
watch(isLight, () => {
  mapGraph.value = buildPointsGraph()
  clusterSigmaGraph.value = buildBugGraph()
})

// Conteo de abiertos/cerrados del cluster (para el filtro de estado)
const statusCounts = computed(() => {
  const nodes = store.clusterGraph?.nodes ?? []
  let open = 0
  let closed = 0
  for (const n of nodes) {
    const s = (n.status || '').toLowerCase()
    if (s === 'open') open++
    else if (s === 'closed') closed++
  }
  return { open, closed, all: nodes.length }
})

// Componentes presentes en el cluster activo, con conteo, para el filtro por
// subsistema (solo se listan los que realmente aparecen acá, no los 16 globales).
const componentCounts = computed(() => {
  const nodes = store.clusterGraph?.nodes ?? []
  const tally = new Map<string, number>()
  for (const n of nodes) {
    const c = n.component
    if (!c) continue
    tally.set(c, (tally.get(c) ?? 0) + 1)
  }
  return [...tally.entries()].sort((a, b) => b[1] - a[1])
})
function toggleComponentFilter(name: string) {
  const s = new Set(store.componentFilter)
  if (s.has(name)) s.delete(name)
  else s.add(name)
  store.componentFilter = s
}

// ── Navegación in-place (sin cambiar de página ni de armazón) ─────────────────
// El mapa de clusters NUNCA se desmonta: sigue en el riel derecho, con el
// cluster activo resaltado y el resto atenuado. Abrir un cluster solo rellena
// los paneles y pasa el lienzo central del mapa al grafo del cluster.
async function openCluster(cid: number) {
  await store.loadCluster(cid)
  store.spotlightCluster(cid) // resalta el cluster activo en el mapa, atenúa el resto
  syncUrl()
}
async function backToMap() {
  await store.loadPoints() // deja centerView en 'map'
  store.clearClusterFocus() // devuelve el mapa a su estado pleno
  syncUrl()
}

function handleMapNodeClick(key: string) {
  const cid = mapGraph.value.getNodeAttribute(key, 'cluster_id') as number
  openCluster(Number(cid))
}
function handleMapStageClick() {
  // Clic en el vacío del mapa: solo limpia el realce si NO hay un cluster abierto
  // (con el panel abierto el spotlight debe persistir).
  if (store.selectedClusterId == null) store.clearClusterFocus()
}
function handleClusterNodeClick(key: string) {
  store.selectBug(Number(key))
}
function closeBug() {
  store.clearSelectedBug()
}
function onTreeSelect(clusterId: number) {
  // Seleccionar en el árbol abre el cluster in-place, sin cerrar el panel.
  openCluster(clusterId)
}

// ── Árbol de tópicos (panel deslizante, disponible siempre) ───────────────────
const showTree = ref(false)
watch(showTree, (open) => {
  // Al cerrarlo solo se limpia el realce si no hay cluster abierto: con uno
  // abierto el spotlight pertenece al estado de la sesión, no al panel.
  if (!open && !hasCluster.value) store.clearClusterFocus()
  if (open) showDevs.value = false // mutuamente excluyentes
})

// ── Perfiles de desarrollador (panel deslizante, disponible siempre) ──────────
// Vista repo-wide de capacidad por fusión tardía (tópicos + subsistemas resueltos).
const showDevs = ref(false)
watch(showDevs, (open) => {
  if (open) showTree.value = false
})
function onDevSelectCluster(cid: number) {
  showDevs.value = false
  openCluster(cid) // highlighting coordinado: el perfil abre su tópico en el mapa
}

// ── Preview de cluster al pasar el cursor (modo mapa) ─────────────────────────
const hoveredClusterPreview = ref<any | null>(null)
const hoverTerms = ref<ClusterTerm[]>([])
const hoverDevs = ref<ClusterDeveloper[]>([])
let hoverTimeout: any = null
function clearHover() {
  hoveredClusterPreview.value = null
  hoverTerms.value = []
  hoverDevs.value = []
}
function handleNodeHover(key: string | null) {
  if (hoverTimeout) clearTimeout(hoverTimeout)
  // El preview solo aparece mientras no hay cluster abierto; con uno abierto los
  // paneles ya muestran su detalle y la tarjeta taparía el riel derecho.
  if (!key || hasCluster.value) {
    clearHover()
    return
  }
  const cid = mapGraph.value.getNodeAttribute(key, 'cluster_id') as number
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

// ── Sincronización estado ↔ URL (deep-linking, sin remontar) ──────────────────
function syncUrl() {
  let target = '/'
  if (store.selectedClusterId != null) {
    target = `/cluster/${store.selectedClusterId}`
    if (store.selectedBug) target += `/bug/${store.selectedBug.bug_id}`
  }
  if (route.fullPath !== target) router.replace(target)
}

async function syncFromRoute() {
  const id = route.params.id != null ? Number(route.params.id) : null
  const bugId = route.params.bugId != null ? Number(route.params.bugId) : null
  if (id == null) {
    if (hasCluster.value) {
      await store.loadPoints()
      store.clearClusterFocus()
    }
    return
  }
  if (store.selectedClusterId !== id) {
    await store.loadCluster(id)
    store.spotlightCluster(id)
  }
  if (bugId != null) {
    if (store.selectedBug?.bug_id !== bugId) await store.selectBug(bugId)
  } else if (store.selectedBug) {
    store.clearSelectedBug()
  }
}

// Refleja en la URL la selección de bug (click en árbol, grafo o evidencia)
watch(
  () => store.selectedBug?.bug_id,
  () => syncUrl(),
)
// Soporta back/forward del navegador
watch(() => [route.params.id, route.params.bugId], () => syncFromRoute())

function handleKeydown(e: KeyboardEvent) {
  if (e.key !== 'Escape') return
  if (store.selectedBug) closeBug()
  else if (hasCluster.value) backToMap()
}

onMounted(async () => {
  await store.loadPoints() // siempre carga el mapa (contexto base)
  store.loadConcentration() // marcas de concentración oculta; no bloquea el primer render
  await syncFromRoute() // restaura cluster/bug si la URL los trae (deep-link)
  window.addEventListener('keydown', handleKeydown)
})
onUnmounted(() => window.removeEventListener('keydown', handleKeydown))
</script>

<template>
  <div class="explorer">
    <header class="topbar">
      <div class="brand">
        <span class="brand-dot" />
        <span class="brand-name">TriageMap</span>
      </div>
      <span class="sep-v" />
      <!-- Migas siempre con los tres niveles: los que aún no tienen selección se
           muestran atenuados en lugar de desaparecer, así la barra no se mueve. -->
      <div class="breadcrumb">
        <button
          class="crumb"
          :class="{ 'crumb-current': !hasCluster }"
          :disabled="!hasCluster"
          @click="backToMap"
        >
          Mapa semántico
        </button>
        <span class="sep">›</span>
        <button
          class="crumb"
          :class="{ 'crumb-current': hasCluster && !store.selectedBug, 'crumb-empty': !hasCluster }"
          :disabled="!store.selectedBug"
          @click="closeBug"
        >
          Cluster {{ store.selectedClusterId ?? '—' }}
        </button>
        <span class="sep">›</span>
        <span
          class="crumb"
          :class="{ 'crumb-current': !!store.selectedBug, 'crumb-empty': !store.selectedBug }"
        >
          Bug {{ store.selectedBug?.bug_id ?? '—' }}
        </span>
      </div>

      <!-- Árbol de tópicos: panel deslizante sobre el armazón -->
      <button class="crumb tree-toggle" :class="{ active: showTree }" @click="showTree = !showTree">
        {{ showTree ? '✕ Árbol de tópicos' : '⌗ Árbol de tópicos' }}
      </button>

      <!-- Perfiles de desarrollador: capacidad repo-wide -->
      <button class="crumb tree-toggle" :class="{ active: showDevs }" @click="showDevs = !showDevs">
        {{ showDevs ? '✕ Perfiles' : '◍ Perfiles' }}
      </button>

      <!-- Único control que cambia el lienzo central: mapa ↔ cluster ↔ colaboración -->
      <div class="center-toggle">
        <button :class="{ on: store.centerView === 'map' }" @click="store.setCenterView('map')">
          Mapa
        </button>
        <button
          :class="{ on: store.centerView === 'cluster' }"
          :disabled="!hasCluster"
          @click="store.setCenterView('cluster')"
        >
          Cluster
        </button>
        <button
          :class="{ on: store.centerView === 'collab' }"
          :disabled="!hasCluster"
          @click="store.setCenterView('collab')"
        >
          Colaboración
        </button>
      </div>

      <div class="search-box">
        <input
          v-model="store.searchQuery"
          type="text"
          :disabled="!hasCluster"
          :placeholder="hasCluster ? 'Buscar bug (summary, ID, kw)...' : 'Buscar bug (abre un cluster)'"
          class="search-input"
        />
        <button v-if="store.searchQuery" class="clear-search" @click="store.searchQuery = ''">✕</button>
      </div>

      <div class="meta">
        <template v-if="store.points">
          <span class="stat-pill">{{ store.clusters.length }} clusters</span>
          <span class="stat-pill">{{ store.points.bug_id.length.toLocaleString() }} bugs</span>
        </template>
        <button class="theme-toggle" :title="isLight ? 'Tema oscuro' : 'Tema claro'" @click="toggleTheme">
          {{ isLight ? '☾' : '☀' }}
        </button>
      </div>

      <div v-if="store.loading" class="loader"><span class="spinner" /><span>Cargando…</span></div>
      <div v-if="store.error" class="error-msg">{{ store.error }}</div>
    </header>

    <div class="main">
      <!-- Armazón fijo de tres columnas (ver doc/layout-variantes-mockups.html):
           riel izq (personas) | CENTRO (lienzo arriba + detalle de la incidencia
           abajo) | riel der (tópicos). Las tres columnas existen desde el primer
           render, con o sin cluster abierto: los paneles sin datos muestran su
           marcador de posición en vez de desaparecer, de modo que abrir un
           cluster o una incidencia no reacomoda nada. -->
      <div class="workspace">
        <!-- RIEL IZQUIERDO · personas/repo -->
        <aside class="rail rail-left">
          <div class="rail-block">
            <ClusterOverview v-if="hasCluster" />
            <p v-else class="empty">
              Sin cluster abierto. Haz clic en una zona del mapa para ver su tamaño y
              quiénes lo sostienen.
            </p>
          </div>
          <div class="rail-block grow scroll">
            <RecommendPanel
              v-if="store.selectedBug"
              embedded
              :recommendation="store.recommendations"
              @select-bug="(id: number) => store.selectBug(id)"
            />
            <p v-else class="empty">
              Sonda de predicción. Abre una incidencia para ver los candidatos, su
              evidencia y el contraste con el cerrador real.
            </p>
          </div>
        </aside>

        <!-- CENTRO · lienzo (mapa ↔ cluster ↔ colaboración) + detalle de la incidencia -->
        <div class="center">
          <div class="center-canvas">
            <GraphCanvas
              v-if="store.centerView === 'map'"
              :graph="mapGraph"
              mode="map"
              class="fill"
              @click-node="handleMapNodeClick"
              @hover-node="handleNodeHover"
              @click-stage="handleMapStageClick"
            />
            <GraphCanvas
              v-else-if="store.centerView === 'cluster'"
              :graph="clusterSigmaGraph"
              mode="cluster"
              class="fill"
              @click-node="handleClusterNodeClick"
              @click-stage="closeBug"
            />
            <CollaborationGraph v-else class="fill" />

            <!-- Filtro por estado (solo grafo del cluster): mostrar abiertos/cerrados -->
            <div v-if="store.centerView === 'cluster'" class="status-filter">
              <button :class="{ on: store.statusFilter === 'all' }" @click="store.statusFilter = 'all'">
                Todos
              </button>
              <button
                class="open"
                :class="{ on: store.statusFilter === 'open' }"
                @click="store.statusFilter = store.statusFilter === 'open' ? 'all' : 'open'"
              >
                ● Abiertos <b>{{ statusCounts.open }}</b>
              </button>
              <button
                class="closed"
                :class="{ on: store.statusFilter === 'closed' }"
                @click="store.statusFilter = store.statusFilter === 'closed' ? 'all' : 'closed'"
              >
                ● Cerrados <b>{{ statusCounts.closed }}</b>
              </button>
            </div>

            <!-- Filtro por componente/subsistema (solo grafo del cluster) -->
            <div v-if="store.centerView === 'cluster' && componentCounts.length > 1" class="component-filter">
              <button
                v-for="[name, count] in componentCounts"
                :key="name"
                :class="{ on: store.componentFilter.has(name) }"
                :title="`Filtrar por ${name}`"
                @click="toggleComponentFilter(name)"
              >
                {{ name }} <b>{{ count }}</b>
              </button>
            </div>
          </div>
          <!-- El detalle tiene su sitio reservado siempre: seleccionar una
               incidencia lo rellena, no lo hace aparecer. -->
          <section class="center-detail">
            <BugDetail v-if="store.selectedBug" @close="closeBug" />
            <p v-else class="empty center-empty">
              Detalle de la incidencia: resumen, historia y comentarios. Haz clic en un
              nodo del grafo del cluster para abrirla aquí.
            </p>
          </section>
        </div>

        <!-- RIEL DERECHO · mapa de clusters + tópicos -->
        <aside class="rail rail-right">
          <div class="rail-block">
            <h4 class="rail-h">Mapa de clusters <small>· clic para cambiar</small></h4>
            <!-- Mientras el mapa ocupa el lienzo central no se duplica el
                 renderizador: el bloque conserva su alto y solo cede el turno. -->
            <div class="rail-map">
              <GraphCanvas
                v-if="store.centerView !== 'map'"
                :graph="mapGraph"
                mode="map"
                class="fill"
                @click-node="handleMapNodeClick"
                @click-stage="handleMapStageClick"
              />
              <p v-else class="empty map-ceded">El mapa está en el lienzo central.</p>
            </div>
          </div>
          <div class="rail-block grow">
            <WordcloudTabs v-if="hasCluster" />
            <p v-else class="empty">
              Términos distintivos del cluster, de la incidencia y de sus autores.
            </p>
          </div>
          <div class="rail-block grow">
            <h4 class="rail-h">Árbol del cluster</h4>
            <div class="rail-scroll">
              <DendrogramTree
                v-if="store.dendrogram"
                :key="`dendro-${store.selectedClusterId}`"
                :tree="store.dendrogram"
                :cluster-id="store.selectedClusterId"
              />
              <p v-else class="empty">Jerarquía interna del cluster abierto.</p>
            </div>
          </div>
        </aside>
      </div>
    </div>

    <!-- Panel árbol de tópicos global: se desliza SOBRE el armazón, no lo altera -->
    <Transition name="tree-slide">
      <aside v-if="showTree" class="cluster-tree">
        <ClusterTreePanel @select="onTreeSelect" />
      </aside>
    </Transition>

    <!-- Panel perfiles de desarrollador (lado izquierdo, también superpuesto) -->
    <Transition name="devs-slide">
      <aside v-if="showDevs" class="dev-rail">
        <DeveloperProfile @close="showDevs = false" @select-cluster="onDevSelectCluster" />
      </aside>
    </Transition>

    <!-- Preview de cluster al pasar el cursor (mientras no hay cluster abierto) -->
    <Transition name="panel">
      <div
        v-if="!hasCluster && hoveredClusterPreview"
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
            {{ store.clusters.find((c) => c.cluster_id === hoveredClusterPreview.cluster_id)?.size }} bugs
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
            >{{ t.word }}</span>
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
          <div v-else style="color:#6b7280;font-size:12px">sin bugs cerrados registrados</div>
        </div>
      </div>
    </Transition>

    <footer class="legend">
      <span class="legend-hint">
        {{ store.centerView === 'map'
          ? 'Cada punto es un bug · color = cluster · clic en una zona para explorarla'
          : store.centerView === 'collab'
            ? 'Nodos = desarrolladores del cluster · flechas = asignatario → cerrador'
            : 'Clic en un bug (árbol o grafo) para inspeccionarlo · Esc para volver' }}
      </span>
      <!-- La marca solo tiene sentido mientras se ve el mapa completo -->
      <span v-if="store.centerView === 'map' && store.hiddenTopics.size" class="legend-hidden">
        <i /> {{ store.hiddenTopics.size }} tema{{ store.hiddenTopics.size === 1 ? '' : 's' }} con
        concentración oculta por el campo
      </span>
    </footer>
  </div>
</template>

<style scoped>
.explorer {
  display: flex;
  flex-direction: column;
  height: 100vh;
  background: var(--c-bg);
  color: var(--c-tx);
  font-family: Inter, system-ui, sans-serif;
  position: relative;
}
.topbar {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 0 20px;
  height: 48px;
  background: var(--c-panel);
  border-bottom: 1px solid var(--c-line);
  flex-shrink: 0;
}
.brand { display: flex; align-items: center; gap: 8px; }
.brand-dot { width: 8px; height: 8px; border-radius: 50%; background: #6366f1; box-shadow: 0 0 6px #6366f180; }
.brand-name { font-size: 13px; font-weight: 600; letter-spacing: 0.2px; }
.sep-v { width: 1px; height: 18px; background: var(--c-line); }
.breadcrumb { display: flex; align-items: center; gap: 6px; }
.crumb {
  background: none; border: none; color: var(--c-mut); font-size: 13px; cursor: pointer;
  padding: 4px 8px; border-radius: 4px; transition: color 0.15s, background 0.15s;
}
.crumb:hover:not(:disabled) { color: #6366f1; background: var(--c-hover); }
.crumb-current { color: var(--c-tx2); cursor: default; }
.crumb:disabled { cursor: default; }
/* Miga sin selección todavía: ocupa su sitio pero no compite por la atención */
.crumb-empty { color: var(--c-dim2); }
.sep { color: var(--c-dim2); }
.tree-toggle { border: 1px solid var(--c-line2); color: var(--c-tx2); border-radius: 6px; padding: 5px 12px; margin-left: 8px; font-size: 12px; }
.tree-toggle.active { border-color: #6366f1; color: #c7ccff; }
.tree-toggle:hover { background: var(--c-hover); color: #a5b4fc; }
.meta { margin-left: auto; display: flex; align-items: center; gap: 6px; }
.stat-pill { font-size: 11px; color: var(--c-mut); background: var(--c-line); padding: 2px 8px; border-radius: 999px; border: 1px solid var(--c-line2); }
.theme-toggle { background: var(--c-line); border: 1px solid var(--c-line2); color: var(--c-tx2); cursor: pointer; width: 26px; height: 26px; border-radius: 7px; font-size: 14px; line-height: 1; display: grid; place-items: center; transition: background 0.15s, color 0.15s; }
.theme-toggle:hover { background: var(--c-hover); color: var(--c-tx); }
.loader { display: flex; align-items: center; gap: 6px; font-size: 12px; color: #6366f1; }
.spinner { width: 12px; height: 12px; border: 2px solid #6366f1; border-top-color: transparent; border-radius: 50%; animation: spin 0.7s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
.error-msg { font-size: 12px; color: #fc5c65; }

.search-box { position: relative; display: flex; align-items: center; margin-left: 12px; width: 260px; }
.search-input { width: 100%; height: 28px; background: var(--c-bg); border: 1px solid var(--c-line2); border-radius: 6px; padding: 0 26px 0 10px; font-size: 12px; color: var(--c-tx2); }
.search-input:focus { outline: none; border-color: #6366f1; box-shadow: 0 0 0 2px rgba(99,102,241,0.25); background: var(--c-panel); }
.search-input:disabled { color: var(--c-dim2); cursor: default; }
.clear-search { position: absolute; right: 8px; background: none; border: none; color: var(--c-mut); cursor: pointer; font-size: 10px; }

.main { display: flex; flex-direction: column; flex: 1; overflow: hidden; }

/* ── Layout A+C, invariante ─────────────────────────────────────────────────────
   Riel izq (personas, toda altura) | centro (lienzo arriba + detalle abajo) |
   riel der (tópicos). Las tres columnas y sus bloques conservan su geometría
   con o sin cluster abierto; lo único que cambia es su contenido. */
.workspace { position: relative; flex: 1; min-height: 0; overflow: hidden; display: flex; }

/* Marcador de posición de un panel todavía sin datos */
.empty {
  margin: 0; font-size: 12px; line-height: 1.5; color: var(--c-dim2);
  border: 1px dashed var(--c-line2); border-radius: 8px; padding: 12px;
}
.center-empty { margin: 16px; }

.rail {
  display: flex; flex-direction: column; min-height: 0; flex-shrink: 0;
  background: var(--c-bg2); overflow: hidden;
}
.rail-left { width: 320px; border-right: 1px solid var(--c-line); }
.rail-right { width: 420px; border-left: 1px solid var(--c-line); }
.rail-block { padding: 12px 12px; display: flex; flex-direction: column; min-height: 0; }
.rail-block + .rail-block { border-top: 1px solid var(--c-line); }
.rail-block.grow { flex: 1; }
.rail-block.scroll { overflow: auto; }
.rail-h { margin: 0 0 7px; font-size: 10px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.4px; color: var(--c-mut); flex-shrink: 0; }
.rail-h small { font-weight: 500; text-transform: none; letter-spacing: 0; color: var(--c-dim2); }
.rail-scroll { flex: 1; min-height: 0; overflow: auto; }
/* Mini-mapa de clusters acoplado en el riel derecho */
.rail-map { height: 200px; position: relative; border: 1px solid var(--c-line); border-radius: 8px; overflow: hidden; background: var(--c-bg); }
.map-ceded { border: none; display: grid; place-items: center; height: 100%; text-align: center; }

/* Centro: grafo (arriba) + detalle del bug (abajo, solo bajo el grafo) */
.center { flex: 1; min-width: 0; display: flex; flex-direction: column; min-height: 0; }
.center-canvas { flex: 1.4; min-height: 0; position: relative; }

/* Filtro por estado, flotante sobre el grafo del cluster */
.status-filter {
  position: absolute; top: 10px; left: 10px; z-index: 6;
  display: flex; gap: 4px;
  background: var(--c-panel-a); border: 1px solid var(--c-line2); border-radius: 8px;
  padding: 3px; backdrop-filter: blur(4px);
}
.status-filter button {
  background: none; border: none; color: var(--c-mut); font-size: 11px; cursor: pointer;
  padding: 4px 9px; border-radius: 6px; transition: color 0.15s, background 0.15s;
  display: flex; align-items: center; gap: 4px;
}
.status-filter button b { color: var(--c-tx2); font-weight: 700; }
.status-filter button:hover { background: var(--c-hover); color: var(--c-tx2); }
.status-filter button.open { color: #6b7b8c; }
.status-filter button.closed { color: #6b7b8c; }
.status-filter button.open.on { background: rgba(52, 211, 153, 0.14); color: #34d399; }
.status-filter button.closed.on { background: rgba(192, 132, 252, 0.14); color: #c084fc; }
.status-filter button.on:not(.open):not(.closed) { background: var(--c-hover); color: var(--c-tx2); }

/* Filtro por componente, debajo del filtro de estado. Multi-selección (AND con
   el de estado): cada pill se prende/apaga sin excluir a las demás. */
.component-filter {
  position: absolute; top: 46px; left: 10px; z-index: 6; max-width: calc(100% - 20px);
  display: flex; flex-wrap: wrap; gap: 4px;
  background: var(--c-panel-a); border: 1px solid var(--c-line2); border-radius: 8px;
  padding: 3px; backdrop-filter: blur(4px);
}
.component-filter button {
  background: none; border: none; color: var(--c-mut); font-size: 11px; cursor: pointer;
  padding: 4px 9px; border-radius: 6px; transition: color 0.15s, background 0.15s;
  display: flex; align-items: center; gap: 4px; white-space: nowrap;
}
.component-filter button b { color: var(--c-tx2); font-weight: 700; }
.component-filter button:hover { background: var(--c-hover); color: var(--c-tx2); }
.component-filter button.on { background: rgba(99, 102, 241, 0.16); color: #818cf8; }
.component-filter button.on b { color: #818cf8; }
.center-detail { flex: 1; min-height: 0; border-top: 1px solid var(--c-line2); overflow: hidden; }
.fill { width: 100%; height: 100%; }

/* Toggle del centro (topbar) */
.center-toggle { display: flex; gap: 0; border: 1px solid var(--c-line2); border-radius: 7px; overflow: hidden; margin-left: 8px; }
.center-toggle button {
  background: none; border: none; color: var(--c-mut); font-size: 12px; cursor: pointer; padding: 5px 12px;
  transition: color 0.15s, background 0.15s;
}
.center-toggle button:hover:not(:disabled) { color: #a5b4fc; }
.center-toggle button.on { background: rgba(56,189,248,0.12); color: #7dd3fc; }
.center-toggle button:disabled { color: var(--c-dim2); cursor: default; }


.cluster-tree {
  position: absolute; top: 48px; right: 0; bottom: 0; width: 400px; z-index: 20;
  border-left: 1px solid var(--c-line); box-shadow: -8px 0 24px rgba(0,0,0,0.35); overflow: hidden;
}
.tree-slide-enter-active, .tree-slide-leave-active { transition: transform 0.22s ease, opacity 0.22s ease; }
.tree-slide-enter-from, .tree-slide-leave-to { transform: translateX(20px); opacity: 0; }

.dev-rail {
  position: absolute; top: 48px; left: 0; bottom: 0; width: 380px; z-index: 20;
  border-right: 1px solid var(--c-line); box-shadow: 8px 0 24px rgba(0,0,0,0.35); overflow: hidden;
}
.devs-slide-enter-active, .devs-slide-leave-active { transition: transform 0.22s ease, opacity 0.22s ease; }
.devs-slide-enter-from, .devs-slide-leave-to { transform: translateX(-20px); opacity: 0; }

.legend { height: 36px; display: flex; align-items: center; gap: 16px; padding: 0 20px; background: var(--c-panel); border-top: 1px solid var(--c-line); flex-shrink: 0; }
.legend-hint { font-size: 12px; color: var(--c-dim2); margin-left: auto; }
.legend-hidden { display: flex; align-items: center; gap: 6px; font-size: 11px; color: #f59e0b; }
.legend-hidden i { width: 9px; height: 9px; border-radius: 50%; border: 1.6px dashed #f59e0b; display: inline-block; }

.cluster-preview-card {
  position: fixed; top: 64px; right: 16px; width: 340px; background: var(--c-panel); border: 1px solid var(--c-line2);
  border-radius: 12px; box-shadow: 0 8px 40px rgba(0,0,0,0.55); display: flex; flex-direction: column; padding: 16px; gap: 12px; z-index: 40;
}
.preview-header { display: flex; align-items: center; justify-content: space-between; }
.preview-header .title { display: flex; align-items: center; gap: 8px; }
.icon-dot { width: 8px; height: 8px; border-radius: 50%; }
.cluster-preview-card h3 { margin: 0; font-size: 14px; font-weight: 600; }
.size-pill { background: rgba(99,102,241,0.12); border: 1px solid rgba(99,102,241,0.25); color: #818cf8; font-size: 11px; font-weight: 600; padding: 2px 8px; border-radius: 999px; }
.preview-section { display: flex; flex-direction: column; gap: 6px; }
.preview-section h4 { margin: 0; font-size: 9px; font-weight: 700; color: var(--c-mut); text-transform: uppercase; letter-spacing: 0.5px; }
.preview-words { display: flex; flex-wrap: wrap; gap: 4px; }
.word-capsule { font-size: 10px; color: var(--c-tx2); background: var(--c-line); border: 1px solid var(--c-line2); border-radius: 4px; padding: 2px 6px; }
.preview-list { display: flex; flex-direction: column; gap: 5px; }
.preview-item { display: flex; align-items: center; justify-content: space-between; font-size: 11px; }
.item-name { color: var(--c-tx); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 220px; }
.item-count { color: #818cf8; font-weight: 700; font-size: 10px; }
.divider { height: 1px; background: var(--c-line); }
.panel-enter-active, .panel-leave-active { transition: transform 0.22s ease, opacity 0.22s ease; }
.panel-enter-from, .panel-leave-to { transform: translateX(100%); opacity: 0; }
</style>
