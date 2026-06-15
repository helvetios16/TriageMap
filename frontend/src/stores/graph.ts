import { ref } from 'vue'
import { defineStore } from 'pinia'
import {
  api,
  type ClusterSummary,
  type ClusterGraph,
  type BugNode,
  type WordCount,
  type TfidfTerm,
  type BugComment,
  type TriageRecommendation,
  type SemanticPoints,
  type Dendrogram,
} from '@/api'

export type ViewMode = 'clusters' | 'cluster'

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
  const hoveredWord = ref<{ word: string; color: string } | null>(null)
  const commentFilterWord = ref<string | null>(null)
  const hoveredKeyword = ref<string | null>(null)
  const searchQuery = ref('')
  const commentsLoading = ref(false)
  const viewMode = ref<ViewMode>('clusters')
  const selectedClusterId = ref<number | null>(null)
  const loading = ref(false)
  const error = ref<string | null>(null)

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
        api.getClusterWordcloud(id),
        api.getDendrogram(id).catch(() => null),
      ])
      clusterGraph.value = graph
      clusterWordcloud.value = wc
      dendrogram.value = dendro
      viewMode.value = 'cluster'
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
    commentFilterWord.value = null
    hoveredKeyword.value = null
    try {
      const [bug, wc, authorWc, feats, recs] = await Promise.all([
        api.getBug(id),
        api.getWordcloud(id),
        api.getAuthorWordcloud(id).catch(() => []),
        api.getFeatures(id),
        api.getRecommendations(id),
      ])
      selectedBug.value = bug
      wordcloud.value = wc
      authorWordcloud.value = authorWc
      features.value = feats
      recommendations.value = recs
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

  function clearSelectedBug() {
    selectedBug.value = null
    wordcloud.value = []
    authorWordcloud.value = []
    features.value = []
    recommendations.value = null
    comments.value = []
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
    commentsLoading,
    hoveredWord,
    commentFilterWord,
    hoveredKeyword,
    searchQuery,
    viewMode,
    selectedClusterId,
    loading,
    error,
    loadClusters,
    loadPoints,
    loadCluster,
    selectBug,
    loadComments,
    clearSelectedBug,
    loadClusterPreview,
  }
})
