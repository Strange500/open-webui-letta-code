"""Integration with the verified Letta 0.34.12 wheel payload on Linux x86_64."""

import asyncio
import hashlib
from types import SimpleNamespace
from unittest.mock import AsyncMock, call, patch
import json
import os
from pathlib import Path
import secrets
import socket
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from subprocess import DEVNULL, Popen, check_output

import pipe
from provider_fixture import check_switch, local_provider
from test_mcp import check_mcp


async def status(label):
    print(label)


def stub_responses(app):
    js = app.read_text()
    hook = "client.responses.create(params, requestOptions).withResponse()"
    memory = "content: injectCoreMemory(options.agent.system, coreMemory),"
    assert js.count(hook) == 2 and js.count(memory) == 1
    js = js.replace(hook, "fixtureResponse(params, model, apiKey)")
    js = js.replace(memory, "content: injectCoreMemory(options.agent.system, fixtureMemory = coreMemory),")
    shebang, _, body = js.partition("\n")
    app.write_text(shebang + "\n" + Path(__file__).with_name("responses.js").read_text() + body)


async def check_responses(agent):
    path = []
    with closing(sqlite3.connect(":memory:")) as db, patch.dict(
        os.environ, PERSONNEL_GITHUB_REPOS="example/project"
    ):
        for index in range(3):
            mid = f"a{index}"
            path.append((f"u{index}", "user", "Reply OK"))
            counts = {}
            output = "".join([part async for part in pipe.execute(
                pipe.Ledger(db, "responses"), agent, mid, path, "default",
                status, lambda _: False, usage=counts
            )])
            assert output == "OK"
            path.append((mid, "assistant", output))
            assert counts == dict(
                prompt_tokens=4712 if index == 2 else 21224,
                completion_tokens=5, total_tokens=21229, context_tokens=21229,
                cached_input_tokens=16384 if index == 2 else 0,
                cache_write_tokens=128 if index == 2 else 0,
                reasoning_tokens=3 if index == 2 else 0,
            ), counts


def upload_fixture(home, *, data=b"{ services.demo.enable = true; }", name="demo.nix", mime=None, question="ping-0"):
    # WebUI API doubles, actual local bytes. Letta and its ledger restart below.
    fid = "00000000-0000-4000-8000-000000000001"
    path = home / f"{fid}_{name}"
    path.write_bytes(data)
    row = SimpleNamespace(id=fid, user_id="owner", filename=name, path=str(path),
                          meta=dict(content_type=mime, size=len(data), file_hash=hashlib.sha256(data).hexdigest()))
    link = SimpleNamespace(file_id=fid, chat_id="chat", message_id="u0", user_id="owner")

    saved = dict(user_id="owner", role="user", content=question,
                 files=[dict(type="file", id=fid, name=name, status="uploaded", url=fid, content_type=mime)])
    chat = SimpleNamespace(id="chat", user_id="owner", chat={"history": {"messages": {"u0": saved}}})

    class LocalStorageProvider:
        get_file = staticmethod(str)

    return fid, {
        "open_webui.config": SimpleNamespace(UPLOAD_DIR=home),
        "open_webui.storage.provider": SimpleNamespace(
            Storage=LocalStorageProvider(), LocalStorageProvider=LocalStorageProvider),
        "open_webui.models.chats": SimpleNamespace(Chats=SimpleNamespace(
            get_chat_by_id_and_user_id=AsyncMock(return_value=chat),
            get_chat_files_by_chat_id_and_message_id=AsyncMock(return_value=[link]))),
        "open_webui.models.files": SimpleNamespace(Files=SimpleNamespace(
            get_owner_ids_by_file_ids=AsyncMock(return_value={fid: "owner"}),
            get_file_metadatas_by_ids=AsyncMock(return_value=[row]),
            get_file_by_id_and_user_id=AsyncMock(return_value=row))),
    }


async def check_pdf(agent, home):
    from pdf_fixture import document

    question = "!pdf 2,4 fixture-pdf"
    fid, modules = upload_fixture(
        home, data=document("COVER", "Price: 42", "OMITTED", "Price: 86"),
        name="demo.pdf", mime="application/pdf", question=question,
    )
    path = [("u0", "user", question, (fid,))]
    with closing(sqlite3.connect(":memory:")) as db, patch.dict(sys.modules, modules):
        output = [part async for part in pipe.execute(
            pipe.Ledger(db, "pdf"), agent, "a", path, "default", status,
            AsyncMock(return_value=True), source=("chat", "owner")
        )]
        assert output == ["OK"]


