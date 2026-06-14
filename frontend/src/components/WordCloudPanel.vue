<script setup lang="ts">
import type { WordCount } from '@/api'
import WordCloud from './WordCloud.vue'

defineProps<{ words: WordCount[]; bugId: number }>()
const emit = defineEmits<{ close: [] }>()
</script>

<template>
  <div class="card">
    <div class="card-header">
      <div class="title">
        <svg
          width="12"
          height="12"
          viewBox="0 0 24 24"
          fill="none"
          stroke="#6366f1"
          stroke-width="2.5"
          stroke-linecap="round"
          stroke-linejoin="round"
        >
          <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
        </svg>
        <span>Nube de palabras</span>
        <span class="bug-ref">· #{{ bugId }}</span>
      </div>
      <button class="close-btn" @click="emit('close')" title="Cerrar">✕</button>
    </div>

    <div class="divider" />
    <WordCloud :words="words" />
  </div>
</template>

<style scoped>
.card {
  position: fixed;
  bottom: 52px;
  right: 16px;
  width: 340px;
  max-height: calc(36vh);
  background: #161b22;
  border: 1px solid #30363d;
  border-radius: 12px;
  box-shadow: 0 8px 40px rgba(0, 0, 0, 0.55);
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 14px 16px;
  z-index: 50;
  font-family: Inter, system-ui, sans-serif;
}

.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-shrink: 0;
}

.title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  font-weight: 600;
  color: #e2e8f0;
  text-transform: uppercase;
  letter-spacing: 0.4px;
}

.bug-ref {
  font-size: 11px;
  font-weight: 400;
  color: #4a5568;
  text-transform: none;
  letter-spacing: 0;
}

.close-btn {
  background: none;
  border: none;
  color: #8b949e;
  font-size: 14px;
  cursor: pointer;
  padding: 3px 7px;
  border-radius: 4px;
  transition:
    background 0.15s,
    color 0.15s;
  line-height: 1;
}
.close-btn:hover {
  background: #21262d;
  color: #e2e8f0;
}

.divider {
  height: 1px;
  background: #21262d;
  flex-shrink: 0;
}
</style>
