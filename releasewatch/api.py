import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from .service import Conflict, Ledger


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Ticket(Input):
    id: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=1, max_length=3000)
    surface: Literal["workspace", "connectors"]


class Feedback(Input):
    gold: Literal["access", "billing", "exports", "integrations", "review"]


class Decision(Input):
    action: Literal["promote", "rollback"]
    expected_epoch: int = Field(gt=0)
    expected_seq: int = Field(gt=0)
    reason: str = Field(min_length=1, max_length=400)


def create_app(path=None):
    @asynccontextmanager
    async def lifespan(app):
        app.state.ledger = Ledger(
            path or os.getenv("RELEASEWATCH_DB", ".releasewatch/service.db")
        )
        yield

    app = FastAPI(title="ReleaseWatch", version="1.0", lifespan=lifespan)
    static = Path(__file__).with_name("static")
    app.mount("/static", StaticFiles(directory=static), name="static")

    @app.exception_handler(Conflict)
    async def conflict(_: Request, error: Conflict):
        return JSONResponse({"detail": str(error)}, status_code=409)

    @app.exception_handler(ValueError)
    async def invalid(_: Request, error: ValueError):
        return JSONResponse({"detail": str(error)}, status_code=422)

    @app.exception_handler(KeyError)
    async def missing(_: Request, error: KeyError):
        return JSONResponse({"detail": "Unknown request."}, status_code=404)

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(static / "index.html")

    @app.post("/requests")
    def infer(ticket: Ticket):
        return app.state.ledger.infer(ticket.id, ticket.text, ticket.surface)

    @app.put("/requests/{key}/label")
    def label(key: str, body: Feedback):
        return {"seq": app.state.ledger.label(key, body.gold)}

    @app.get("/requests/{key}")
    def inspect(key: str, as_of: int | None = Query(None, ge=1)):
        return app.state.ledger.inspect(key, as_of)

    # Query-key aliases also address older journal IDs containing path separators.
    @app.get("/requests")
    def inspect_by_key(
        key: str = Query(min_length=1, max_length=100),
        as_of: int | None = Query(None, ge=1),
    ):
        return app.state.ledger.inspect(key, as_of)

    @app.put("/labels")
    def label_by_key(body: Feedback, key: str = Query(min_length=1, max_length=100)):
        return {"seq": app.state.ledger.label(key, body.gold)}

    @app.get("/monitor")
    def monitor(as_of: int | None = Query(None, ge=1)):
        return app.state.ledger.snapshot(as_of)

    @app.post("/releases")
    def change(body: Decision):
        return app.state.ledger.transition(
            body.action, body.expected_epoch, body.expected_seq, body.reason
        )

    @app.get("/releases")
    def releases(as_of: int | None = Query(None, ge=1)):
        return app.state.ledger.history(as_of)

    return app


app = create_app()
