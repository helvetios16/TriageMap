<script setup lang="ts">
import { computed } from 'vue'
import { useGraphStore } from '@/stores/graph'

const store = useGraphStore()

const nBugs = computed(
  () =>
    store.clusterGraph?.nodes.length ??
    store.clusters.find((c) => c.cluster_id === store.selectedClusterId)?.size ??
    0,
)

function roleLabel(role: string | null): string | null {
  if (!role || role === 'NONE') return null
  const m: Record<string, string> = {
    MEMBER: 'miembro',
    OWNER: 'owner',
    COLLABORATOR: 'colaborador',
    CONTRIBUTOR: 'contribuidor',
  }
  return m[role] ?? role.toLowerCase()
}

// Top contribuidores del cluster (de la red de colaboración, por nº de cierres)
const top = computed(() =>
  [...(store.collaboration?.nodes ?? [])].sort((a, b) => b.closed - a.closed).slice(0, 7),
)

const dev = computed(() =>
  store.selectedDev ? store.collaboration?.nodes.find((n) => n.login === store.selectedDev) : null,
)
</script>

<template>
  <section class="ov">
    <div class="ov-head">
      <h4>Cluster #{{ store.selectedClusterId }}</h4>
      <span class="pill">{{ nBugs.toLocaleString() }} bugs</span>
    </div>

    <!-- Dev seleccionado en la red de colaboración -->
    <div v-if="dev" class="devcard">
      <div class="dc-top">
        <span class="avatar">{{ dev.login.charAt(0).toUpperCase() }}</span>
        <div class="dc-meta">
          <span class="dc-name">{{ dev.login }}</span>
          <span v-if="roleLabel(dev.role)" class="role" :class="`r-${(dev.role || '').toLowerCase()}`">{{
            roleLabel(dev.role)
          }}</span>
        </div>
        <button class="x" @click="store.selectDev(null)">✕</button>
      </div>
      <div class="dc-stats">
        <div><b>{{ dev.activity }}</b><em>issues</em></div>
        <div><b>{{ dev.closed }}</b><em>cerró</em></div>
      </div>
    </div>

    <!-- Top contribuidores -->
    <div v-if="top.length" class="block">
      <h5>Top contribuidores</h5>
      <ul class="devlist">
        <li
          v-for="d in top"
          :key="d.login"
          :class="{ on: d.login === store.selectedDev }"
          @click="store.selectDev(d.login === store.selectedDev ? null : d.login)"
        >
          <span class="dot" :class="`r-${(d.role || 'none').toLowerCase()}`" />
          <span class="ln">{{ d.login }}</span>
          <span class="cnt">{{ d.closed }}</span>
        </li>
      </ul>
      <p class="hint">cerró · clic para resaltar en la red</p>
    </div>
    <p v-else class="hint">Abre la red de colaboración para ver los contribuidores.</p>
  </section>
</template>

<style scoped>
.ov {
  display: flex;
  flex-direction: column;
  gap: 12px;
  font-family: Inter, system-ui, sans-serif;
}
.ov-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.ov-head h4 {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--c-tx);
}
.pill {
  font-size: 10px;
  color: var(--c-mut);
  background: var(--c-line);
  border: 1px solid var(--c-line2);
  border-radius: 999px;
  padding: 1px 7px;
}
.block h5 {
  margin: 0 0 6px;
  font-size: 10px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.4px;
  color: var(--c-mut);
}
.devlist {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.devlist li {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 4px 6px;
  border-radius: 6px;
  cursor: pointer;
  font-size: 12px;
}
.devlist li:hover {
  background: var(--c-hover);
}
.devlist li.on {
  background: rgba(99, 102, 241, 0.14);
}
.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex-shrink: 0;
  background: var(--c-mut);
}
.r-member,
.r-owner {
  background: #34d399;
  color: #34d399;
}
.r-contributor {
  background: #60a5fa;
  color: #60a5fa;
}
.r-collaborator {
  background: #fbbf24;
  color: #fbbf24;
}
.ln {
  color: var(--c-tx2);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  flex: 1;
}
.cnt {
  color: #818cf8;
  font-weight: 700;
  font-size: 11px;
}
.hint {
  margin: 4px 0 0;
  font-size: 10px;
  color: var(--c-dim2);
}
.devcard {
  background: var(--c-bg);
  border: 1px solid var(--c-line2);
  border-radius: 10px;
  padding: 10px;
}
.dc-top {
  display: flex;
  align-items: center;
  gap: 9px;
}
.avatar {
  width: 30px;
  height: 30px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  font-weight: 700;
  font-size: 13px;
  color: #c7d2fe;
  background: rgba(99, 102, 241, 0.18);
  border: 1px solid rgba(99, 102, 241, 0.4);
  flex-shrink: 0;
}
.dc-meta {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  flex: 1;
}
.dc-name {
  font-size: 13px;
  font-weight: 600;
  color: var(--c-tx);
  word-break: break-all;
}
.role {
  font-size: 9px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.4px;
  padding: 1px 6px;
  border-radius: 999px;
  width: fit-content;
}
.role.r-member,
.role.r-owner {
  background: rgba(52, 211, 153, 0.12);
  border: 1px solid rgba(52, 211, 153, 0.3);
}
.role.r-contributor {
  background: rgba(96, 165, 250, 0.12);
  border: 1px solid rgba(96, 165, 250, 0.3);
}
.x {
  background: none;
  border: none;
  color: var(--c-dim);
  cursor: pointer;
  font-size: 12px;
}
.dc-stats {
  display: flex;
  gap: 18px;
  margin-top: 8px;
}
.dc-stats div {
  display: flex;
  flex-direction: column;
}
.dc-stats b {
  font-size: 15px;
  color: var(--c-tx);
}
.dc-stats em {
  font-style: normal;
  font-size: 9px;
  text-transform: uppercase;
  color: var(--c-dim);
  letter-spacing: 0.4px;
}
</style>
