"""Start the server: python -m gamemaster"""

import contextlib
import os
import threading

import uvicorn

from . import parser
from .api import create_app
from .engine import new_state
from .llm import ModelUnavailable


def warm_up(service) -> None:
    """Load the model before the first player turn. A cold call took over 20 s on a laptop."""
    messages = parser.messages_for("look around", new_state(service.world), service.world, [])
    with contextlib.suppress(ModelUnavailable):
        service.llm.complete("parse", messages, parser.SCHEMA, timeout=180)


if __name__ == "__main__":
    app = create_app()
    if not app.state.service.settings.mock:
        threading.Thread(target=warm_up, args=(app.state.service,), daemon=True).start()
    uvicorn.run(app, host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8000")))
