# Despliegue

TriageMap se publica como **un solo servicio**: FastAPI sirve la API y, bajo las
mismas rutas, el `dist/` compilado del frontend. Como el frontend hace
`fetch('/api' + path)` —ruta relativa— no hay base URL que configurar ni CORS
que tocar.

## El punto que rompe todo si se olvida

`backend/db/*.db` está en `.gitignore`. **La base de datos no está en GitHub.**

De ahí se siguen dos cosas:

1. **No sirve conectar Railway (ni Fly, ni Render) al repo de GitHub.** Ese
   camino construye sin datos y el build falla en el `COPY` de la base.
   Hay que desplegar desde una máquina que tenga `backend/db/openj9_window.db`.
2. **`railway up` respeta `.gitignore` por defecto**, así que sin el flag
   `--no-gitignore` sube el proyecto *sin* la base y ocurre lo mismo.

Y de ahí sale la segunda trampa, encadenada a la primera:

3. **`--no-gitignore` desactiva TODO el filtrado, y `.dockerignore` no lo
   sustituye.** `.dockerignore` gobierna el *build*, no la *subida*. Sin
   `.railwayignore` el envío pasa de ~65 MB a **620 MB** y Cloudflare lo corta
   con un `413 Payload Too Large` — que es exactamente lo que ocurrió en el
   primer intento de despliegue.

   Por eso existe `.railwayignore`, que repite las exclusiones y lista los
   datasets a descartar **uno por uno**, en vez de usar `backend/db/*.db` con
   una negación `!backend/db/openj9_window.db`: que el filtro de Railway
   soporte negaciones no está documentado, y no vale la pena apostar el
   despliegue a eso.

## Railway

```bash
brew install railway
railway login
railway init
railway up --no-gitignore   # ← sin el flag se despliega sin la base
railway domain              # asigna la URL pública
```

Desplegado en <https://triagemap-production.up.railway.app>.

`railway.json` fija el builder a `DOCKERFILE` para que no intente Nixpacks, y
apunta el healthcheck a `/api/graph/clusters` en vez de a `/`: ese endpoint lee
SQLite, así que un despliegue que arrancara sin datos legibles falla el
healthcheck en lugar de servir una interfaz vacía. `/` solo probaría que el
`index.html` estático existe, que es justo lo que nunca va a fallar.

El contenedor lee `PORT` del entorno (Railway lo inyecta) y cae a 8000 si no
está definido.

## El dataset

La imagen hornea `openj9_window.db` (~62 MB), que es el default de
`app/database.py`. Es el único dataset con `bug_extra`, `issue_assignees`,
`user_profiles` y `topic_tree`, o sea las tablas de las que dependen la Red de
Colaboración, la línea base D4 y el diagnóstico de concentración. `bugsrepo.db`
(Mozilla) no las tiene y esas vistas caen a sus estados vacíos, por diseño.

Al ir horneada, **regenerar la base obliga a volver a desplegar**. A cambio no
hace falta volumen ni base gestionada: SQLite de solo lectura dentro de la
imagen.

## Local

```bash
docker build -t triagemap .
docker run --rm -p 8000:8000 triagemap   # → http://localhost:8000
```

Medido sobre la imagen construida: **349 MB**, y el contenedor consume ~67 MB de
RAM en reposo y ~72 MB después de cargar el mapa completo, varios clusters, sus
redes de colaboración y el diagnóstico de concentración.

La imagen pesa poco porque `requirements-runtime.txt` instala solo `fastapi` y
`uvicorn`: numpy, pandas, scikit-learn, scipy, umap-learn, pyarrow, networkx y
rank-bm25 viven en `pyproject.toml` porque los usa `scripts/precompute.py`, no
la app servida.
