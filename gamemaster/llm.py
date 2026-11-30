"""The only code that talks to a model, through an OpenAI-compatible API.

Measured on qwen3:4b (see DECISIONS.md): without a JSON schema, or with thinking
left on, the model spends its token budget reasoning. So every call asks for
thinking off AND a schema.
"""

import httpx

# Optional request fields, dropped one at a time if a server rejects them.
OPTIONAL_FIELDS = ("reasoning_effort", "response_format")
MAX_TOKENS = {"parse": 250, "narrate": 200, "shopkeeper": 200}
TEMPERATURE = {"parse": 0.0, "narrate": 0.6, "shopkeeper": 0.6}


class ModelUnavailable(Exception):
    """The model could not be reached or did not answer in time."""


class HttpLLM:
    def __init__(self, base_url: str, model: str, api_key: str):
        self.model = model
        self._unsupported: set[str] = set()
        self._client = httpx.Client(
            base_url=base_url.rstrip("/") + "/", headers={"Authorization": f"Bearer {api_key}"}
        )

    def complete(self, task: str, messages: list, schema: dict, timeout: float) -> str:
        body = {
            "model": self.model,
            "messages": messages,
            "temperature": TEMPERATURE[task],
            "max_tokens": MAX_TOKENS[task],
            "reasoning_effort": "none",
            "response_format": {"type": "json_schema", "json_schema": {"name": task, "schema": schema}},
        }
        while True:
            sent = {k: v for k, v in body.items() if k not in self._unsupported}
            try:
                response = self._client.post("chat/completions", json=sent, timeout=timeout)
            except httpx.HTTPError as error:
                raise ModelUnavailable(f"{type(error).__name__}: {error}") from error
            if response.status_code == 400:
                rejected = next((f for f in OPTIONAL_FIELDS if f in sent and f in response.text), None)
                if rejected:
                    self._unsupported.add(rejected)
                    continue
            if response.status_code != 200:
                raise ModelUnavailable(f"model server returned {response.status_code}")
            try:
                return response.json()["choices"][0]["message"].get("content") or ""
            except (ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
                raise ModelUnavailable("model server sent an unreadable response") from error
