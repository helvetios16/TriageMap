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
  // Señales de GitHub (sólo /api/report/{id})
  author_assoc?: string | null // rol del reporter: MEMBER / CONTRIBUTOR / NONE
  closer?: string | null // quién cerró el issue
  state_reason?: string | null // completed / not_planned / reopened / duplicate
  ttr_days?: number | null // tiempo de resolución (días)
  reactions?: number | null
  milestone?: string | null
  assignees?: string[]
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
  role?: string | null // author_assoc: MEMBER / CONTRIBUTOR / NONE…
  reactions?: number | null
}

export interface CollabNode {
  login: string
  role: string | null
  activity: number
  closed: number
}
export interface CollabEdge {
  source: string
  target: string
  weight: number
}
// Reasignación: asignatario nominal != cerrador real del mismo bug (PI3).
export interface CollabHandoff {
  assignee: string
  closer: string
  count: number
  bugs: number[]
}
export interface ClusterCollaboration {
  nodes: CollabNode[]
  edges: CollabEdge[]
  handoffs: CollabHandoff[]
}

export interface TimelineEvent {
  ts: string
  kind: string // opened/assigned/unassigned/reopened/closed/labeled/unlabeled
  actor: string | null
  subject: string | null
  detail: string | null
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

// Cerrador real (ground truth), aparte del ranking, para el contraste.
export interface ActualCloser {
  developer: string
  rank: number | null // posición 1-based en el ranking s_d completo; null si sin evidencia
  in_top_k: boolean
  cluster_share: number // cuota de cierres del cerrador en el cluster
  cluster_closed: number
}

// Línea base fija: lo que propondría la sola frecuencia de cierres, sin leer el
// texto. Es idéntica para toda incidencia; sirve para ver cuánto del acierto del
// modelo es señal semántica y cuánto es el reparto del trabajo que ya venía dado.
export interface BaselineDev {
  developer: string
  closed: number
  share: number
  also_in_model: boolean
}

export interface BaselineContrast {
  developers: BaselineDev[]
  total_closes: number
  overlap: number // nombres compartidos entre la línea base y el top-k del modelo
  closer_rank: number | null // posición del cerrador real en la línea base
}

export interface TriageRecommendation {
  bug_id: number
  considered: number
  candidates: RecommendedDev[]
  actual_closer?: ActualCloser | null
  baseline?: BaselineContrast | null
}

// Concentración del tema frente a la del subsistema que lo contiene.
export interface TopicConcentration {
  cluster_id: number
  n_closed: number
  n_labeled: number
  top_closer: string | null
  topic_share: number
  dominant_component: string | null
  component_share: number
  component_closes: number
  purity: number
  transversal: boolean
  hidden: boolean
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

// ---- v2: tópicos semánticos, c-TF-IDF y perfiles de capacidad ----
export interface TopicNode {
  id: number
  parent: number | null
  height: number
  count: number
  cluster_id: number | null
  label: string | null
}

export interface ClusterTerm {
  word: string
  weight: number
}

export interface ClusterDeveloper {
  developer: string
  fixed_count: number
}

export interface UserProfile {
  user: string
  n_resolved: number
  top_topics: Record<string, number>
  top_components: Record<string, number>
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
  getClusterCollaboration: (id: number) =>
    get<ClusterCollaboration>(`/graph/cluster/${id}/collaboration`),
  getClusterPreview: (id: number) => get<ClusterPreview>(`/graph/cluster/${id}/preview`),
  getClusterWordcloud: (id: number) => get<WordCount[]>(`/graph/cluster/${id}/wordcloud`),
  getBug: (id: number) => get<BugNode>(`/report/${id}`),
  getWordcloud: (id: number) => get<WordCount[]>(`/wordcloud/${id}`),
  getAuthorWordcloud: (id: number) => get<WordCount[]>(`/wordcloud/author/${id}`),
  getDendrogram: (id: number) => get<Dendrogram>(`/graph/cluster/${id}/dendrogram`),
  getFeatures: (id: number) => get<TfidfTerm[]>(`/report/${id}/features`),
  getRecommendations: (id: number) => get<TriageRecommendation>(`/report/${id}/recommend`),
  getComments: (id: number) => get<BugComment[]>(`/report/${id}/comments`),
  getTimeline: (id: number) => get<TimelineEvent[]>(`/report/${id}/timeline`),
  // v2
  getTopicTree: () => get<TopicNode[]>('/topics/tree'),
  getClusterTerms: (id: number) => get<ClusterTerm[]>(`/topics/cluster/${id}/terms`),
  getAggregatedTerms: (ids: number[]) =>
    get<ClusterTerm[]>(`/topics/terms-agg?clusters=${ids.join(',')}`),
  getClusterDevelopers: (id: number) => get<ClusterDeveloper[]>(`/topics/cluster/${id}/developers`),
  getDevelopers: (limit = 50) => get<UserProfile[]>(`/topics/developers?limit=${limit}`),
  getConcentration: () => get<TopicConcentration[]>('/topics/concentration'),
}
