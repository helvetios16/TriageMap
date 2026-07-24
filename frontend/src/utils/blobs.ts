// Geometría de los halos de CONTENCIÓN (envolvente convexa + contorno suave)
// compartida entre las vistas que agrupan nodos por alguna categoría (subgrupo
// del dendrograma en la Vista de cluster, rol en la Red de colaboración, etc.).

export interface Point {
  x: number
  y: number
}

// Envolvente convexa (monotone chain) de un conjunto de puntos en viewport.
export function convexHull(points: Point[]): Point[] {
  const pts = [...points].sort((a, b) => a.x - b.x || a.y - b.y)
  if (pts.length <= 2) return pts
  const cross = (o: Point, a: Point, b: Point) => (a.x - o.x) * (b.y - o.y) - (a.y - o.y) * (b.x - o.x)
  const lower: typeof pts = []
  for (const p of pts) {
    while (lower.length >= 2 && cross(lower[lower.length - 2]!, lower[lower.length - 1]!, p) <= 0) lower.pop()
    lower.push(p)
  }
  const upper: typeof pts = []
  for (let i = pts.length - 1; i >= 0; i--) {
    const p = pts[i]!
    while (upper.length >= 2 && cross(upper[upper.length - 2]!, upper[upper.length - 1]!, p) <= 0) upper.pop()
    upper.push(p)
  }
  lower.pop()
  upper.pop()
  return lower.concat(upper)
}

// Infla el hull hacia afuera desde su centroide y traza un contorno suave
// (curvas cuadráticas por punto medio) en vez de un polígono de aristas duras.
export function smoothBlobPath(hull: Point[], pad: number): string {
  if (hull.length < 3) return ''
  const cx = hull.reduce((s, p) => s + p.x, 0) / hull.length
  const cy = hull.reduce((s, p) => s + p.y, 0) / hull.length
  const infl = hull.map((p) => {
    const dx = p.x - cx
    const dy = p.y - cy
    const len = Math.hypot(dx, dy) || 1
    return { x: p.x + (dx / len) * pad, y: p.y + (dy / len) * pad }
  })
  const n = infl.length
  const mid = (a: Point, b: Point) => ({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 })
  const start = mid(infl[n - 1]!, infl[0]!)
  let d = `M ${start.x} ${start.y} `
  for (let i = 0; i < n; i++) {
    const cur = infl[i]!
    const next = infl[(i + 1) % n]!
    const m = mid(cur, next)
    d += `Q ${cur.x} ${cur.y} ${m.x} ${m.y} `
  }
  return d + 'Z'
}

// Contorno suave directo a partir de un conjunto de puntos (hull + inflado).
// Devuelve '' si no hay suficientes puntos para formar una región (<3).
export function blobPath(points: Point[], pad: number): string {
  if (points.length < 3) return ''
  return smoothBlobPath(convexHull(points), pad)
}

// '#rrggbb' → 'rgba(r,g,b,alpha)', para halos translúcidos a partir de un color
// sólido ya establecido (p. ej. el color de rol en la red de colaboración).
export function hexToRgba(hex: string, alpha: number): string {
  const h = hex.replace('#', '')
  const r = parseInt(h.slice(0, 2), 16)
  const g = parseInt(h.slice(2, 4), 16)
  const b = parseInt(h.slice(4, 6), 16)
  return `rgba(${r},${g},${b},${alpha})`
}
