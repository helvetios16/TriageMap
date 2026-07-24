<script setup lang="ts">
import { ref, computed } from 'vue'
import { useGraphStore } from '@/stores/graph'
import WordCloud from './WordCloud.vue'
import ClusterLabels from './ClusterLabels.vue'

const store = useGraphStore()

// Pestañas: Temas (c-TF-IDF), Etiquetas (burbujas de labels del cluster), y
// "Términos del bug"/"Autores" solo cuando hay un bug seleccionado.
type Tab = 'cluster' | 'etiquetas' | 'bug' | 'autor'
const tab = ref<Tab>('cluster')

const tabs = computed(() => {
  const list: { key: Tab; label: string; n: number }[] = [
    { key: 'cluster', label: 'Temas', n: store.clusterWordcloud.length },
    { key: 'etiquetas', label: 'Etiquetas', n: 0 },
  ]
  if (store.selectedBug) {
    list.push({ key: 'bug', label: 'Términos del bug', n: store.wordcloud.length })
    list.push({ key: 'autor', label: 'Autores', n: store.authorWordcloud.length })
  }
  return list
})

const words = computed(() =>
  tab.value === 'bug'
    ? store.wordcloud
    : tab.value === 'autor'
      ? store.authorWordcloud
      : store.clusterWordcloud,
)

// Si se deselecciona el bug y estábamos en una pestaña de bug, volver a cluster
function pick(t: Tab) {
  tab.value = t
}
</script>

<template>
  <section class="wc">
    <div class="wc-tabs">
      <button
        v-for="t in tabs"
        :key="t.key"
        class="wc-tab"
        :class="{ on: tab === t.key }"
        @click="pick(t.key)"
      >
        {{ t.label }}
      </button>
    </div>
    <div class="wc-body">
      <ClusterLabels v-if="tab === 'etiquetas'" />
      <WordCloud v-else-if="words.length" :words="words" />
      <p v-else class="wc-empty">Sin términos para mostrar.</p>
    </div>
  </section>
</template>

<style scoped>
.wc {
  display: flex;
  flex-direction: column;
  min-height: 0;
  font-family: Inter, system-ui, sans-serif;
}
.wc-tabs {
  display: flex;
  gap: 3px;
  flex-wrap: wrap;
  flex-shrink: 0;
}
.wc-tab {
  font-size: 10px;
  font-weight: 600;
  padding: 4px 9px;
  border-radius: 6px 6px 0 0;
  border: 1px solid var(--c-line2);
  border-bottom: none;
  background: var(--c-bg);
  color: var(--c-mut);
  cursor: pointer;
  transition: color 0.15s, background 0.15s, border-color 0.15s;
}
.wc-tab:hover {
  color: #a5b4fc;
}
.wc-tab.on {
  color: #34d399;
  border-color: #1e4d3a;
  background: var(--c-bg2);
}
.wc-body {
  flex: 1;
  min-height: 0;
  overflow: auto;
  border: 1px solid var(--c-line);
  border-radius: 0 8px 8px 8px;
  background: var(--c-bg2);
  padding: 10px;
}
.wc-empty {
  margin: 0;
  font-size: 12px;
  color: var(--c-dim);
  font-style: italic;
}
</style>
