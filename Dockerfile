# TriageMap — un solo servicio: FastAPI sirve la API y el frontend compilado.
#
# El contexto de build es la RAÍZ del repo (backend/ y frontend/ a la vez):
#   docker build -t triagemap .
#   docker run --rm -p 8000:8000 triagemap   → http://localhost:8000
#
# OJO: backend/db/*.db está en .gitignore, así que la base NO viene del repo.
# Este build la toma del árbol de trabajo local; por eso hay que desplegar
# desde la máquina que tiene los datos (flyctl deploy / railway up), no
# conectando el host directamente a GitHub.

# ── Etapa 1: compilar el frontend ─────────────────────────────────────────────
FROM oven/bun:1 AS frontend
WORKDIR /app
COPY frontend/package.json frontend/bun.lock ./
RUN bun install --frozen-lockfile
COPY frontend/ ./
# build-only y no build: se salta el vue-tsc del script `build`. El type-check
# es cosa de CI y del editor, no de la imagen; que un error de tipos tumbe un
# despliegue alarga el ciclo sin atrapar nada que no atrape antes `bun run build`.
RUN bun run build-only

# ── Etapa 2: runtime ──────────────────────────────────────────────────────────
FROM python:3.13-slim
WORKDIR /srv

COPY backend/requirements-runtime.txt ./
RUN pip install --no-cache-dir -r requirements-runtime.txt

COPY backend/app ./app
# El dataset que sostiene la app: la ventana OpenJ9 2020-2024 (~62 MB). Es el
# único con bug_extra / issue_assignees / user_profiles / topic_tree, o sea las
# tablas de las que dependen la Red de Colaboración, la línea base D4 y el
# diagnóstico de concentración. Coincide con el default de app/database.py.
COPY backend/db/openj9_window.db ./db/openj9_window.db
COPY --from=frontend /app/dist ./static

# SQLite de solo lectura horneado en la imagen: sin volumen ni base gestionada.
# Actualizar los datos = reconstruir y redesplegar.
ENV PORT=8000
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
