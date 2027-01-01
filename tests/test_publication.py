"""Owner command through a Unix worker double and an HTTP GitHub double."""

import asyncio
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import socket
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch
import uuid

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestServer

import pipe
from publication import Broker


REPO = "example/connector"
BASE, HEAD = "a" * 40, "b" * 40
POLICY = {REPO: ("pipe.py",), "example/config": ()}
MESSAGE = "!pr pipe.py\nold value\nnew value"
DIFF = """diff --git a/pipe.py b/pipe.py
index 1111111..2222222 100644
--- a/pipe.py
+++ b/pipe.py
@@ -1 +1 @@
-old value
+new value
"""


class Publication(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "personnel").mkdir()
        endpoint = str(self.root / "dev")
        self.enterContext(patch.dict(os.environ, DATA_DIR=str(self.root), PERSONNEL_DEV_SOCKET=endpoint,
                                     PERSONNEL_DEV_REVISION=BASE, PERSONNEL_DEV_FILES="pipe.py",
                                     PERSONNEL_GITHUB_REPOS=" ".join(POLICY)))
        self.receipts = {}
        self.outcome, self.diff = "passed", DIFF
        open_unix = asyncio.open_unix_connection

        async def open_pair(path, *, limit):
            self.assertEqual(path, endpoint)
            client, server = socket.socketpair()
            task = asyncio.create_task(self.worker(*(await open_unix(sock=server))))
            self.addAsyncCleanup(asyncio.wait_for, task, 1)
            return await open_unix(sock=client, limit=limit)

        self.enterContext(patch("pipe.asyncio.open_unix_connection", side_effect=open_pair))
        app = web.Application()
        app.router.add_route("*", "/repos/" + REPO + "/{route:.*}", self.github)
        self.server = await self.enterAsyncContext(TestServer(app))
        self.client = await self.enterAsyncContext(aiohttp.ClientSession(trust_env=False))
        self.calls, self.pulls, self.refs = [], [], {"main": BASE}
        self.drop = self.branch = None
        self.restart()
        self.status = AsyncMock()
        self.enterContext(patch("pipe.connect", side_effect=AssertionError("unexpected Letta")))
        self.enterContext(patch("pipe.publication_broker", side_effect=lambda: self.broker))
        self.enterContext(patch.dict(sys.modules, {
            "open_webui.models.chats": SimpleNamespace(Chats=SimpleNamespace(
                get_chat_by_id_and_user_id=AsyncMock(side_effect=lambda *_: self.record))),
            "open_webui.utils.misc": SimpleNamespace(get_output_text=lambda _: ""),
        }))

    def restart(self):
        journal = self.enterContext(closing(sqlite3.connect(self.root / "journal")))
        self.broker = Broker(REPO, POLICY, BASE, {"pipe.py": "old value\n"},
                             self.receipts.get, journal, self.request)

    async def worker(self, reader, writer):
        request = json.loads(await reader.readline())
        task = uuid.uuid4().hex
        result = dict(task=task, status=self.outcome, diff=self.diff, revision=request.pop("revision"))
        self.receipts[task] = (request, result)
        writer.write(json.dumps(result).encode() + b"\n")
        await writer.drain()
        writer.close()
        await writer.wait_closed()

    async def request(self, method, route, fields):
        options = {"params" if method == "GET" else "json": fields}
        async with self.client.request(method, self.server.make_url(route),
                                       allow_redirects=False, **options) as response:
            if response.status == 404 and method == "GET" and "/git/ref/heads/personnel/" in route:
                return None
            if response.status != (200 if method == "GET" else 201):
                raise ValueError
            return await response.json()

    async def github(self, request):
        route = request.match_info["route"]
        method = request.method
        data = dict(request.query) if method == "GET" else await request.json()
        self.calls.append((method, route, data))
        if "Authorization" in request.headers or "Cookie" in request.headers:
            raise web.HTTPForbidden()
        if method == "GET":
            if route.startswith("git/ref/heads/"):
                ref = route.removeprefix("git/ref/heads/")
                if ref not in self.refs:
                    raise web.HTTPNotFound()
                return web.json_response({"object": {"sha": self.refs[ref]}})
            if route == "git/commits/" + BASE:
                return web.json_response(dict(sha=BASE, tree=dict(sha="c" * 40)))
            if route == "pulls" and data.get("state") == "all":
                return web.json_response(self.pulls)
            if route == f"commits/{HEAD}/check-runs":
                return web.json_response(dict(total_count=1, check_runs=[
                    dict(id=7, name="contract", status="completed", conclusion="failure")]))
            if route == f"commits/{HEAD}/status":
                return web.json_response(dict(sha=HEAD, total_count=0, statuses=[]))
            raise web.HTTPNotFound()
        if method != "POST":
            raise web.HTTPForbidden()
        if route == "git/trees":
            result = dict(sha="d" * 40)
        elif route == "git/commits":
            result = dict(sha=HEAD, tree=dict(sha=data["tree"]), parents=[dict(sha=BASE)])
        elif route == "git/refs":
            self.branch = data["ref"].removeprefix("refs/heads/")
            if self.branch in self.refs or not self.branch.startswith("personnel/"):
                raise web.HTTPConflict()
            self.refs[self.branch] = data["sha"]
            result = dict(ref=data["ref"])
        elif route == "pulls":
            def ref(name):
                return dict(ref=name, repo=dict(full_name=REPO), sha=self.refs[name])
            result = dict(number=42, title=data["title"], body=data["body"], state="open",
                          head=ref(data["head"]), base=ref(data["base"]))
            self.pulls.append(result)
        else:
            raise web.HTTPForbidden()
        if self.drop == route:
            self.drop = None
            request.transport.close()
        return web.json_response(result, status=201)

    async def run_command(self, replies=(True, True), message=MESSAGE):
        self.call = AsyncMock(side_effect=replies)
        self.record = SimpleNamespace(id="chat", user_id="owner", folder_id=None, chat={"history": {
            "messages": {"u": dict(role="user", content=message, user_id="owner", parentId=None),
                         "a": dict(role="assistant", model="personnel.default", parentId="u")}}})
        with closing(sqlite3.connect(":memory:")) as db:
            return "".join([part async for part in pipe.execute(
                pipe.Ledger(db, "chat"), "agent", "a", [("u", "user", message)], "default",
                self.status, self.call, pipe.Preferences(preset="Autonome"), source=("chat", "owner"))])

    def writes(self):
        return [(route, fields) for method, route, fields in self.calls if method != "GET"]

    async def test_exact_review_and_failed_ci(self):
        result = await self.run_command()
        self.assertIn("PR #42", result)
        self.assertIn(HEAD, result)
        self.assertEqual(self.call.await_count, 2)
        args = self.call.await_args.args[0]["data"]["tool_call"]["arguments"]
        self.assertEqual((args["Dépôt"], args["Base"], args["SHA"], args["Fichier unique"],
                          args["Branche neuve"], args["Tests isolés"]),
                         (REPO, "main", BASE, "pipe.py", self.branch, "passed"))
        self.assertEqual(args["SHA-256 du diff"], hashlib.sha256(DIFF.encode()).hexdigest())
        self.assertEqual(args["Ligne du fichier"], 1)
        self.assertRegex(self.branch, "^personnel/[a-f0-9]{32}$")
        self.assertNotIn("old value", str(self.call.await_args_list) + str(self.status.await_args_list))
        self.assertEqual(self.writes(), [
            ("git/trees", dict(base_tree="c"*40, tree=[dict(path="pipe.py", type="blob",
                                                          mode="100644", content="new value\n")])),
            ("git/commits", dict(message=args["Titre"], tree="d"*40, parents=[BASE])),
            ("git/refs", dict(ref="refs/heads/" + self.branch, sha=HEAD)),
            ("pulls", dict(head=self.branch, base="main", title=args["Titre"], body=args["Corps"], draft=True)),
        ])

        async def get(_, repo, route, **params):
            return await self.request("GET", f"/repos/{repo}/{route}", params), False

        with patch("pipe.github_get", get):
            checks = await pipe.github_data(None, REPO, "ci", HEAD, 1)
        self.assertEqual(checks["checks"][0]["conclusion"], "failure")
        self.assertEqual(len(self.writes()), 4)
        self.assertEqual(self.refs["main"], BASE)

    async def test_refusals_and_local_failures(self):
        for response in (False, None, 1, "true", TimeoutError()):
            with self.assertRaises(pipe.Refused):
                await self.run_command((True, response))
        with self.assertRaises(pipe.Refused):
            await self.run_command((False,))
        self.assertEqual(self.call.await_count, 1)
        for self.outcome in ("failed", "timeout"):
            with self.assertRaises(pipe.Refused):
                await self.run_command()
            self.assertEqual(self.call.await_count, 1)
        self.assertFalse(self.calls)

    async def test_changed_evidence(self):
        for target in ("artifact", "message", "receipt", "base"):
            async def change(event):
                if event["data"]["tool_call"]["name"].startswith("PR "):
                    if target == "artifact":
                        name = event["data"]["tool_call"]["arguments"]["Diff privé"]
                        (self.root / "personnel/patches" / name).write_text(DIFF + "changed")
                    elif target == "message":
                        self.record.chat["history"]["messages"]["u"]["content"] += "!"
                    elif target == "receipt":
                        self.receipts.clear()
                    else:
                        self.refs["main"] = "e" * 40
                return True
            with self.assertRaises(pipe.Refused):
                await self.run_command(change)
        self.assertFalse(self.writes())

    async def test_disallowed_paths_repository_and_extra_hunks(self):
        for path in ("../pipe.py", ".github/workflows/test.yml", "other.py"):
            with self.assertRaises(pipe.Refused):
                await self.run_command(message=MESSAGE.replace("pipe.py", path))
            self.call.assert_not_awaited()
        with self.assertRaises(ValueError):
            Broker("other/repo", POLICY, BASE, {}, None, None, None)
        self.diff += "diff --git a/other b/other\n"
        with self.assertRaises(pipe.Refused):
            await self.run_command()
        self.assertFalse(self.calls)

    async def test_approval_scope_and_one_use(self):
        with patch.object(self.broker, "submit", wraps=self.broker.submit) as submit:
            await self.run_command()
            review, approval = submit.await_args.args
        before = len(self.calls)
        for key in ("title", "body", "branch", "base", "revision", "repository"):
            with self.assertRaises(ValueError):
                await self.broker.submit(review | {key: "changed"}, approval)
        with self.assertRaises(sqlite3.IntegrityError):
            await self.broker.submit(review, approval)
        self.assertEqual(len(self.calls), before)

    async def test_interrupted_ref_creation(self):
        self.drop = "git/refs"
        with self.assertRaises(pipe.Refused):
            await self.run_command()
        self.restart()
        self.assertIn("PR #42", await self.run_command())
        self.assertEqual(len(self.writes()), 4)

    async def test_interrupted_pr_existing_closed_or_missing(self):
        self.drop = "pulls"
        with self.assertRaises(pipe.Refused):
            await self.run_command()
        self.restart()
        self.assertIn("PR #42", await self.run_command())
        self.pulls[0]["state"] = "closed"
        with self.assertRaises(pipe.Refused):
            await self.run_command()
        self.pulls.clear()
        with self.assertRaises(pipe.Refused):
            await self.run_command()
        self.assertEqual(len(self.writes()), 4)

    async def test_foreign_head_or_retitled_pr(self):
        await self.run_command()
        self.pulls[0]["title"] = "changed"
        with self.assertRaises(pipe.Refused):
            await self.run_command()
        self.refs[self.branch] = "e" * 40
        with self.assertRaises(pipe.Refused):
            await self.run_command()
        self.assertEqual(len(self.writes()), 4)


if __name__ == "__main__":
    unittest.main()
