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

export interface BugComment {
  id: number
  creator: string | null
  time: string | null
  text: string | null
}

async function get<T>(path: string): Promise<T> {
  const res = await fetch('/api' + path)
  if (!res.ok) throw new Error(`API ${res.status}: ${path}`)
  return res.json() as Promise<T>
}

export const api = {
  getClusters: () => get<ClusterSummary[]>('/graph/clusters'),
  getCluster: (id: number) => get<ClusterGraph>(`/graph/cluster/${id}`),
  getBug: (id: number) => get<BugNode>(`/report/${id}`),
  getWordcloud: (id: number) => get<WordCount[]>(`/wordcloud/${id}`),
  getComments: (id: number) => get<BugComment[]>(`/report/${id}/comments`),
}
