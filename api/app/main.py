from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.db import close_pool, get_pool
from app.routes import cases, extract, health, ingest, query


@asynccontextmanager
async def lifespan(_app: FastAPI):
    get_pool()
    yield
    close_pool()


app = FastAPI(title="Lore", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(ingest.router)
app.include_router(extract.router)
app.include_router(query.router)
app.include_router(cases.router)
