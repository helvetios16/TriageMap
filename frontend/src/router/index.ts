import { createRouter, createWebHistory } from 'vue-router'
import WorkspaceView from '@/views/WorkspaceView.vue'

// Vista única: las tres rutas montan EL MISMO componente, de modo que abrir un
// cluster o un bug NO remonta la página (no hay "cambio de web") — solo refleja
// el estado en la URL para deep-linking / back-forward.
const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/', name: 'map', component: WorkspaceView },
    { path: '/cluster/:id', name: 'cluster', component: WorkspaceView },
    { path: '/cluster/:id/bug/:bugId', name: 'bug', component: WorkspaceView },
  ],
})

export default router
