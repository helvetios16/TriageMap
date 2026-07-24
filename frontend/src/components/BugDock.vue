<script setup lang="ts">
import { useGraphStore } from '@/stores/graph'
import RecommendPanel from './RecommendPanel.vue'
import WordCloud from './WordCloud.vue'

const store = useGraphStore()
const emit = defineEmits<{ selectBug: [id: number] }>()
</script>

<template>
  <section v-if="store.selectedBug" class="dock">
    <!-- Desarrolladores recomendados -->
    <div class="dock-col recommend-col">
      <RecommendPanel
        embedded
        :recommendation="store.recommendations"
        @select-bug="(id: number) => emit('selectBug', id)"
      />
    </div>

    <div class="dock-sep" />

    <!-- Nubes de palabras lado a lado -->
    <div class="dock-col clouds-col">
      <section class="cloud-card">
        <h4 class="cloud-title">
          <span class="dot bug-dot" /> Nube del bug
          <small>· términos de este reporte</small>
        </h4>
        <div class="cloud-body">
          <WordCloud :words="store.wordcloud" />
        </div>
      </section>
      <section class="cloud-card">
        <h4 class="cloud-title">
          <span class="dot author-dot" /> Nube del autor
          <small v-if="store.selectedBug.creator">· {{ store.selectedBug.creator }}</small>
        </h4>
        <div class="cloud-body">
          <WordCloud :words="store.authorWordcloud" />
        </div>
      </section>
    </div>
  </section>
</template>

<style scoped>
.dock {
  display: flex;
  align-items: stretch;
  gap: 0;
  height: 240px;
  flex-shrink: 0;
  background: var(--c-panel);
  border-top: 1px solid var(--c-line2);
  font-family: Inter, system-ui, sans-serif;
}

.dock-sep {
  width: 1px;
  background: var(--c-line);
  flex-shrink: 0;
}

.dock-col {
  overflow-y: auto;
  padding: 16px 18px;
}

.recommend-col {
  width: 420px;
  flex-shrink: 0;
}

.clouds-col {
  flex: 1;
  min-width: 0;
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}

@media (max-width: 900px) {
  .clouds-col {
    grid-template-columns: 1fr;
  }
}

.cloud-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
  background: var(--c-bg);
  border: 1px solid var(--c-line);
  border-radius: 10px;
  padding: 12px 14px;
}

.cloud-body {
  overflow-y: auto;
}

.cloud-title {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 0;
  font-size: 11px;
  font-weight: 700;
  color: var(--c-tx2);
  text-transform: uppercase;
  letter-spacing: 0.4px;
  flex-shrink: 0;
}
.cloud-title small {
  font-weight: 400;
  text-transform: none;
  letter-spacing: 0;
  color: var(--c-dim);
  font-size: 10px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--c-dim);
  flex-shrink: 0;
}
.bug-dot {
  background: #6366f1;
}
.author-dot {
  background: #2bcbba;
}
</style>
