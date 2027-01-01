"""Switch the unmodified Letta runtime to a keyless loopback provider."""

from contextlib import asynccontextmanager, closing
import json
import os
import sqlite3
from unittest.mock import patch

from aiohttp import web

import pipe


MODEL = "fixture/blue"
PROVIDER = "openai-compatible"
HANDLE = PROVIDER + "/" + MODEL


class Fixture:
    def __init__(self):
        self.listed = False
        self.calls = 0

    async def models(self, request):
        if "Authorization" in request.headers:
            raise web.HTTPForbidden()
        self.listed = True
        return web.json_response({"data": [{"id": MODEL, "object": "model"}]})

    async def completions(self, request):
        self.calls += 1
        data = await request.json()
        messages = json.dumps(data.get("messages"))
        if ("Authorization" in request.headers or not self.listed or
                data.get("model") != MODEL or data.get("stream") is not True or
                "blue-request" not in messages or "red-request" in messages):
            raise web.HTTPBadRequest()

        def chunk(delta, reason=None):
            event = dict(id="chatcmpl-fixture", object="chat.completion.chunk", model=MODEL,
                         created=1, choices=[dict(index=0, delta=delta, finish_reason=reason)])
            if reason:
                event["usage"] = dict(prompt_tokens=10, completion_tokens=2, total_tokens=12)
            return "data: " + json.dumps(event) + "\n\n"

        events = chunk(dict(role="assistant", content="blue-reply")) + chunk({}, "stop")
        return web.Response(text=events + "data: [DONE]\n\n", content_type="text/event-stream")

    def configure(self, auth):
        entry = dict(id="fixture-blue", name=PROVIDER, provider_type=PROVIDER,
                     provider_category="byok", base_url=self.url,
                     auth=dict(type="api", key="not-needed"))
        auth.write_text(json.dumps(dict(version=1, providers={PROVIDER: entry})))


@asynccontextmanager
async def local_provider():
    fixture = Fixture()
    app = web.Application()
    app.router.add_get("/v1/models", fixture.models)
    app.router.add_post("/v1/chat/completions", fixture.completions)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        fixture.url = f"http://127.0.0.1:{runner.addresses[0][1]}/v1"
        yield fixture
    finally:
        await runner.cleanup()


async def check_switch(home, agent, fixture, status, *, initial=False):
    async def ask(chat, mid, path, profile):
        return "".join([part async for part in pipe.dispatch(
            pipe.Ledger(db, chat, fresh=len(path) == 1), agent, mid, path, profile,
            status, None, pipe.Preferences(web=False), {}, source=(chat, "owner"),
        )])

    first = [("u1", "user", "red-request")]
    # 0.34.12 uses the provider-native model ID for a unique catalog entry.
    model = dict(id=MODEL, handle=HANDLE, effort="", label="Loopback")
    with closing(sqlite3.connect(home / "providers.db")) as db, patch.dict(
        os.environ, PERSONNEL_MODELS=json.dumps({"blue": model})
    ):
        if initial:
            assert await ask("red", "a1", first, "default") == "pong"
            return
        # A change in the selected provider must not replay old text, even
        # after a restart. Only a fresh chat can reach the new endpoint.
        followup = first + [("a1", "assistant", "pong"), ("u2", "user", "blue-request")]
        try:
            await ask("red", "a2", followup, "blue")
        except pipe.Refused as error:
            assert str(error) == pipe.NEW_CHAT
        else:
            raise AssertionError("Provider crossover was allowed")
        assert fixture.calls == 0
        assert await ask("blue", "a1", followup[-1:], "blue") == "blue-reply"
        assert fixture.listed and fixture.calls == 1
        print("Provider switch: persisted refusal, keyless local discovery and SSE OK")
