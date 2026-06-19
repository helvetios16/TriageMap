from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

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
