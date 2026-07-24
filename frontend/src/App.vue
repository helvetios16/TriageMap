<script setup lang="ts">
// El tema (claro por defecto) se aplica en index.html antes del primer render
// para evitar parpadeo. El toggle vive en el topbar (useTheme).
</script>

<template>
  <RouterView />
</template>

<style>
:root {
  --c-bg: #0d1117; /* fondo de la app */
  --c-bg2: #11161d; /* fondo de paneles/rieles */
  --c-panel: #161b22; /* topbar, tarjetas */
  --c-line: #21262d; /* bordes suaves */
  --c-line2: #30363d; /* bordes */
  --c-tx: #e2e8f0; /* texto principal */
  --c-tx2: #c9d1d9; /* texto secundario */
  --c-mut: #8b949e; /* atenuado */
  --c-dim: #6b7280; /* muy atenuado */
  --c-dim2: #4a5568;
  --c-hover: #1c2030; /* fondo hover */
  --c-canvas: #0d1117; /* lienzos de grafo (WebGL) */
  --c-panel-a: rgba(22, 27, 34, 0.9); /* --c-panel con alfa, para paneles flotantes con blur */
}
:root.light {
  --c-bg: #f4f6f9;
  --c-bg2: #ffffff;
  --c-panel: #ffffff;
  --c-line: #e3e7eb;
  --c-line2: #d0d7de;
  --c-tx: #1f2328;
  --c-tx2: #2f3640;
  --c-mut: #57606a;
  --c-dim: #6e7781;
  --c-dim2: #97a0ab;
  --c-hover: #eef1f5;
  --c-canvas: #eef1f5; /* el lienzo también sigue el tema */
  --c-panel-a: rgba(255, 255, 255, 0.92); /* --c-panel con alfa, para paneles flotantes con blur */
}

*,
*::before,
*::after {
  box-sizing: border-box;
  margin: 0;
  padding: 0;
}
body {
  background: var(--c-bg);
  color: var(--c-tx);
  font-family: Inter, system-ui, sans-serif;
}
</style>
