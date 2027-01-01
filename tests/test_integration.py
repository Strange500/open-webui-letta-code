"""Saved owner chats through the deployed Pipe surface and fixture transports."""
import asyncio
import json
import os
import unittest
from unittest.mock import AsyncMock, patch

import pipe
import test_pipe


class Routing(test_pipe.WebUIFixture):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.ok = AsyncMock(return_value=True)
        self.no = AsyncMock(return_value=False)

    async def test_local_github_and_health_never_enter_model_history(self):
        public = json.dumps({"untrusted_github_data": {"title": "```<tag>"},"page": 1})
        with patch.dict(os.environ, PERSONNEL_GITHUB_REPOS="owner/repo"), \
                patch.object(pipe, "github_read", AsyncMock(return_value=public)) as read:
            self.assertIn("Letta", "".join(await self.ask(text="!état")))
            await self.ask(chat="B", text="!github owner/repo pr 1", call=self.no)
            await self.ask(chat="C", text="!github other/repo pr 2", call=self.ok)
            await self.ask(chat="D", text="!github owner/repo pr 1", call=self.ok,
                           valves=pipe.Preferences(web=False))
            read.assert_not_awaited()
            out = await self.ask(mid="a2", parent="a1", text="!github owner/repo pr 42", call=self.ok)
            self.assertNotIn("<tag>", "".join(out))
            self.assertEqual(read.await_args.args[0], dict(repo="owner/repo", action="pr", target="42", page=1))
            self.assertEqual(self.connections, 0)
            await self.ask(mid="a3", parent="a2", text="suite")
            self.assertEqual([x[1] for x in self.inputs], ["suite"])

    async def test_web_acp_separate_search_and_transmission_approvals(self):
        sent = []
        async def service(socket, prompt):
            sent.append(prompt)
            yield "ok"
        with patch.dict(os.environ, PERSONNEL_ACP_SOCKET="/run/test.sock"), \
                patch.object(pipe.extension("acp"), "stream", service), \
                patch.object(pipe, "search_public", return_value=[{"url": "https://example.org"}]) as search:
            for chat, decisions in [("A", [False]), ("B", [True, False]), ("C", [True, True])]:
                await self.ask(chat=chat, profile="acp", text="!web WebUI\nquestion",
                               call=AsyncMock(side_effect=decisions))
            self.assertEqual(search.call_count, 2)
            search.assert_called_with("WebUI")
            self.assertEqual(len(sent), 1)
            self.assertIn("https://example.org", sent[0])
            self.assertFalse(self.connections)

    async def test_recheck_source_after_confirmation(self):
        async def change(_):
            self.chats["A"]["ua1"]["content"] = "modifié"
            return True

        with patch.dict(os.environ, PERSONNEL_ACP_SOCKET="/run/test.sock"), \
                patch.object(pipe.extension("acp"), "stream") as stream:
            out = await self.ask(text="initial", profile="acp", call=change)
            stream.assert_not_called()
            self.assertIn("modifiée", "".join(out))

    async def test_memory_never_replayed_or_accidentally_reused(self):
        first = await self.ask(text="!mémo ajouter NixOS appartient au projet Delta", call=self.ok)
        self.assertIn("enregistrée", "".join(first))
        show = await self.ask(mid="a2", parent="a1", text="!memo liste")
        self.assertIn("Delta", "".join(show))
        self.assertFalse(self.inputs)
        self.assertFalse(self.connections)
        await self.ask(mid="a3", parent="a2", text="Bonjour")
        cid, prompt = self.inputs[-1]
        self.assertEqual(prompt, "Bonjour")
        await self.ask(mid="a4", parent="a3", text="!avec-memo quel projet NixOS ?", call=self.ok)
        self.assertNotEqual(cid, self.inputs[-1][0])
        self.assertIn("Delta", self.inputs[-1][1])
        await self.ask(mid="a5", parent="a4", text="Suite")
        self.assertEqual(self.inputs[-1], (cid, "Suite"))
        self.chats["A"]["ua1"]["content"] = "Delta"
        result = await self.ask(mid="a6", user="ua1", text="Delta")
        self.assertIn("commande locale", "".join(result))
        self.assertEqual(len(self.inputs), 3)

    async def test_local_replay_branch_and_refusal(self):
        await self.ask(text="!memo ajouter fusée polaire", call=self.ok)
        await self.ask(mid="a2", parent="a1", text="!avec-memo fusée", call=self.no)
        self.assertFalse(self.connections)
        await self.ask(mid="a3", parent="a2", text="Original")
        self.chats["A"]["ua3"]["content"] = "Modifié"
        await self.ask(mid="a4", parent="a3", text="Suite")
        self.assertIn("Modifié", self.inputs[-1][1])
        self.assertNotIn("polaire", self.inputs[-1][1])
        self.assertNotIn("memo", self.inputs[-1][1])

    async def test_export_is_local_and_transparent(self):
        await self.ask(text="Écris")
        cid = self.inputs[0][0]
        with patch.object(pipe.extension("export"), "_store", AsyncMock(return_value="fileid")) as save:
            out = await self.ask(mid="a2", parent="a1", text="!export note.md", call=self.ok)
            self.assertIn("/api/v1/files/fileid/content", "".join(out))
            save.assert_awaited_once_with("owner", "note.md", self.chats["A"]["a1"]["content"].encode())
        await self.ask(mid="a3", parent="a2", text="Suite")
        self.assertEqual(self.inputs, [(cid, "Écris"), (cid, "Suite")])

    async def test_help_before_inference(self):
        result = await self.ask(text="!aide")
        self.assertIn("Commandes de Personnel", "".join(result))
        self.assertEqual(0, self.connections)
        await self.ask(mid="a2", parent="a1", text="ping")
        self.assertEqual(self.inputs[0][1], "ping")

    async def test_acp_requires_consent_and_no_letta_credentials(self):
        with patch.dict(os.environ, PERSONNEL_HARNESS="acp", PERSONNEL_ACP_SOCKET="/run/test.sock"):
            sent = []
            async def simulated(path, text):
                sent.append(text)
                yield "Bon"
                yield "jour\n"
            self.assertEqual(list(pipe.profiles()), ["default"])
            with patch.object(pipe.extension("acp"), "stream", simulated), \
                    patch.object(pipe, "credential", side_effect=AssertionError):
                self.assertEqual(await self.ask(text="salut", call=self.ok), ["Bon", "jour\n"])
                self.chats["A"]["a1"]["content"] = "Bonjour"
                await self.ask(mid="a2", parent="a1", text="suite", call=self.ok)
                self.assertIn("Bonjour", sent[-1])
                await self.ask(mid="a3", parent="a2", text="!pr PRIVATE", call=self.ok)
                await self.ask(mid="a4", parent="a3", text="continue", call=self.ok)
                await self.ask(chat="B", text="no", call=self.no)
                self.assertEqual(len(sent), 2)
                self.assertFalse(self.connections)

    async def test_acp_no_crossover_or_fallback(self):
        await self.ask(text="Letta")
        with patch.dict(os.environ, PERSONNEL_ACP_SOCKET="/run/test.sock"):
            self.assertIn("acp", pipe.profiles())
            result = await self.ask(mid="a2", parent="a1", profile="acp", text="suite", call=self.ok)
            self.assertIn("nouveau chat", "".join(result))
            self.ok.assert_not_awaited()
            await self.ask(chat="B", profile="acp", text="nouveau", call=self.ok)
            self.assertEqual(len(self.inputs), 1)
            result = await self.ask(chat="B", mid="a2", parent="a1", text="suite")
            self.assertIn("nouveau chat", "".join(result))
            self.assertEqual(len(self.inputs), 1)

    async def test_acp_early_close(self):
        closed = asyncio.Event()
        async def fake(*args):
            try:
                yield "premier"
                yield "suite"
            finally:
                closed.set()
        with patch.dict(os.environ, PERSONNEL_ACP_SOCKET="/run/test.sock"), \
                patch.object(pipe.extension("acp"), "stream", fake):
            stream = self.stream(profile="acp", call=self.ok)
            self.assertEqual(await anext(stream), "premier")
            await stream.aclose()
            self.assertTrue(closed.is_set())

    async def test_explicit_alternative_provider(self):
        self.model = "local/qwen:14b"
        with patch.dict(os.environ, PERSONNEL_DEFAULT_HANDLE=self.model, PERSONNEL_BUILTINS="0"):
            self.assertEqual(list(pipe.profiles()), ["default"])
            await self.ask(text="ping", valves=pipe.Preferences(quota=True))
            self.assertEqual(self.inputs[0][1], "ping")
            self.model = "openai/gpt-6-astra"
            await self.ask(mid="a2", parent="a1", text="stop")
            self.assertEqual(len(self.inputs), 1)
        result = await self.ask(mid="a3", parent="a1", text="stop")
        self.assertIn("nouveau chat", "".join(result))

    async def test_opaque_catalog_and_capability_refusal(self):
        model = dict(label="Local", id="opaque-v2", handle="local/family/model-v2", effort="")
        runtime = {"id": 1}
        response = dict(runtime=runtime, applied_to="conversation", model_handle=model["handle"])
        listing = dict(entries=[dict(id=model["id"], handle=model["handle"])])
        with patch.dict(os.environ, PERSONNEL_MODELS=json.dumps({"local": model})):
            self.assertEqual(pipe.profiles()["local"], "Local")
            with patch.object(pipe, "request", AsyncMock(return_value=(listing, {}))) as send:
                send.side_effect = [(listing, {}), (response, {})] * 2
                self.assertEqual(await pipe.select(None, runtime, {}, "local"), model["handle"])
                self.assertEqual(send.await_args.kwargs["payload"], {"model_id": "opaque-v2"})
                with self.assertRaisesRegex(pipe.Refused, "Vision"):
                    await pipe.select(None, runtime, {}, "local", vision=True)
            with patch.object(pipe, "request", AsyncMock(return_value=({"entries": []}, {}))):
                with self.assertRaises(pipe.Refused):
                    await pipe.select(None, runtime, {}, "local")
        for bad in ["[]", '{"default": {}}', '{"acp": {}}', '{"x": {"label":1}}', "x"]:
            with patch.dict(os.environ, PERSONNEL_MODELS=bad), self.assertRaises(pipe.Refused):
                pipe.profiles()


