<script setup lang="ts">
import { ref, watch } from 'vue'
import { useGraphStore } from '@/stores/graph'
import BugInfoPanel from './BugInfoPanel.vue'
import RecommendPanel from './RecommendPanel.vue'
import WordCloud from './WordCloud.vue'

const store = useGraphStore()
const emit = defineEmits<{ close: [] }>()

const commentsOpen = ref(false)

function toggleComments() {
  commentsOpen.value = !commentsOpen.value
  if (commentsOpen.value && store.selectedBug && !store.comments?.length) {
    store.loadComments(store.selectedBug.bug_id)
  }
}

// Al cambiar de bug, replegar comentarios
watch(
  () => store.selectedBug?.bug_id,
  () => {
    commentsOpen.value = false
  },
)

// Click en una palabra de la nube del bug → filtra y abre comentarios
watch(
  () => store.commentFilterWord,
  (w) => {
    if (w) {
      commentsOpen.value = true
      if (store.selectedBug && !store.comments?.length) store.loadComments(store.selectedBug.bug_id)
    }
  },
)

function fmtTime(iso: string | null): string {
  if (!iso) return ''
  const d = new Date(iso)
  return isNaN(d.getTime()) ? '' : d.toLocaleDateString('es-ES', { day: '2-digit', month: 'short', year: 'numeric' })
}

const filteredComments = () => {
  const list = store.comments || []
  const w = store.commentFilterWord?.toLowerCase()
  return w ? list.filter((c) => (c.text || '').toLowerCase().includes(w)) : list
}
</script>

<template>
  <aside v-if="store.selectedBug" class="inspector">
    <div class="inspector-inner">
      <!-- Info del bug -->
      <BugInfoPanel
        embedded
        :bug="store.selectedBug"
        :show-comments="commentsOpen"
        @close="emit('close')"
        @toggle-comments="toggleComments"
      />

      <div class="divider" />

      <!-- Dos nubes de palabras lado a lado -->
      <div class="clouds">
        <section class="cloud-col">
          <h4 class="cloud-title">
            <span class="dot bug-dot" /> Nube del bug
            <small>· términos de este reporte</small>
          </h4>
          <WordCloud :words="store.wordcloud" />
        </section>
        <section class="cloud-col">
          <h4 class="cloud-title">
            <span class="dot author-dot" /> Nube del autor
            <small v-if="store.selectedBug.creator">· {{ store.selectedBug.creator }}</small>
          </h4>
          <WordCloud :words="store.authorWordcloud" />
        </section>
      </div>

      <div class="divider" />

      <!-- Desarrolladores recomendados -->
      <RecommendPanel
        embedded
        :recommendation="store.recommendations"
        @close="emit('close')"
        @select-bug="(id: number) => store.selectBug(id)"
      />

      <!-- Comentarios (toggle desde la info) -->
      <template v-if="commentsOpen">
        <div class="divider" />
        <section class="comments">
          <h4 class="cloud-title">
            <span class="dot" /> Comentarios
            <small v-if="store.commentFilterWord">· filtrado por «{{ store.commentFilterWord }}»</small>
          </h4>
          <p v-if="store.commentsLoading" class="muted">Cargando comentarios…</p>
          <p v-else-if="!filteredComments().length" class="muted">Sin comentarios.</p>
          <div v-else class="comment-list">
            <div v-for="c in filteredComments()" :key="c.id" class="comment">
              <div class="comment-head">
                <span class="comment-author">{{ c.creator || 'anónimo' }}</span>
                <span class="comment-time">{{ fmtTime(c.time) }}</span>
              </div>
              <p class="comment-text">{{ c.text }}</p>
            </div>
          </div>
        </section>
      </template>
    </div>
  </aside>
</template>

<style scoped>
/* Panel lateral en el layout (no tapa el árbol ni el grafo) */
.inspector {
  height: 100%;
  background: #161b22;
  border-left: 1px solid #30363d;
  overflow-y: auto;
  flex-shrink: 0;
  font-family: Inter, system-ui, sans-serif;
}

.inspector-inner {
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 18px 18px 28px;
}

.divider {
  height: 1px;
  background: #21262d;
}

.clouds {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 18px;
}

@media (max-width: 720px) {
  .clouds {
    grid-template-columns: 1fr;
  }
}

.cloud-col {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
  background: #0d1117;
  border: 1px solid #21262d;
  border-radius: 10px;
  padding: 12px 14px;
}

.cloud-title {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 0;
  font-size: 11px;
  font-weight: 700;
  color: #c9d1d9;
  text-transform: uppercase;
  letter-spacing: 0.4px;
}
.cloud-title small {
  font-weight: 400;
  text-transform: none;
  letter-spacing: 0;
  color: #6b7280;
  font-size: 10px;
}

.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #6b7280;
}
.bug-dot {
  background: #6366f1;
}
.author-dot {
  background: #2bcbba;
}

.comments {
  display: flex;
  flex-direction: column;
  gap: 10px;
  max-height: 280px;
  overflow-y: auto;
}

.comment-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.comment {
  background: #0d1117;
  border: 1px solid #21262d;
  border-radius: 8px;
  padding: 8px 10px;
}
.comment-head {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 4px;
}
.comment-author {
  font-size: 11px;
  color: #818cf8;
  font-weight: 600;
  word-break: break-all;
}
.comment-time {
  font-size: 10px;
  color: #6b7280;
  flex-shrink: 0;
}
.comment-text {
  margin: 0;
  font-size: 12px;
  color: #c9d1d9;
  line-height: 1.55;
  white-space: pre-wrap;
  word-break: break-word;
}
.muted {
  font-size: 12px;
  color: #6b7280;
  font-style: italic;
  margin: 0;
}
</style>