async def check_images(agent, home):
    from io import BytesIO
    from PIL import Image

    tested = set()
    for index, profile in enumerate(pipe.PROFILES):
        fmt = "JPEG" if index % 2 else "PNG"
        raw = BytesIO()
        Image.new("RGB", (96, 64), "orange").save(raw, fmt)
        mime = "image/" + fmt.lower()
        model = "openai/" + (profile.rsplit("-", 1)[0] if index else "gpt-6-astra")
        tested.add(model)
        question = f"fixture {model} {fmt}"
        fid, modules = upload_fixture(home, data=raw.getvalue(), name="capture." + fmt.lower(),
                                      mime=mime, question=question)
        path = [("u0", "user", question, (fid,), mime)]
        with closing(sqlite3.connect(":memory:")) as db, patch.dict(sys.modules, modules):
            ledger = pipe.Ledger(db, "image-" + profile)
            output = [part async for part in pipe.execute(
                ledger, agent, "a", path, profile, status, AsyncMock(return_value=True), source=("chat", "owner")
            )]
            assert output == ["OK"]
            path.extend([("a", "assistant", "OK"), ("v", "user", "Text follow-up")])
            output = [part async for part in pipe.execute(
                ledger, agent, "b", path, profile, status, None, source=("chat", "owner")
            )]
            assert output == ["OK"]
            assert db.execute("SELECT COUNT(DISTINCT conversation) FROM turns").fetchone() == (2,)
    assert tested == pipe.IMAGE_MODELS


async def run(home, payload):
    async with local_provider() as fixture:
        await check_runtime(home, payload, fixture)


