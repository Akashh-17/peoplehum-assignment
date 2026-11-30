"""The model client, tested against a fake HTTP server (no model needed)."""

import json

import httpx
import pytest

from gamemaster.llm import HttpLLM, ModelUnavailable

SCHEMA = {"type": "object"}


def client_with(handler):
    llm = HttpLLM("http://model.test/v1", "some-model", "secret")
    llm._client = httpx.Client(
        base_url="http://model.test/v1/", transport=httpx.MockTransport(handler),
        headers={"Authorization": "Bearer secret"},
    )
    return llm


def reply(content):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def ask(llm):
    return llm.complete("parse", [{"role": "user", "content": "hi"}], SCHEMA, timeout=5)


def test_every_request_asks_for_thinking_off_and_a_schema():
    seen = []
    llm = client_with(lambda request: seen.append(request) or reply("{}"))
    assert ask(llm) == "{}"
    body = json.loads(seen[0].content)
    assert str(seen[0].url) == "http://model.test/v1/chat/completions"
    assert (body["model"], body["reasoning_effort"]) == ("some-model", "none")
    assert body["response_format"]["json_schema"]["schema"] == SCHEMA


def test_an_optional_field_the_server_rejects_is_dropped_and_remembered():
    bodies = []

    def handler(request):
        body = json.loads(request.content)
        bodies.append(body)
        if "reasoning_effort" in body:
            return httpx.Response(400, text="unknown field reasoning_effort")
        return reply("ok")

    llm = client_with(handler)
    assert (ask(llm), ask(llm)) == ("ok", "ok")
    assert ["reasoning_effort" in b for b in bodies] == [True, False, False]
    assert all("response_format" in b for b in bodies)


def raise_timeout(request):
    raise httpx.ReadTimeout("slow", request=request)


def raise_refused(request):
    raise httpx.ConnectError("refused", request=request)


@pytest.mark.parametrize(
    "handler",
    [
        raise_timeout,
        raise_refused,
        lambda request: httpx.Response(500, text="boom"),
        lambda request: httpx.Response(400, text="bad request"),
        lambda request: httpx.Response(200, text="<html>"),
        lambda request: httpx.Response(200, json={"choices": []}),
    ],
    ids=["timeout", "refused", "server error", "other 400", "not json", "no choices"],
)
def test_every_failure_is_reported_as_model_unavailable(handler):
    with pytest.raises(ModelUnavailable):
        ask(client_with(handler))
