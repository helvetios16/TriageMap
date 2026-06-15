export interface ClusterSummary {
  cluster_id: number
  size: number
  x: number
  y: number
}

export interface BugNode {
  bug_id: number
  summary: string
  product: string | null
  component: string | null
  priority: string | null
  severity: string | null
  status: string | null
  resolution: string | null
  cluster_id: number
  x: number
  y: number
  // Extended fields — present only in /api/report/{id} responses
  version?: string | null
  creation_time?: string | null
  last_change_time?: string | null
  type?: string | null
  keywords?: string | null
  comment_count?: number | null
  creator?: string | null
  assigned_to?: string | null
  description?: string | null
}

export interface BugEdge {
  bug_id_a: number
  bug_id_b: number
  similarity: number
}

export interface ClusterGraph {
  nodes: BugNode[]
  edges: BugEdge[]
}

export interface WordCount {
  word: string
  count: number
}

export interface TfidfTerm {
  term: string
  weight: number
}

export interface BugComment {
  id: number
  creator: string | null
  time: string | null
  text: string | null
}

export interface RecEvidence {
  bug_id: number
  summary: string
  similarity: number
  last_change_time: string | null
}

export interface RecommendedDev {
  developer: string
  score: number
  raw_score: number
  fixed_count: number
  evidence: RecEvidence[]
}

export interface TriageRecommendation {
  bug_id: number
  considered: number
  candidates: RecommendedDev[]
}

export interface ClusterPreview {
  cluster_id: number
  top_components: { name: string; count: number }[]
  top_products: { name: string; count: number }[]
  top_words: string[]
}

export interface SemanticPoints {
  bug_id: number[]
  x: number[]
  y: number[]
  cluster_id: number[]
}

// Flat node list of a per-cluster hierarchical clustering (Ward).
// Leaves carry bug_id/summary; internal nodes carry merge height/count.
// Rebuild the tree in the client with d3.stratify().
export interface DendroFlatNode {
  id: number
  parent: number | null
  height: number
  count: number
  bug_id?: number
  summary?: string
}

export interface Dendrogram {
  n_leaves: number
  nodes: DendroFlatNode[]
}

async function get<T>(path: string): Promise<T> {
  const res = await fetch('/api' + path)
  if (!res.ok) throw new Error(`API ${res.status}: ${path}`)
  return res.json() as Promise<T>
}

export const api = {
  getClusters: () => get<ClusterSummary[]>('/graph/clusters'),
  getPoints: () => get<SemanticPoints>('/graph/points'),
  getCluster: (id: number) => get<ClusterGraph>(`/graph/cluster/${id}`),
  getClusterPreview: (id: number) => get<ClusterPreview>(`/graph/cluster/${id}/preview`),
  getClusterWordcloud: (id: number) => get<WordCount[]>(`/graph/cluster/${id}/wordcloud`),
  getBug: (id: number) => get<BugNode>(`/report/${id}`),
  getWordcloud: (id: number) => get<WordCount[]>(`/wordcloud/${id}`),
  getAuthorWordcloud: (id: number) => get<WordCount[]>(`/wordcloud/author/${id}`),
  getDendrogram: (id: number) => get<Dendrogram>(`/graph/cluster/${id}/dendrogram`),
  getFeatures: (id: number) => get<TfidfTerm[]>(`/report/${id}/features`),
  getRecommendations: (id: number) => get<TriageRecommendation>(`/report/${id}/recommend`),
  getComments: (id: number) => get<BugComment[]>(`/report/${id}/comments`),
}
