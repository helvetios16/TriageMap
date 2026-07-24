<script setup lang="ts">
import { computed } from 'vue'
import type { WordCount } from '@/api'
import { useGraphStore } from '@/stores/graph'

const props = defineProps<{
  words: WordCount[]
}>()

const store = useGraphStore()

function wordColor(word: string): string {
  let hash = 0
  for (const ch of word) hash = (hash * 31 + ch.charCodeAt(0)) & 0xffffff
  return `hsl(${hash % 360}, 60%, 68%)`
}

const maxCount = computed(() => Math.max(...props.words.map((w) => w.count), 1))

const scaled = computed(() =>
  [...props.words]
    .sort((a, b) => b.count - a.count)
    .map((w) => ({
      word: w.word,
      count: w.count,
      size: Math.round(11 + (w.count / maxCount.value) * 26),
      color: wordColor(w.word),
    })),
)
// Con un bug seleccionado, una palabra filtra sus comentarios; pero si el bug
// NO tiene comentarios, en su lugar resalta en el grafo los bugs cercanos que
// contienen ese término (búsqueda) — así el clic nunca cae en un modal vacío.
const filtersComments = computed(() => (store.selectedBug?.comment_count ?? 0) > 0)

const activeWord = computed(() => {
  return store.selectedBug && filtersComments.value ? store.commentFilterWord : store.searchQuery
})

function handleWordClick(word: string) {
  if (store.selectedBug && filtersComments.value) {
    store.commentFilterWord = store.commentFilterWord === word ? null : word
  } else {
    store.searchQuery = store.searchQuery === word ? '' : word
  }
}
</script>

<template>
  <div v-if="words.length" class="wordcloud">
    <span
      v-for="item in scaled"
      :key="item.word"
      class="word"
      :class="{ active: activeWord === item.word }"
      :style="{
        fontSize: item.size + 'px',
        color: item.color,
        opacity: store.hoveredWord
          ? store.hoveredWord.word === item.word
            ? 1
            : 0.3
          : activeWord
            ? activeWord === item.word
              ? 1
              : 0.4
            : 0.9,
        transform:
          store.hoveredWord && store.hoveredWord.word === item.word ? 'scale(1.08)' : 'scale(1)',
        textDecoration: activeWord === item.word ? 'underline' : 'none',
        textDecorationColor: item.color,
        textDecorationThickness: '2px',
        textUnderlineOffset: '4px',
      }"
      :title="
        activeWord === item.word
          ? 'Quitar filtro'
          : store.selectedBug && filtersComments
            ? `Filtrar comentarios por: ${item.word} (${item.count})`
            : `Resaltar bugs cercanos con: ${item.word} (${item.count})`
      "
      @mouseenter="store.hoveredWord = { word: item.word, color: item.color }"
      @mouseleave="store.hoveredWord = null"
      @click="handleWordClick(item.word)"
    >
      {{ item.word }}
    </span>
  </div>
  <p v-else class="empty">Sin comentarios registrados</p>
</template>

<style scoped>
.wordcloud {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 12px;
  align-items: center;
  line-height: 1.4;
}

.word {
  cursor: pointer;
  font-weight: 500;
  display: inline-block;
  transition: all 0.2s cubic-bezier(0.25, 0.8, 0.25, 1);
  opacity: 0.9;
}

.empty {
  color: var(--c-dim2);
  font-size: 13px;
}
</style>
