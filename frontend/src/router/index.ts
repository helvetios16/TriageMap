import { createRouter, createWebHistory } from 'vue-router'
import MapView from '@/views/MapView.vue'
import ClusterView from '@/views/ClusterView.vue'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: '/',
      name: 'map',
      component: MapView,
    },
    {
      path: '/cluster/:id',
      name: 'cluster',
      component: ClusterView,
    },
    {
      path: '/cluster/:id/bug/:bugId',
      name: 'bug',
      component: ClusterView,
    },
  ],
})

export default router
