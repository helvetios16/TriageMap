import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.routers import bugs, graph, topics, wordcloud


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield


app = FastAPI(title="BugsRepo API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_methods=["GET"],
    allow_headers=["*"],
)

app.include_router(graph.router)
app.include_router(bugs.router)
app.include_router(wordcloud.router)
app.include_router(topics.router)


# ── Frontend compilado, servido desde el mismo origen ─────────────────────────
# En despliegue la app es UN solo servicio: FastAPI sirve la API y, bajo las
# mismas rutas, el `dist/` de Vite. Así el `fetch('/api' + path)` del frontend
# —que es relativo— sigue funcionando sin base URL ni CORS.
#
# En desarrollo el directorio no existe (lo sirve Vite en :5173 con su proxy),
# así que este bloque no se monta y nada cambia.
STATIC_DIR = Path(os.environ.get("TRIAGEMAP_STATIC", Path(__file__).parent.parent / "static"))

if STATIC_DIR.is_dir():
    _root = STATIC_DIR.resolve()
    if (_root / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=_root / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        """Fallback de SPA: el router usa createWebHistory, así que /cluster/12
        y /cluster/12/bug/345 son URLs reales que el servidor debe resolver a
        index.html para que Vue las reconstruya del lado del cliente.

        Se registra DESPUÉS de los routers para que /api/* siga ganando, y
        después de /docs y /openapi.json, que FastAPI monta al construirse.
        """
        candidate = (_root / path).resolve() if path else _root
        # Un path como "../secreto" sale de la raíz: se ignora y cae a index.html.
        if path and candidate.is_file() and candidate.is_relative_to(_root):
            return FileResponse(candidate)
        index = _root / "index.html"
        if not index.is_file():
            raise HTTPException(status_code=404, detail="Frontend no compilado")
        return FileResponse(index)
