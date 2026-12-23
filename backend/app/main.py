import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .db import init_db
from .routers import agent, auth, integrations, misc, plans, rooms, rules, student, students, uploads

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="SeatSync", version="0.1.0", lifespan=lifespan)
# The Vite dev server proxies /api, so the browser sees one origin. CORS stays closed by default.
app.add_middleware(CORSMiddleware, allow_origins=[], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

for r in (auth, integrations, uploads, students, rooms, rules, plans, agent, student, misc):
    app.include_router(r.router)


@app.get("/api/health")
def health():
    return {"ok": True}
