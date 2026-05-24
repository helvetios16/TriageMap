import { ref } from 'vue'
import { defineStore } from 'pinia'
import { api, type ClusterSummary, type ClusterGraph, type BugNode, type WordCount, type BugComment } from '@/api'

export type ViewMode = 'clusters' | 'cluster'

export const useGraphStore = defineStore('graph', () => {
  const clusters = ref<ClusterSummary[]>([])
  const clusterGraph = ref<ClusterGraph | null>(null)
  const selectedBug = ref<BugNode | null>(null)
  const wordcloud = ref<WordCount[]>([])
  const comments = ref<BugComment[]>([])
  const hoveredWord = ref<{ word: string; color: string } | null>(null)
  const commentsLoading = ref(false)
  const viewMode = ref<ViewMode>('clusters')
  const selectedClusterId = ref<number | null>(null)
  const loading = ref(false)
  const error = ref<string | null>(null)

  async function loadClusters() {
    loading.value = true
    error.value = null
    try {
      clusters.value = await api.getClusters()
      viewMode.value = 'clusters'
      clusterGraph.value = null
      selectedBug.value = null
      wordcloud.value = []
      selectedClusterId.value = null
    } catch {
      error.value = 'Error cargando clusters'
    } finally {
      loading.value = false
    }
  }

  async function loadCluster(id: number) {
    loading.value = true
    error.value = null
    try {
      selectedClusterId.value = id
      clusterGraph.value = await api.getCluster(id)
      viewMode.value = 'cluster'
      selectedBug.value = null
      wordcloud.value = []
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
    try {
      const [bug, wc] = await Promise.all([api.getBug(id), api.getWordcloud(id)])
      selectedBug.value = bug
      wordcloud.value = wc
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

  function clearSelectedBug() {
    selectedBug.value = null
    wordcloud.value = []
    comments.value = []
  }

  return {
    clusters, clusterGraph, selectedBug, wordcloud, comments, commentsLoading,
    hoveredWord,
    viewMode, selectedClusterId, loading, error,
    loadClusters, loadCluster, selectBug, loadComments, clearSelectedBug,
  }
})