class Batch(unittest.IsolatedAsyncioTestCase):
    async def test_review_bound_to_all_edits(self):
        edits = [dict(path=f, old="a", new="b") for f in ["pipe.py", "register.py"]]
        run = AsyncMock(return_value=dict(status="passed", task="task", diff="Δ"))
        with patch.dict(os.environ, PERSONNEL_DEV_REVISION="a"*40, PERSONNEL_DEV_SOCKET="/dev/test",
                        PERSONNEL_DEV_FILES="pipe.py register.py"), patch.object(pipe, "run_patch", run):
            yes = AsyncMock(return_value=True)
            for batch in [[edits[0]]*2, edits*2, [dict(edits[0], path="bad")]]:
                with self.assertRaises(pipe.Refused):
                    await pipe.batch_patch(json.dumps(batch), yes, AsyncMock())
            yes.assert_not_awaited()
            with self.assertRaises(pipe.Refused):
                await pipe.batch_patch(json.dumps(edits), AsyncMock(return_value=False), AsyncMock())
            run.assert_not_awaited()
            result = await pipe.batch_patch(json.dumps(edits), yes, AsyncMock())
            self.assertIn("passed", result)
            self.assertEqual(run.await_args.args[0], dict(revision="a"*40, edits=edits))


if __name__ == "__main__":
    unittest.main()