async def check_runtime(home, payload, fixture):
    cli = [payload / "bin/node", payload / "app/letta.js", "--backend", "local"]
    env = dict(
        HOME=str(home),
        PATH=os.environ["PATH"],
        DO_NOT_TRACK="1",
        LETTA_LOCAL_BACKEND_EXECUTOR="deterministic",
        # Keep automatic local endpoint discovery away from host services.
        OLLAMA_BASE_URL=fixture.url + "/unused",
        LMSTUDIO_BASE_URL=fixture.url + "/unused",
        LLAMA_CPP_BASE_URL=fixture.url + "/unused",
    )
    os.environ["CREDENTIALS_DIRECTORY"] = str(home)
    token = home / "letta-token"
    token.write_text(secrets.token_hex(32))
    agent = json.loads(
        check_output(
            [
                *cli,
                "agents",
                "create",
                "--name",
                "Personnel",
                "--pinned",
                "--model",
                "openai/gpt-6-astra",
            ],
            env=env,
            stderr=DEVNULL,
        )
    )["id"]
    check_mcp(cli, env, agent)
    # Nonfunctional provider metadata solely for the bundled pi-ai catalog.
    auth = home / ".letta/lc-local-backend/providers/auth.json"
    auth.parent.mkdir(exist_ok=True)
    auth.write_text(
        json.dumps(
            dict(
                version=1,
                providers=dict(
                    openai=dict(
                        id="fixture",
                        name="openai",
                        provider_type="openai",
                        provider_category="byok",
                        auth=dict(type="oauth", access="fixture", expires=4102444800000),
                    )
                ),
            )
        )
    )
    agents = home / ".letta/agents"
    agents.mkdir(exist_ok=True)
    worker = "personnel-research.md"
    shutil.copy(Path(__file__).resolve().parents[1] / worker, agents / worker)
    os.environ["PERSONNEL_RESEARCH"] = "1"
    paths = {k: [] for k in pipe.PROFILES}
    folders = {
        "default": ("red", "Only RED"),
        "gpt-6-luna-low": ("red", "Only RED"),
        "gpt-6.1-sol-medium": ("blue", "Only BLUE"),
    }
    copy = home / "fixture"
    app = copy / "app/letta.js"
    fid, modules = upload_fixture(home)
    for iteration in range(5):
        if iteration == 2:
            # Replace only the deterministic provider in a private copy. Keep the
            # actual tool runner, queue, listener and local backend unmodified.
            shutil.copytree(payload, copy)
            js = app.read_text()
            a = js.index("class DeterministicPongExecutor {")
            b = js.index("function isReflectionTurn", a)
            app.write_text(js[:a] + Path(__file__).with_name("delegate.js").read_text() + js[b:])
            cli[1] = app
        elif iteration == 3:
            # Exercise the actual Responses adapter in the disposable home.
            shutil.copyfile(payload / "app/letta.js", app)
            stub_responses(app)
            del env["LETTA_LOCAL_BACKEND_EXECUTOR"]
        elif iteration == 4:
            cli[1] = payload / "app/letta.js"
            fixture.configure(auth)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        url = f"ws://127.0.0.1:{port}"
        pipe.URL = url + "/ws"
        # Use the wheel's Node for subprocesses as well. A direct JS
        # shebang would require /usr/bin/env and a host node on PATH.
        env["LETTA_CODE_BIN"] = str(cli[0])
        env["LETTA_CODE_BIN_ARGS_JSON"] = json.dumps([str(cli[1])])
        server = Popen(
            [
                *cli,
                "server",
                "--listen",
                url,
                "--openai-api",
                "--ws-auth",
                "capability-token",
                "--ws-token-file",
                token,
            ],
            env=env,
            cwd=home,
            stdout=DEVNULL,
            stderr=DEVNULL,
        )
        try:
            for _ in range(100):
                with socket.socket() as sock:
                    if sock.connect_ex(("127.0.0.1", port)) == 0:
                        break
                await asyncio.sleep(0.1)
            if iteration == 0:
                await check_switch(home, agent, fixture, status, initial=True)
            if iteration == 4:
                await check_switch(home, agent, fixture, status)
                continue
            if iteration == 3:
                await check_responses(agent)
                await check_images(agent, home)
                await check_pdf(agent, home)
                rows = (home / "sizes.jsonl").read_text().splitlines()
                assert len(rows) == 3
                for index, line in enumerate(rows):
                    sizes = json.loads(line)
                    assert bool(sizes["history"]) == bool(index)
                    assert all(pipe.counter(v) for v in sizes.values())
                    print("fixture sizes", sizes)
                continue
            if iteration == 2:
                async with pipe.aiohttp.ClientSession() as session:
                    async with await pipe.connect(session) as ws:
                        await ws.send_json(dict(type="chatgpt_usage_read", request_id="quota", target="local"))
                        async with asyncio.timeout(5):
                            while True:
                                reply = await pipe.receive(ws)
                                if reply.get("request_id") == "quota":
                                    assert reply["type"] == "chatgpt_usage_read_response"
                                    assert reply["success"] is False  # disposable home has no credentials
                                    break
                states = []

                async def track(label):
                    states.append(label)
                    await status(label)

                confirmations = []

                async def reject(event):
                    confirmations.append(event["data"]["tool_call"]["name"])
                    return False

                with closing(sqlite3.connect(home / "test.db")) as db:
                    async def approve(event):
                        assert event["type"] == "input"
                        return "public test"

                    responses = [[{"url": f"https://{host}.example.org/"}] for host in ("first", "second")]
                    with patch("pipe.search_public", side_effect=responses) as mock, patch(
                        "pipe.read_page", return_value="page-cleaned"
                    ) as fetch:
                        result = [part async for part in pipe.execute(
                            pipe.Ledger(db, "web"), agent, "turn",
                            [("u", "user", "fixture-web")], "default", status, approve
                        )]
                        assert mock.call_args_list == [call("public test"), call("public test")]
                        fetch.assert_awaited_once_with(pipe.page_url("https://second.example.org/"))
                        assert result == ["searched and read"], result
                    with patch.dict(os.environ, PERSONNEL_DEV_FILES="demo.py",
                                    PERSONNEL_DEV_SOCKET="/unused", PERSONNEL_DEV_REVISION="a"*40), patch(
                        "pipe.test_patch", return_value="fixture-patch-result"
                    ) as test_patch:
                        result = [part async for part in pipe.execute(
                            pipe.Ledger(db, "dev"), agent, "turn",
                            [("u", "user", "!dev fixture-dev\nx\ny")], "default", track, approve,
                            pipe.Preferences(web=False)
                        )]
                        test_patch.assert_awaited_once_with(dict(path="demo.py", old="x", new="y"),
                                                          approve, track, "!dev fixture-dev\nx\ny")
                        assert result == ["tested offline"], result

                    async def consent(event):
                        assert event["type"] == "confirmation"
                        assert event["data"]["tool_call"]["arguments"]["Cible"] == "main:demo.py"
                        return True

                    with patch.dict(os.environ, PERSONNEL_GITHUB_REPOS="example/project"), patch(
                        "pipe.github_data", return_value={"text": "verified-blob", "sha": "a"*40}
                    ) as read:
                        result = [part async for part in pipe.execute(
                            pipe.Ledger(db, "github"), agent, "turn",
                            [("u", "user", "fixture-github")], "default", track, consent
                        )]
                        read.assert_awaited_once()
                        assert result == ["read file"], result
                    async def decline_worker(event):
                        assert event["type"] == "confirmation"
                        fields = event["data"]["tool_call"]["arguments"]
                        assert fields["Type"] == "general-purpose"
                        assert "unrestricted" in fields["Mode"] and "Shell" in fields["Droits"]
                        assert "PRIVATE" not in str(event) and "fixture-manual" not in str(event)
                        return False

                    result = [part async for part in pipe.execute(
                        pipe.Ledger(db, "manual"), agent, "turn",
                        [("u", "user", "fixture-manual")], "default", track, decline_worker,
                        preferences=pipe.Preferences(preset="Prudent"),
                    )]
                    assert "Refus utilisateur" in states and not any("Agent " in s for s in states)
                    counts = {}
                    output = [part async for part in pipe.execute(
                        pipe.Ledger(db, "counts"), agent, "turn",
                        [("u", "user", "fixture-counters")], "default", status, None, usage=counts
                    )]
                    assert "".join(output) == "counted"
                    assert counts["total_tokens"] == 130 and counts["context_tokens"] == 115
                    assert counts["cached_input_tokens"] == 20 and counts["reasoning_tokens"] == 2
                    try:
                        async for _ in pipe.execute(
                            pipe.Ledger(db, "failure"),
                            agent,
                            "turn",
                            [("u", "user", "fixture-provider-error")],
                            "default",
                            status,
                            None,
                        ):
                            raise AssertionError("Unexpected public text")
                    except pipe.FinishedError as exc:
                        assert "Limite d’utilisation" in str(exc) and "PRIVATE" not in str(exc), (
                            str(exc)
                        )
                    else:
                        raise AssertionError("Expected terminal provider failure")
                    async with asyncio.timeout(120):
                        chunks = []
                        async for part in pipe.execute(
                            pipe.Ledger(db, "delegation"),
                            agent,
                            "turn",
                            [("u", "user", "fixture-delegate")],
                            "default",
                            track,
                            reject,
                        ):
                            chunks.append(part)

                        assert (
                            len({s.split(" · ")[0] for s in states if " · terminé" in s}) == 3
                        )
                        assert not confirmations
                        assert states.count("Recherche déléguée · gpt-6-luna-low") == 3
                        assert chunks[0] == "launched" and chunks[-1].strip() == "summary"
                continue
            for profile, path in paths.items():
                attached = profile == "gpt-6-astra-low"
                with closing(sqlite3.connect(home / "test.db")) as db, patch.dict(sys.modules, modules):
                    mid = f"a{iteration}"
                    folder, prompt = folders.get(profile, (None, ""))
                    entry = (f"u{iteration}", "user", f"ping-{iteration}")
                    path.append((*entry, (fid,)) if attached and not iteration else entry)
                    accept = AsyncMock(return_value=True) if attached and not iteration else None
                    output = "".join(
                        [
                            part
                            async for part in pipe.execute(
                                pipe.Ledger(db, profile, folder, prompt),
                                agent, mid, path, profile, status, accept, source=("chat", "owner")
                            )
                        ]
                    )
                    assert output == "pong"
                    cid = db.execute(
                        "SELECT conversation FROM turns WHERE chat=? AND message=?", (profile, mid)
                    ).fetchone()[0]
                    async with pipe.aiohttp.ClientSession() as session:
                        async with await pipe.connect(session) as ws:
                            page, _ = await pipe.request(
                                ws, "conversation_messages_list", conversation_id=cid,
                                query={"order": "asc", "limit": 20},
                            )
                        users = [
                            pipe.assistant_text(m) for m in page["messages"]
                            if m["message_type"] == "user_message"
                        ]
                        assert len(users) == iteration + 1
                        # The listener adds its own device reminder to each input.
                        # Count markers before removing that prefix for comparisons.
                        assert sum(u.count('"system_prompt"') for u in users) == int(bool(prompt))
                        users = [u.rpartition("</system-reminder>")[2] for u in users]
                        if attached:
                            assert users[0].startswith("ping-0")
                            assert sum(u.count("services.demo.enable") for u in users) == 1
                            if accept:
                                accept.assert_awaited_once()
                        elif prompt:
                            assert json.loads(users[0].splitlines()[1]) == {"system_prompt": prompt}
                            assert users[0].endswith("\n\nping-0")
                        else:
                            assert users[0] == "ping-0"
                        if iteration:
                            assert users[1] == "ping-1"
                            print(profile, "file" if attached else "folder" if prompt else "plain", "then plain after restart: OK")
                        assert (
                            await pipe.recover(
                                session,
                                dict(agent_id=agent, conversation_id=cid),
                                pipe.digest([profile, mid]),
                                "po",
                            )
                            == "ng"
                        )
                    path.append((mid, "assistant", output))
                    assert db.execute(
                        "SELECT COUNT(DISTINCT conversation) FROM turns WHERE chat=?", (profile,)
                    ).fetchone() == (1,)
            with closing(sqlite3.connect(home / "test.db")) as db:
                assert db.execute("SELECT COUNT(DISTINCT conversation) FROM turns").fetchone() == (
                    len(paths),
                )
        finally:
            server.terminate()
            server.wait(timeout=15)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(asyncio.wait_for(run(Path(tmp), Path(sys.argv[1]).resolve()), 300))
