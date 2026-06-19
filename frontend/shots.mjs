import { chromium } from 'playwright'

const base = 'http://localhost:5173'
const OUT = '/Users/sebastian/Documents/Latex/analisis_visual_datos/src/images'

// Cada caso se alcanza por su ruta directa (vue-router), sin clicar el canvas.
const shots = [
  { file: 'caso1.png',       url: `${base}/cluster/1/bug/1781315`,  wait: 6000 }, // cercanos (Debugger)
  { file: 'caso2.png',       url: `${base}/`,                        wait: 6000 }, // lejanos → mapa global
  { file: 'caso3.png',       url: `${base}/cluster/59/bug/1701578`,  wait: 6000 }, // atípico (Glean.js)
  { file: 'caso4.png',       url: `${base}/cluster/11`,              wait: 6000 }, // cluster
  { file: 'ui-cluster.png',  url: `${base}/cluster/1/bug/1781315`,   wait: 6000 }, // vista de cluster (3 cols)
  { file: 'ui-inspector.png',url: `${base}/cluster/59/bug/1701578`,  wait: 6000 }, // inspector + recomendador
]

const browser = await chromium.launch({
  args: ['--use-gl=swiftshader', '--ignore-gpu-blocklist', '--enable-webgl'],
})
const page = await browser.newPage({ viewport: { width: 1680, height: 1000 }, deviceScaleFactor: 2 })

for (const s of shots) {
  try {
    await page.goto(s.url, { waitUntil: 'networkidle', timeout: 30000 }).catch(() => {})
    await page.waitForTimeout(s.wait) // deja asentar el canvas sigma + animación de cámara
    await page.screenshot({ path: `${OUT}/${s.file}` })
    console.log('OK', s.file)
  } catch (e) {
    console.log('FAIL', s.file, e.message)
  }
}

await browser.close()
console.log('done')
