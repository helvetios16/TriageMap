import { ref, computed } from 'vue'
import { defineStore } from 'pinia'
import {
  api,
  type ClusterSummary,
  type ClusterGraph,
  type BugNode,
  type WordCount,
  type TfidfTerm,
  type BugComment,
  type TimelineEvent,
  type ClusterCollaboration,
  type TriageRecommendation,
  type SemanticPoints,
  type Dendrogram,
  type TopicConcentration,
} from '@/api'

export type ViewMode = 'clusters' | 'cluster'
export type CenterView = 'map' | 'cluster' | 'collab'

export const useGraphStore = defineStore('graph', () => {
  const clusters = ref<ClusterSummary[]>([])
  const points = ref<SemanticPoints | null>(null)
  const clusterGraph = ref<ClusterGraph | null>(null)
  const selectedBug = ref<BugNode | null>(null)
  const wordcloud = ref<WordCount[]>([])
  const features = ref<TfidfTerm[]>([])
  const recommendations = ref<TriageRecommendation | null>(null)
  const clusterWordcloud = ref<WordCount[]>([])
  const dendrogram = ref<Dendrogram | null>(null)
  const authorWordcloud = ref<WordCount[]>([])
  const comments = ref<BugComment[]>([])
  const timeline = ref<TimelineEvent[]>([])
  // Lienzo central: mapa semántico ↔ grafo del cluster ↔ red de colaboración.
  // El armazón de la pantalla no cambia nunca; lo único que cambia es qué se
  // dibuja en el centro, y eso lo decide este único estado.
  const centerView = ref<CenterView>('map')
  const collaboration = ref<ClusterCollaboration | null>(null)
  const collabLoading = ref(false)
  const selectedDev = ref<string | null>(null)
  // Filtro de estado en el grafo del cluster: todos / abiertos / cerrados
  const statusFilter = ref<'all' | 'open' | 'closed'>('all')
  // Filtro por componente/subsistema en el grafo del cluster: vacío = todos
  const componentFilter = ref<Set<string>>(new Set())
  const hoveredWord = ref<{ word: string; color: string } | null>(null)
  const commentFilterWord = ref<string | null>(null)
  const hoveredKeyword = ref<string | null>(null)
  const searchQuery = ref('')
  const commentsLoading = ref(false)
  const viewMode = ref<ViewMode>('clusters')
  const selectedClusterId = ref<number | null>(null)
  const loading = ref(false)
  const error = ref<string | null>(null)

  // Enfoque/realce en el mapa de clusters + señal de cámara para sigma
  const highlightedClusters = ref<Set<number>>(new Set())
  const primaryCluster = ref<number | null>(null)
  const focusSignal = ref<{ key: string; ratio: number; nonce: number } | null>(null)
  let focusNonce = 0
  // Grupo (hover de una rama interna del árbol): clusters hijos resaltados juntos
  const groupClusters = ref<Set<number>>(new Set())

  // Concentración por tema frente a su subsistema. Se carga una vez, porque no
  // depende de la navegación: es una propiedad del corpus, no de la selección.
  const concentration = ref<Map<number, TopicConcentration>>(new Map())
  const hiddenTopics = computed(
    () => new Set([...concentration.value.values()].filter((c) => c.hidden).map((c) => c.cluster_id)),
  )
  function concentrationOf(cid: number | null): TopicConcentration | null {
    return cid == null ? null : (concentration.value.get(cid) ?? null)
  }
  async function loadConcentration() {
    if (concentration.value.size) return
    try {
      const rows = await api.getConcentration()
      concentration.value = new Map(rows.map((r) => [r.cluster_id, r]))
    } catch {
      // Dataset sin cerrador registrado (p. ej. Mozilla): el diagnóstico no aplica
      // y la interfaz sigue funcionando sin las marcas.
      concentration.value = new Map()
    }
  }

  async function loadClusters() {
    loading.value = true
    error.value = null
    searchQuery.value = ''
    try {
      clusters.value = await api.getClusters()
      viewMode.value = 'clusters'
      clusterGraph.value = null
      clusterWordcloud.value = []
      dendrogram.value = null
      selectedBug.value = null
      wordcloud.value = []
      authorWordcloud.value = []
      features.value = []
      recommendations.value = null
      selectedClusterId.value = null
    } catch {
      error.value = 'Error cargando clusters'
    } finally {
      loading.value = false
    }
  }

  // Vista inicial: mapa semántico (todos los bugs como nube de puntos)
  async function loadPoints() {
    loading.value = true
    error.value = null
    searchQuery.value = ''
    try {
      if (!points.value) {
        const [pts, cls] = await Promise.all([api.getPoints(), api.getClusters()])
        points.value = pts
        clusters.value = cls
      }
      viewMode.value = 'clusters'
      centerView.value = 'map'
      collaboration.value = null
      selectedDev.value = null
      clusterGraph.value = null
      clusterWordcloud.value = []
      dendrogram.value = null
      selectedBug.value = null
      wordcloud.value = []
      authorWordcloud.value = []
      features.value = []
      recommendations.value = null
      selectedClusterId.value = null
    } catch {
      error.value = 'Error cargando el mapa semántico'
    } finally {
      loading.value = false
    }
  }

  async function loadCluster(id: number) {
    loading.value = true
    error.value = null
    searchQuery.value = ''
    try {
      selectedClusterId.value = id
      const [graph, wc, dendro] = await Promise.all([
        api.getCluster(id),
        // Nube del cluster por c-TF-IDF (términos distintivos); si no hay tablas v2,
        // cae a la nube de frecuencia cruda.
        api
          .getClusterTerms(id)
          .then((ts) => ts.map((t) => ({ word: t.word, count: t.weight })))
          .catch(() => api.getClusterWordcloud(id)),
        api.getDendrogram(id).catch(() => null),
      ])
      clusterGraph.value = graph
      clusterWordcloud.value = wc
      dendrogram.value = dendro
      viewMode.value = 'cluster'
      centerView.value = 'cluster'
      collaboration.value = null
      selectedDev.value = null
      statusFilter.value = 'all'
      componentFilter.value = new Set()
      selectedBug.value = null
      wordcloud.value = []
      authorWordcloud.value = []
      features.value = []
      recommendations.value = null
    } catch {
      error.value = `Error cargando cluster ${id}`
    } finally {
      loading.value = false
    }
  }

  async function selectBug(id: number) {
    loading.value = true
    error.value = null
    comments.value = []
    timeline.value = []
    commentFilterWord.value = null
    hoveredKeyword.value = null
    try {
      const [bug, wc, authorWc, feats, recs, tl] = await Promise.all([
        api.getBug(id),
        api.getWordcloud(id),
        api.getAuthorWordcloud(id).catch(() => []),
        api.getFeatures(id),
        api.getRecommendations(id),
        api.getTimeline(id).catch(() => []),
      ])
      selectedBug.value = bug
      wordcloud.value = wc
      authorWordcloud.value = authorWc
      features.value = feats
      recommendations.value = recs
      timeline.value = tl
    } catch {
      error.value = `Error cargando bug ${id}`
    } finally {
      loading.value = false
    }
  }

  async function loadComments(id: number) {
    commentsLoading.value = true
    try {
      comments.value = await api.getComments(id)
    } catch {
      error.value = `Error cargando comentarios del bug ${id}`
    } finally {
      commentsLoading.value = false
    }
  }

  async function loadClusterPreview(id: number) {
    return await api.getClusterPreview(id)
  }

  function requestFocus(nodeKey: string, ratio = 0.18) {
    focusSignal.value = { key: nodeKey, ratio, nonce: ++focusNonce }
  }

  // Árbol de clusters: enfocar un cluster en el mapa (acercar cámara + resaltar
  // ese cluster y sus vecinos más cercanos por centroide, atenuando el resto).
  function focusCluster(id: number) {
    const target = clusters.value.find((c) => c.cluster_id === id)
    if (!target) return
    const near = [...clusters.value]
      .map((c) => ({ id: c.cluster_id, d: (c.x - target.x) ** 2 + (c.y - target.y) ** 2 }))
      .sort((a, b) => a.d - b.d)
      .slice(0, 7)
      .map((c) => c.id)
    primaryCluster.value = id
    highlightedClusters.value = new Set(near)
    // nodo representativo: bug del cluster más cercano a su centroide
    const p = points.value
    let rep: string | null = null
    let best = Infinity
    if (p) {
      for (let i = 0; i < p.bug_id.length; i++) {
        if (p.cluster_id[i] !== id) continue
        const d = ((p.x[i] ?? 0) - target.x) ** 2 + ((p.y[i] ?? 0) - target.y) ** 2
        if (d < best) {
          best = d
          rep = String(p.bug_id[i])
        }
      }
    }
    if (rep) requestFocus(rep, 0.18)
  }

  // Al abrir un cluster, el mapa pasa a ser un minimapa de contexto: solo se
  // resalta el cluster activo y se atenúa el resto. NO se hace zoom de cámara
  // (en un overview se quiere ver el mapa completo con el cluster destacado).
  function spotlightCluster(id: number) {
    primaryCluster.value = id
    highlightedClusters.value = new Set([id])
  }

  function clearClusterFocus() {
    primaryCluster.value = null
    highlightedClusters.value = new Set()
  }

  function setGroup(ids: number[]) {
    groupClusters.value = new Set(ids)
  }
  function clearGroup() {
    groupClusters.value = new Set()
  }

  // Vecinos del bug seleccionado SEGÚN EL ÁRBOL (dendrograma): las K hojas con
  // menor distancia cofenética (las que se fusionan con él a menor altura).
  const TREE_NEIGHBORS_K = 10
  const treeNeighbors = computed<Set<number>>(() => {
    const dendro = dendrogram.value
    const bug = selectedBug.value
    if (!dendro || !bug) return new Set()
    const parent = new Map<number, number | null>()
    const height = new Map<number, number>()
    const leafByBug = new Map<number, number>()
    for (const n of dendro.nodes) {
      parent.set(n.id, n.parent)
      height.set(n.id, n.height)
      if (n.bug_id != null) leafByBug.set(n.bug_id, n.id)
    }
    const selfLeaf = leafByBug.get(bug.bug_id)
    if (selfLeaf == null) return new Set()
    // ancestros del bug seleccionado con su altura
    const ancSelf = new Map<number, number>()
    let cur: number | null | undefined = selfLeaf
    while (cur != null) {
      ancSelf.set(cur, height.get(cur) ?? 0)
      cur = parent.get(cur)
    }
    // cofenética = altura del ancestro común más bajo (LCA)
    const dists: { bug: number; d: number }[] = []
    for (const [bugId, leaf] of leafByBug) {
      if (bugId === bug.bug_id) continue
      let c: number | null | undefined = leaf
      while (c != null) {
        const h = ancSelf.get(c)
        if (h !== undefined) {
          dists.push({ bug: bugId, d: h })
          break
        }
        c = parent.get(c)
      }
    }
    dists.sort((a, b) => a.d - b.d)
    return new Set(dists.slice(0, TREE_NEIGHBORS_K).map((x) => x.bug))
  })

  // Centro: alternar mapa ↔ grafo del cluster ↔ red de colaboración (carga perezosa)
  async function setCenterView(v: CenterView) {
    centerView.value = v
    if (v === 'collab' && !collaboration.value && selectedClusterId.value != null) {
      collabLoading.value = true
      try {
        collaboration.value = await api.getClusterCollaboration(selectedClusterId.value)
      } catch {
        error.value = 'Error cargando la red de colaboración'
      } finally {
        collabLoading.value = false
      }
    }
  }
  function selectDev(login: string | null) {
    selectedDev.value = login
  }

  function clearSelectedBug() {
    selectedBug.value = null
    wordcloud.value = []
    authorWordcloud.value = []
    features.value = []
    recommendations.value = null
    comments.value = []
    timeline.value = []
    commentFilterWord.value = null
    hoveredKeyword.value = null
  }

  return {
    clusters,
    points,
    clusterGraph,
    selectedBug,
    wordcloud,
    features,
    recommendations,
    clusterWordcloud,
    dendrogram,
    authorWordcloud,
    comments,
    timeline,
    centerView,
    collaboration,
    collabLoading,
    selectedDev,
    statusFilter,
    componentFilter,
    setCenterView,
    selectDev,
    commentsLoading,
    hoveredWord,
    commentFilterWord,
    hoveredKeyword,
    searchQuery,
    viewMode,
    selectedClusterId,
    loading,
    error,
    highlightedClusters,
    primaryCluster,
    focusSignal,
    groupClusters,
    concentration,
    hiddenTopics,
    concentrationOf,
    loadConcentration,
    setGroup,
    clearGroup,
    treeNeighbors,
    loadClusters,
    loadPoints,
    loadCluster,
    selectBug,
    loadComments,
    clearSelectedBug,
    loadClusterPreview,
    focusCluster,
    spotlightCluster,
    clearClusterFocus,
    requestFocus,
  }
})
