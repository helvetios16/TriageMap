import { ref, readonly } from 'vue'

// Estado de tema (claro/oscuro) compartido por toda la app. El tema se materializa
// como la clase `.light` en <html>; aquí mantenemos un ref reactivo SIEMPRE en
// sincronía con esa clase mediante un MutationObserver, de modo que cualquier
// componente (incluidos los lienzos Sigma/WebGL, que no leen variables CSS) pueda
// reaccionar al cambio de tema sin acoplarse a quién dispara el toggle.

const STORAGE_KEY = 'triagemap-theme'
const isLight = ref(document.documentElement.classList.contains('light'))

let observing = false
function ensureObserver() {
  if (observing) return
  observing = true
  const obs = new MutationObserver(() => {
    isLight.value = document.documentElement.classList.contains('light')
  })
  obs.observe(document.documentElement, { attributes: true, attributeFilter: ['class'] })
}
// El observer queda activo desde la carga del módulo, así `themeIsLight` es una
// fuente reactiva fiable para utilidades (p. ej. colors.ts) que no usan el composable.
ensureObserver()

// Ref de tema reactivo de solo lectura, importable directamente (sin llamar al
// composable) por código no-componente como utils/colors.ts.
export const themeIsLight = readonly(isLight)

export function useTheme() {
  ensureObserver()

  function setLight(v: boolean) {
    document.documentElement.classList.toggle('light', v)
    localStorage.setItem(STORAGE_KEY, v ? 'light' : 'dark')
    isLight.value = v // el observer lo haría igual, pero así es síncrono
  }
  function toggle() {
    setLight(!isLight.value)
  }

  return { isLight: themeIsLight, toggle, setLight }
}
