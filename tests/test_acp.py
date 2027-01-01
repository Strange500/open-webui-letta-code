"""Contrats ACP sur un vrai socket Unix temporaire, hors ligne et sans modèle."""

import asyncio
import json
import os
import socket
import tempfile
import unittest
from unittest.mock import patch

import personnel_acp as acp


class AcpTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = directory.name + "/acp.sock"
        self.clients = asyncio.Queue()
        self.prompt = "Bonjour !\nLa météo à Zürich ? ☂"
        if os.environ.get("ACP_TEST_SOCKETPAIR") == "1":
            # Exécuteurs sans droit de créer un socket nommé. Seul le raccord
            # change, les flux et les échanges passent encore par AF_UNIX.
            self.enterContext(patch.object(asyncio, "open_unix_connection", self.pair))
            return
        self.server = await asyncio.start_unix_server(
            lambda r, w: self.clients.put_nowait((r, w)), self.path,
        )
        self.addAsyncCleanup(self.server.wait_closed)
        self.addCleanup(self.server.close)

    async def pair(self, path, *, limit):
        if path != self.path:
            raise FileNotFoundError(path)
        client, server = socket.socketpair()
        self.clients.put_nowait(await asyncio.open_connection(sock=server))
        return await asyncio.open_connection(sock=client, limit=limit)

    async def connect(self):
        self.flow = acp.stream(self.path, self.prompt)
        self.task = asyncio.create_task(anext(self.flow))
        self.addAsyncCleanup(self.stop, self.task, self.flow)
        self.reader, self.writer = await asyncio.wait_for(self.clients.get(), 2)
        self.addAsyncCleanup(self.writer.wait_closed)
        self.addCleanup(self.writer.close)
        self.assertEqual(await self.read(), {
            "id": 1, "method": "initialize",
            "params": {
                "protocolVersion": 1, "clientCapabilities": {},
                "clientInfo": {"name": "personnel", "version": "1"},
            },
        })

    async def stop(self, task, flow):
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await flow.aclose()

    async def read(self):
        msg = json.loads(await asyncio.wait_for(self.reader.readline(), 2))
        self.assertEqual(msg.pop("jsonrpc"), "2.0")
        return msg

    def send(self, **fields):
        raw = json.dumps({"jsonrpc": "2.0", **fields}, ensure_ascii=False).encode()
        self.writer.write(raw + b"\n")

    def update(self, text="privé", kind="agent_message_chunk", sid="s", media="text"):
        self.send(method="session/update", params={
            "sessionId": sid,
            "update": {"sessionUpdate": kind, "content": {"type": media, "text": text}},
        })

    async def new_session(self):
        await self.connect()
        self.send(id=1, result={
            "protocolVersion": 1, "agentCapabilities": {},
            "authMethods": [{"id": "browser", "name": "Connexion"}],
        })
        self.assertEqual(await self.read(), {
            "id": 2, "method": "session/new", "params": {"cwd": "/work", "mcpServers": []},
        })

    async def turn(self):
        await self.new_session()
        self.update()  # Les événements reçus avant le tour ne sont pas la réponse.
        self.send(id=2, result={"sessionId": "s"})
        self.assertEqual(await self.read(), {
            "id": 3, "method": "session/prompt", "params": {
                "sessionId": "s", "prompt": [{"type": "text", "text": self.prompt}],
            },
        })

    async def expect_cancel(self):
        self.assertEqual(await self.read(), {
            "method": "session/cancel", "params": {"sessionId": "s"},
        })

    async def test_stream_and_filter(self):
        await self.turn()
        self.update(sid="autre")
        self.update(kind="agent_thought_chunk")
        self.update(kind="user_message_chunk")
        self.update(kind="tool_call")
        self.update(media="resource")
        self.send(method="_extension", params={"text": "privé"})
        self.update("Déjà ")
        self.assertEqual(await asyncio.wait_for(self.task, 2), "Déjà ")
        # L'agent n'a pas encore terminé, le premier morceau est déjà visible.
        self.update("l’été 🌻")
        self.send(id=3, result={"stopReason": "end_turn"})
        self.assertEqual([x async for x in self.flow], ["l’été 🌻"])
        self.assertEqual(await asyncio.wait_for(self.reader.read(), 2), b"")

    async def test_never_authorize_tools(self):
        await self.turn()
        options = [
            {"kind": "allow_once", "optionId": "oui", "name": "Refuser"},
            {"kind": "reject_once", "optionId": "non", "name": "Non"},
        ]
        for offered, expected in (
            (options, {"outcome": "selected", "optionId": "non"}),
            (options[:1], {"outcome": "cancelled"}),
            (options + [{"kind": "allow_once", "optionId": "non"}], {"outcome": "cancelled"}),
        ):
            self.send(id=3, method="session/request_permission", params={
                "sessionId": "s", "options": offered, "toolCall": {"toolCallId": "t"},
            })
            self.assertEqual(await self.read(), {"id": 3, "result": {"outcome": expected}})
        for method in ("fs/read_text_file", "fs/write_text_file", "terminal/create",
                       "elicitation/create", "_extension"):
            self.send(id="x", method=method, params={"path": "privé"})
            result = await self.read()
            self.assertEqual(result["id"], "x")
            self.assertEqual(result["error"]["code"], -32601)
            self.assertNotIn("privé", str(result))
        self.update("Réponse")
        self.send(id=3, result={"stopReason": "end_turn"})
        self.assertEqual(await self.task, "Réponse")
        self.assertEqual([x async for x in self.flow], [])

    async def test_task_cancelled_even_with_pending_permission(self):
        await self.turn()
        self.task.cancel()
        await self.expect_cancel()
        self.send(id="p", method="session/request_permission", params={
            "sessionId": "s", "options": [{"kind": "reject_once", "optionId": "non"}],
        })
        self.assertEqual(await self.read(), {
            "id": "p", "result": {"outcome": {"outcome": "cancelled"}},
        })
        self.send(id=3, result={"stopReason": "cancelled"})
        with self.assertRaises(asyncio.CancelledError):
            await self.task

    async def test_aclose_after_first_chunk(self):
        await self.turn()
        self.update("Début")
        self.assertEqual(await self.task, "Début")
        closing = asyncio.create_task(self.flow.aclose())
        await self.expect_cancel()
        self.send(id=3, result={"stopReason": "cancelled"})
        await closing

    async def test_turn_deadline(self):
        with patch.object(acp, "_TURN_SECONDS", 0.1):
            await self.turn()
            await self.expect_cancel()
            self.send(id=3, result={"stopReason": "cancelled"})
            with self.assertRaisesRegex(acp.AcpError, "Délai"):
                await self.task

    async def test_version_mismatch(self):
        await self.connect()
        self.send(id=1, result={"protocolVersion": 2})
        with self.assertRaisesRegex(acp.AcpError, "version 1"):
            await self.task
        self.assertEqual(await self.reader.read(), b"")

    async def test_setup_deadline(self):
        with patch.object(acp, "_SETUP_SECONDS", 0.1):
            await self.connect()
            with self.assertRaisesRegex(acp.AcpError, "Délai"):
                await self.task
            self.assertEqual(await self.reader.read(), b"")

    async def test_bounded_cancellation(self):
        await self.turn()
        with patch.object(acp, "_CLOSE_SECONDS", 0.1):
            self.task.cancel()
            await self.expect_cancel()
            self.assertEqual(await asyncio.wait_for(self.reader.read(), 2), b"")
            with self.assertRaises(asyncio.CancelledError):
                await self.task

    async def test_partial_text_followed_by_error(self):
        await self.turn()
        self.update("Début")
        self.send(id=3, error={"code": -32603, "message": "privé"})
        self.assertEqual(await self.task, "Début")
        with self.assertRaises(acp.AcpError) as cm:
            await anext(self.flow)
        self.assertNotIn("privé", str(cm.exception))
        self.assertEqual(await self.reader.read(), b"")

    async def test_no_interactive_auth_or_error_details(self):
        await self.new_session()
        self.send(id=2, error={"code": -32000, "message": "privé", "data": {"token": "privé"}})
        with self.assertRaisesRegex(acp.AcpError, "Authentification") as cm:
            await self.task
        self.assertNotIn("privé", str(cm.exception))
        self.assertEqual(await self.reader.read(), b"")

    async def test_malformed_stream(self):
        for frame in (b'{invalid}\n', b'\xff\n', b'[]\n', b'{"jsonrpc":"2.0","id":true,"result":{}}\n',
                      b'{"jsonrpc":"2.0","id":2,"result":{}}\n', b'{"jsonrpc":"2.0","id":1}'):
            with self.subTest(frame=frame):
                await self.connect()
                self.writer.write(frame)
                self.writer.write_eof()
                with self.assertRaises(acp.AcpError):
                    await self.task

    async def test_transport_limits(self):
        for limit in ("_MAX_LINE", "_MAX_RECEIVED", "_MAX_MESSAGES"):
            with self.subTest(limit=limit), patch.object(acp, limit, 256 if limit != "_MAX_MESSAGES" else 1):
                await self.connect()
                self.send(method="_ping", params={"padding": "x" * 256})
                self.send(id=1, result={"protocolVersion": 1})
                with self.assertRaisesRegex(acp.AcpError, "taille"):
                    await self.task

    async def test_incomplete_or_empty_response(self):
        for reason in ("max_tokens", "max_turn_requests", "refusal", "cancelled", "other", "end_turn"):
            with self.subTest(reason=reason):
                await self.turn()
                self.send(id=3, result={"stopReason": reason})
                with self.assertRaises(acp.AcpError):
                    await self.task

    async def test_reject_invalid_input_and_absent_socket(self):
        for path, prompt in (("relative", "test"), ("\x00abstract", "test"), (self.path, " "),
                             (self.path, "é" * acp._MAX_PROMPT), (self.path + "-privé", "test")):
            with self.assertRaises(acp.AcpError) as cm:
                await anext(acp.stream(path, prompt))
            self.assertNotIn("privé", str(cm.exception))
        self.assertTrue(self.clients.empty())


if __name__ == "__main__":
    unittest.main()
