import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, chat, commerce
from app.core.config import settings
from app.core.database import Base, SessionLocal, engine
from app.mcp.server import MCPBearerAuthMiddleware, mcp
from app.simulator.order_simulator import order_simulator_loop
from scripts.seed_dataset import seed_database


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_database(db)
    finally:
        db.close()

    sim_task = asyncio.create_task(order_simulator_loop())
    async with mcp.session_manager.run():
        yield
    sim_task.cancel()


app = FastAPI(
    title="Twiggy Genie API & MCP Server",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_URL, "http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(MCPBearerAuthMiddleware)

app.include_router(auth.router)
app.include_router(commerce.router)
app.include_router(chat.router)


@app.get("/health")
def health():
    return {"status": "ok", "service": "twiggy-genie"}


app.mount("/", mcp.streamable_http_app())
