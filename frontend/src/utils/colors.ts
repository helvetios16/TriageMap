// Helpers de color compartidos entre vistas (mapa y cluster).

// Sigma (WebGL) NO parsea hsl() → devolvemos hex.
export function hslToHex(h: number, s: number, l: number): string {
  s /= 100
  l /= 100
  const k = (n: number) => (n + h / 30) % 12
  const a = s * Math.min(l, 1 - l)
  const f = (n: number) => l - a * Math.max(-1, Math.min(k(n) - 3, 9 - k(n), 1))
  const toHex = (x: number) =>
    Math.round(255 * x)
      .toString(16)
      .padStart(2, '0')
  return `#${toHex(f(0))}${toHex(f(8))}${toHex(f(4))}`
}

export function clusterColor(id: number): string {
  return hslToHex((id * 137.508) % 360, 75, 68)
}

// rgba con alfa → puntos semitransparentes; la densidad crea el efecto "nebulosa".
export function clusterRgba(id: number, alpha: number): string {
  const h = (id * 137.508) % 360
  const s = 0.78
  const l = 0.66
  const k = (n: number) => (n + h / 30) % 12
  const a = s * Math.min(l, 1 - l)
  const f = (n: number) => Math.round(255 * (l - a * Math.max(-1, Math.min(k(n) - 3, 9 - k(n), 1))))
  return `rgba(${f(0)},${f(8)},${f(4)},${alpha})`
}

export function priorityColor(priority: string | null): string {
  const map: Record<string, string> = {
    P1: '#fc5c65',
    P2: '#fd9644',
    P3: '#fed330',
    P4: '#26de81',
    P5: '#2bcbba',
  }
  return map[priority ?? ''] ?? '#778ca3'
}
