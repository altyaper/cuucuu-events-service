from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from app.classifier import get_classifier
from app.pipeline import process_article
from app.schemas import ArticleRequest, EventResponse

@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Do not start serving or report healthy until the configured classifier works.
    def warm_up():
        get_classifier().classify("Texto breve para verificar el clasificador.")

    await run_in_threadpool(warm_up)
    yield


app = FastAPI(title="cuucuu-events-service", version="0.2.0", lifespan=lifespan)

static_dir = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=static_dir), name="static")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/get-event", response_model=EventResponse)
def get_event(article: ArticleRequest):
    return process_article(article)
