"""Simulate the confirmation and the version-pinned WebUI upload API."""

import sys
import io
import zipfile
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import personnel_export as export


class ExportTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.uid = str(uuid4())
        self.fid = str(uuid4())
        self.confirm = AsyncMock(return_value=True)
        self.user = SimpleNamespace(id=self.uid, role="admin")
        self.get_user = AsyncMock(return_value=self.user)
        self.saved = []

        async def handler(*, request, file, metadata, process, process_in_background, user, background_tasks, db):
            self.assertIs(user, self.user)
            self.assertEqual(metadata, {})
            self.assertIs(process, False)
            self.assertIs(process_in_background, False)
            self.assertIsNone(background_tasks)
            self.assertEqual(file.headers["content-type"], "application/zip" if file.filename.lower().endswith(".zip") else "text/plain")
            payload = file.file.read()
            self.assertEqual(file.size, len(payload))
            self.saved.append((file.filename, payload))
            return SimpleNamespace(id=self.fid, user_id=user.id, filename=file.filename)

        self.upload = AsyncMock(side_effect=handler)
        self.enterContext(patch.dict(sys.modules, {
            "open_webui.utils.auth": SimpleNamespace(get_verified_user_by_id=self.get_user),
            "open_webui.routers.files": SimpleNamespace(upload_file_handler=self.upload),
            "starlette.datastructures": SimpleNamespace(
                Headers=dict, UploadFile=lambda file, **kw: SimpleNamespace(file=file, **kw),
            ),
        }))

    async def run_command(self, command, answer):
        return await export.command(self.uid, "chat", command, answer, self.confirm)

    async def test_complete_answer(self):
        answer = "Conseil.\r\n\r\n```py\r\nprint('été')\r\n```\r\n"
        result = await self.run_command("!export note.md", answer)
        self.assertEqual(result, f"[Télécharger note.md](/api/v1/files/{self.fid}/content?attachment=true)")
        self.assertEqual(self.saved, [("note.md", answer.encode())])
        self.confirm.assert_awaited_once_with("export", {
            "fichier": "note.md", "source": "réponse complète", "octets": str(len(answer.encode())),
        })
        self.get_user.assert_awaited_once_with(self.uid)

    async def test_blocks_preserve_whitespace_and_nested_fences(self):
        answer = "intro\n````md\n```\na\n```\n````\n  ~~~python\r\n  x = 'été'  \r\n  ~~~~\r\nend"
        await self.run_command("!export example.py 2", answer)
        self.assertEqual(self.saved, [("example.py", "  x = 'été'  \r\n".encode())])
        await self.run_command("!export demo.md 1", answer)
        self.assertEqual(self.saved[-1][1], b"```\na\n```\n")

    async def test_zip_contains_only_generated_names_and_preserves_bytes(self):
        answer = "intro\n```Python ../../evil.py\r\né\r\n```\r\n~~~../../oops\nsecret\n~~~\n```patch\nx\n```"
        result = await self.run_command("!export travail.ZIP", answer)
        self.assertIn("Télécharger travail.ZIP", result)
        self.confirm.assert_awaited_once_with("export", {
            "fichier": "travail.ZIP", "source": "tous les blocs de code", "fichiers": "3", "octets": "13",
        })
        with zipfile.ZipFile(io.BytesIO(self.saved[0][1])) as archive:
            self.assertEqual(archive.namelist(), ["bloc-01.py", "bloc-02.txt", "bloc-03.patch"])
            self.assertEqual(archive.read("bloc-01.py"), "é\r\n".encode())
            self.assertEqual(archive.read("bloc-02.txt"), b"secret\n")
            self.assertIsNone(archive.testzip())

    async def test_zip_rejects_invalid_or_oversized_sets(self):
        for command, answer in (
            ("!export a.zip 1", "~~~\na\n~~~"),
            ("!export a.zip", "sans code"),
            ("!export a.zip", "~~~\na\n~~~\n~~~\nb"),
            ("!export a.zip", "~~~\n~~~"),
            ("!export a.zip", "~~~\n\x00\n~~~"),
            ("!export a.zip", "~~~\nx\n~~~\n" * (export.MAX_BLOCKS + 1)),
            ("!export a.zip", ("~~~\n" + "é" * (export.MAX_BYTES // 4) + "\n~~~\n") * 2),
        ):
            self.assertNotIn("/api/", await self.run_command(command, answer))
        self.confirm.assert_not_awaited()
        self.upload.assert_not_awaited()

    async def test_zip_created_only_after_explicit_confirmation(self):
        self.confirm.return_value = False
        with patch.object(export, "_archive") as archive:
            self.assertIn("annulé", await self.run_command("!export a.zip", "~~~\nx\n~~~"))
            archive.assert_not_called()
        self.upload.assert_not_awaited()

    async def test_invalid_requests_never_confirm_or_upload(self):
        cases = [
            ("../demo.py", "ok"), ("/tmp/x.txt", "ok"), ("x\\demo.py", "ok"), ("evil.html", "ok"),
            ("x..md", "ok"), ("NUL.py", "ok"), ("x.txt\n!other", "ok"), ("r.py 0", "ok"),
            ("r.md", " "), ("r.md", "\x00"), ("r.md", "\ud800"),
            ("r.txt", "é" * (export.MAX_BYTES // 2 + 1)), ("r.txt 1", "~~~\nr"),
            ("r.py 1", "```\n```"), ("r.txt 2", "~~~\nx\n~~~"),
        ]
        for argument, answer in cases:
            with self.subTest(argument=argument):
                self.assertNotIn("/api/v1/files/", await self.run_command("!export " + argument, answer))
        self.confirm.assert_not_awaited()
        self.upload.assert_not_awaited()

    async def test_fail_closed_confirmation(self):
        for result in (False, None, "true", 1):
            self.confirm.return_value = result
            self.assertIn("annulé", await self.run_command("!export x.txt", "secret"))
        self.confirm.side_effect = TimeoutError()
        self.assertIn("annulé", await self.run_command("!export x.txt", "secret"))
        self.get_user.assert_not_awaited()
        self.upload.assert_not_awaited()

    async def test_storage_and_identity_errors(self):
        for user in (None, SimpleNamespace(id="other", role="user")):
            self.get_user.return_value = user
            self.assertNotIn("/api/", await self.run_command("!export x.txt", "ok"))
        self.upload.assert_not_awaited()
        self.get_user.return_value = self.user
        self.upload.side_effect = RuntimeError("sensitive internal details")
        result = await self.run_command("!export x.txt", "ok")
        self.assertNotIn("sensitive", result)
        self.assertNotIn("/api/", result)
        self.upload.side_effect = None
        for owner, fid in ((self.uid, "../wrong"), ("other", self.fid)):
            self.upload.return_value = SimpleNamespace(id=fid, filename="x.txt", user_id=owner)
            self.assertNotIn("/api/", await self.run_command("!export x.txt", "ok"))


if __name__ == "__main__":
    unittest.main()
