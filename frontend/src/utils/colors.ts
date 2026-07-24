// Helpers de color compartidos entre vistas (mapa y cluster).
import { themeIsLight } from '@/composables/useTheme'

// Luminosidad de los colores de cluster según el tema: en modo claro se bajan
// (sobre fondos claros los pasteles al 68% quedan lavados / con poco contraste).
// En claro se usa un valor más oscuro (40) para garantizar contraste de los nodos
// contra el canvas claro, sea cual sea el matiz del cluster.
const CLUSTER_L_DARK = 68
const CLUSTER_L_LIGHT = 40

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
  const l = themeIsLight.value ? CLUSTER_L_LIGHT : CLUSTER_L_DARK
  return hslToHex((id * 137.508) % 360, 75, l)
}

// rgba con alfa → puntos semitransparentes; la densidad crea el efecto "nebulosa".
export function clusterRgba(id: number, alpha: number): string {
  const h = (id * 137.508) % 360
  const s = 0.78
  const l = themeIsLight.value ? CLUSTER_L_LIGHT / 100 : 0.66
  const k = (n: number) => (n + h / 30) % 12
  const a = s * Math.min(l, 1 - l)
  const f = (n: number) => Math.round(255 * (l - a * Math.max(-1, Math.min(k(n) - 3, 9 - k(n), 1))))
  return `rgba(${f(0)},${f(8)},${f(4)},${alpha})`
}

// Color por SUBGRUPO del dendrograma dentro de un cluster (halos de contención en
// la vista de cluster). Ángulo dorado con offset de +40° para no coincidir con el
// matiz que clusterColor/clusterRgba asignarían al propio cluster (todos los nodos
// de la vista comparten un solo cluster, así que no hay ambigüedad de lectura).
export function subgroupRgba(index: number, alpha: number): string {
  const h = (index * 137.508 + 40) % 360
  const s = 0.55
  const l = themeIsLight.value ? 0.5 : 0.62
  const k = (n: number) => (n + h / 30) % 12
  const a = s * Math.min(l, 1 - l)
  const f = (n: number) => Math.round(255 * (l - a * Math.max(-1, Math.min(k(n) - 3, 9 - k(n), 1))))
  return `rgba(${f(0)},${f(8)},${f(4)},${alpha})`
}

// Paleta de los lienzos Sigma (WebGL) según el tema. Sigma NO lee variables CSS,
// así que las vistas resuelven estos colores en JS y refrescan al cambiar de tema.
// `dim(alpha)` es el color con el que se "apaga" un nodo: cercano al fondo del
// lienzo (oscuro o claro) para que se funda con él en vez de resaltar.
export interface GraphColors {
  canvas: string // fondo del lienzo
  label: string // texto de etiquetas
  edge: string // arista por defecto
  edgeHi: string // arista resaltada (hover/selección)
  node: string // nodo por defecto
  selected: string // bug seleccionado (máximo contraste contra el fondo)
  dim: (alpha: number) => string // nodo atenuado
}

export function graphColors(isLight: boolean): GraphColors {
  if (isLight) {
    return {
      canvas: '#eef1f5',
      label: '#1f2328',
      edge: 'rgba(99,102,241,0.20)',
      edgeHi: '#4f46e5',
      node: '#6366f1',
      selected: '#0d1117',
      dim: (a) => `rgba(148,163,184,${a})`,
    }
  }
  return {
    canvas: '#0d1117',
    label: '#e2e8f0',
    edge: 'rgba(150,160,255,0.12)',
    edgeHi: '#6366f1',
    node: '#6366f1',
    selected: '#ffffff',
    dim: (a) => `rgba(40,50,70,${a})`,
  }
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
