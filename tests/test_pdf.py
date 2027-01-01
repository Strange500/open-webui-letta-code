"""Run the actual isolated reader. WebUI and the WebSocket peer are doubles."""

import json
import os
import unittest
from unittest.mock import AsyncMock, patch

import pipe
from pdf_fixture import document
from test_pipe import WebUIFixture


class PDF(WebUIFixture):
    def pdf(self, raw=None):
        ref = self.upload("sample.pdf", raw if raw is not None else document("A"))
        self.file = self.uploads[ref["id"]]
        self.file.meta["content_type"] = "application/pdf"
        self.ref = dict(ref, status="uploaded", content_type="application/pdf", url=ref["id"])
        return self.ref

    async def test_physical_pages_and_followup(self):
        ref = self.pdf(document("Cover", "Price: 42", None, "Price: 86", "Appendix"))
        call = AsyncMock(return_value=True)
        await self.ask(files=[ref], text="!pdf 2-4 Compare les prix.", call=call)
        cid, prompt = self.inputs[0]
        self.assertIn("[p. N]", prompt)
        self.assertEqual(json.loads(prompt.splitlines()[-1]), {
            "total": 5, "pages": [
                {"page": 2, "text": "Price: 42", "truncated": False},
                {"page": 4, "text": "Price: 86", "truncated": False},
            ],
        })
        receipt = str(call.await_args)
        self.assertIn("physiques sur 5", receipt)
        self.assertIn("texte lu : 2, 4", receipt)
        self.assertIn("sans texte : 3", receipt)
        for marker in ("Price", "sample.pdf", self.file.id):
            self.assertNotIn(marker, receipt + str(self.events))
        self.assertNotIn(b"Price", (self.root / "personnel/turns.sqlite").read_bytes())
        await self.ask(mid="a2", parent="a1", carried=[ref], call=call, text="Et ensuite ?")
        self.assertEqual(self.inputs[1], (cid, "Et ensuite ?"))
        self.file_lookup.assert_awaited_once()
        call.assert_awaited_once()

    async def test_explicit_and_default(self):
        raw = document("one", "two", "three", "four")
        self.assertEqual([p["text"] for p in (await pipe.read_pdf(raw, []))[1]],
                         ["one", "two", "three"])
        self.assertEqual([p["text"] for p in (await pipe.read_pdf(raw, [4, 1]))[1]],
                         ["four", "one"])

    async def test_scan_invalid_encrypted_range_size_secrets(self):
        call = AsyncMock(return_value=True)
        for raw, reason in [
            (document(None), "scan"),
            (b"%PDF-1.6\nbroken", "invalide"),
            (b"not a pdf", "invalide"),
            (document("test", encrypted=True), "chiffré"),
            (document(*(["a"] * 201)), "200 pages"),
            (document("api_key=synthetic"), "sensible"),
        ]:
            with self.subTest(reason=reason):
                out = await self.ask(files=[self.pdf(raw)], call=call)
                self.assertIn(reason, "".join(out))
        ref = self.pdf()
        out = await self.ask(files=[ref], text="!pdf 2 test", call=call)
        self.assertIn("Page absente", "".join(out))
        self.file.meta["size"] = pipe.PDF_LIMIT + 1
        self.file_lookup.reset_mock()
        self.assertIn("4 Mio", "".join(await self.ask(files=[ref], call=call)))
        self.file_lookup.assert_not_awaited()
        call.assert_not_awaited()
        self.assertEqual(self.connections, 0)

    async def test_selection_and_access_before_decode(self):
        ref = self.pdf()
        with patch.object(pipe, "read_pdf") as decode:
            for field in ("0", "2-1", "1,1", "1-7", "1-", "x", "1-2,2", "2,3,"):
                out = await self.ask(files=[ref], text=f"!pdf {field} test")
                self.assertIn(pipe.PDF_SELECT, "".join(out))
            for files in ([], [ref, self.upload()]):
                out = await self.ask(files=files, text="!pdf 1 test")
                self.assertIn(pipe.PDF_SELECT, "".join(out))
            for record, attr in [(self.file, "user_id"), (self.links[ref["id"]], "message_id")]:
                with patch.object(record, attr, "other"):
                    self.assertIn(pipe.FILE_ACCESS, "".join(await self.ask(files=[ref])))
            decode.assert_not_called()
        self.assertFalse(self.connections)

    async def test_no_consent_or_revoked(self):
        ref = self.pdf()

        async def revoke(event):
            self.links.clear()
            return True

        for call in (AsyncMock(return_value=False), revoke):
            self.assertIn("⚠", "".join(await self.ask(files=[ref], call=call)))
        self.assertFalse(self.connections)

    async def test_budget_and_truncation(self):
        ref = self.pdf(document("x" * 40000, "Price: 86"))
        call = AsyncMock(return_value=True)
        await self.ask(files=[ref], call=call)
        body = self.inputs[0][1].splitlines()[-1]
        self.assertLessEqual(len(body.encode()), pipe.FILE_BUDGET)
        first, second = json.loads(body)["pages"]
        self.assertTrue(first["truncated"])
        self.assertFalse(second["truncated"])
        self.assertEqual(second["text"], "Price: 86")
        self.assertIn("tronquées : 1", str(call.await_args))

    async def test_fail_closed_and_timeout(self):
        with patch.dict(os.environ, PERSONNEL_PDF_WORKER=""):
            with self.assertRaisesRegex(pipe.Refused, "isolé"):
                await pipe.read_pdf(b"", [])
        with patch.object(pipe, "PDF_TIMEOUT", 0):
            with self.assertRaisesRegex(pipe.Refused, "temps"):
                await pipe.read_pdf(document("A"), [])
        async with pipe.PDF_SLOT:
            with self.assertRaisesRegex(pipe.Refused, "occupé"):
                await pipe.read_pdf(b"", [])


if __name__ == "__main__":
    unittest.main()
