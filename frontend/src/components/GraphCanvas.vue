<script setup lang="ts">
import { ref, onMounted, onUnmounted, watch } from 'vue'
import type Graph from 'graphology'
import Sigma from 'sigma'

const props = defineProps<{
  graph: Graph
}>()

const emit = defineEmits<{
  clickNode: [key: string]
  clickStage: []
}>()

const container = ref<HTMLElement>()
let renderer: Sigma | null = null

function initSigma() {
  if (!container.value) return
  renderer?.kill()
  renderer = new Sigma(props.graph, container.value, {
    minCameraRatio: 0.05,
    maxCameraRatio: 20,
    labelThreshold: 6,
    labelFont: 'Inter, sans-serif',
    labelSize: 11,
    labelColor: { color: '#e2e8f0' },
    defaultEdgeColor: 'rgba(150,160,255,0.12)',
    defaultNodeColor: '#6366f1',
    renderEdgeLabels: false,
    allowInvalidContainer: true,
  })

  renderer.on('clickNode', ({ node }) => emit('clickNode', node))
  renderer.on('clickStage', () => emit('clickStage'))
}

onMounted(() => initSigma())
onUnmounted(() => { renderer?.kill(); renderer = null })

watch(() => props.graph, () => initSigma())
</script>

<template>
  <div ref="container" class="graph-canvas" />
</template>

<style scoped>
.graph-canvas {
  width: 100%;
  height: 100%;
  background: #0d1117;
}
</style>
