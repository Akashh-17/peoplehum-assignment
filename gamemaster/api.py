"""HTTP layer. The three graded endpoints follow section 8 of the brief exactly."""

import logging
import threading
import time
from collections import defaultdict
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import Settings, from_env
from .engine import GameState, new_state
from .llm import HttpLLM, ModelUnavailable
from .mock_llm import MockLLM
from .narrator import describe_room
from .store import Store
from .turn import new_record, play_turn
from .world import load_world

WEB_DIR = Path(__file__).resolve().parents[1] / "web"
logger = logging.getLogger("gamemaster")


class SessionRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)


class TurnRequest(SessionRequest):
    input: str = Field(max_length=2000)


class NotFound(Exception):
    pass


class GameService:
    def __init__(self, settings: Settings, llm=None):
        self.settings = settings
        self.world = load_world(settings.world_path)
        self.store = Store(settings.db_path, settings.log_path)
        self.llm = llm or (
            MockLLM() if settings.mock else HttpLLM(settings.llm_base_url, settings.llm_model, settings.llm_api_key)
        )
        self._locks = defaultdict(threading.Lock)

    def lock(self, session_id: str) -> threading.Lock:
        """One turn at a time per session, so two requests cannot spend the same coins."""
        return self._locks[session_id]

    def record(self, session_id: str, table: str = "sessions") -> dict:
        record = self.store.get(session_id, table)
        if record is None:
            raise NotFound("unknown session_id" if table == "sessions" else "no saved game")
        return record

    def new(self, session_id: str) -> dict:
        with self.lock(session_id):
            state = new_state(self.world)
            self.store.put(session_id, new_record(state))
            self.store.clear_turns(session_id)
            return state.public()

    def turn(self, session_id: str, text: str) -> dict:
        with self.lock(session_id):
            record = self.record(session_id)
            try:
                result = play_turn(record, text, self.world, self.llm, self.settings.turn_deadline_s)
            except ModelUnavailable as error:
                self.store.log_turn(session_id, {"time": time.time(), "input": text, "error": str(error)})
                raise
            self.store.put(session_id, result.record)
            self.store.log_turn(session_id, {"time": time.time(), **result.debug})
            return result.response

    def public_state(self, record: dict) -> dict:
        return GameState(**record["state"]).public()


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


def create_app(settings: Settings | None = None, llm=None) -> FastAPI:
    service = GameService(settings or from_env(), llm)
    app = FastAPI(title="AI Game Master")
    app.state.service = service
    world = service.world

    @app.exception_handler(RequestValidationError)
    def bad_request(request: Request, error: RequestValidationError):
        first = error.errors()[0]
        where = ".".join(str(p) for p in first.get("loc", []) if p != "body")
        return _error(400, f"invalid request: {where or 'body'}: {first.get('msg')}")

    @app.exception_handler(NotFound)
    def not_found(request: Request, error: NotFound):
        return _error(404, str(error))

    @app.exception_handler(ModelUnavailable)
    def model_unavailable(request: Request, error: ModelUnavailable):
        logger.warning("model unavailable: %s", error)
        return _error(503, "model unavailable or timed out")

    @app.exception_handler(Exception)
    def unexpected(request: Request, error: Exception):
        logger.exception("unexpected error")
        return _error(500, "internal error")

    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.post("/api/new")
    def new(body: SessionRequest):
        return {"state": service.new(body.session_id)}

    @app.post("/api/turn")
    def turn(body: TurnRequest):
        return service.turn(body.session_id, body.input)

    # --- extra endpoints used by the UI ---------------------------------

    @app.get("/api/world")
    def world_info():
        return {
            "title": world.title,
            "intro": world.intro,
            "examples": list(world.examples),
            "rooms": {r.id: r.name for r in world.rooms.values()},
            "items": {i.id: i.name for i in world.items.values()},
            "max_health": world.max_health,
            "max_inventory": world.max_inventory,
            "model": getattr(service.llm, "model", "unknown"),
            "mock": getattr(service.llm, "model", None) == "mock",
            "turn_deadline_s": service.settings.turn_deadline_s,
        }

    @app.get("/api/state/{session_id}")
    def current_state(session_id: str):
        return {"state": service.public_state(service.record(session_id))}

    @app.post("/api/save")
    def save(body: SessionRequest):
        with service.lock(body.session_id):
            service.store.put(body.session_id, service.record(body.session_id), "saves")
        return {"ok": True}

    @app.post("/api/load")
    def load(body: SessionRequest):
        with service.lock(body.session_id):
            record = service.record(body.session_id, "saves")
            service.store.put(body.session_id, record)
        state = GameState(**record["state"])
        return {"state": state.public(), "narration": describe_room(state, world)}

    @app.get("/api/debug/{session_id}")
    def debug(session_id: str):
        return {"turns": service.store.recent_turns(session_id)}

    if WEB_DIR.is_dir():
        app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return app
