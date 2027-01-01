import asyncio
import json
import re
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import personnel_memory as memory


def payload(reply):
    prefix, suffix = "```json\n", "\n```"
    assert reply.startswith(prefix) and reply.endswith(suffix)
    return json.loads(reply[len(prefix):-len(suffix)])


async def approve(*_):
    return True


class MemoryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)

    async def cmd(self, text, *, uid="ben", folder="projet", chat="chat1", confirm=approve):
        return await memory.command(self.db, uid, folder, chat, text, confirm)

    async def add(self, note, **kwargs):
        reply = await self.cmd("!memo ajouter " + note, **kwargs)
        return re.search(r"`([a-f0-9]{16})`", reply).group(1)

    async def test_roundtrip_and_same_folder(self):
        identifier = await self.add("Échéance pour l’équipe : vendredi.")
        self.assertIn(identifier, await self.cmd("!memo liste", chat="chat2"))
        notes = payload(await self.cmd("!memo recherche echeance", chat="chat2"))
        self.assertEqual([identifier], [n["id"] for n in notes])
        self.assertEqual(notes[0]["text"], payload(await self.cmd(f"!memo lire {identifier}"))["text"])
        exported = payload(await self.cmd("!memo export"))
        self.assertEqual({"format": "personnel-memory", "version": 1, "notes": notes}, exported)
        self.assertIn("supprimée", await self.cmd(f"!memo supprimer {identifier}", chat="chat2"))
        self.assertIn("aucune note", await self.cmd("!memo liste"))

    async def test_scope_and_sql_arguments(self):
        identifier = await self.add("projet privé SQL ' OR 1=1 --")
        for kwargs in ({"uid": "eve"}, {"folder": "autre"}, {"folder": None, "chat": "projet"}):
            self.assertIn("aucune note", await self.cmd("!memo liste", **kwargs))
            self.assertIn("introuvable", await self.cmd(f"!memo supprimer {identifier}", **kwargs))
            self.assertEqual([], payload(await self.cmd("!memo export", **kwargs))["notes"])
        await self.add("conversation privée", folder=None)
        self.assertIn("aucune note", await self.cmd("!memo liste", folder=None, chat="chat2"))
        for uid, folder, chat in (("eve", "projet", "chat1"), ("ben", "autre", "chat1"),
                                  ("ben", None, "projet"), ("ben", "chat1", None)):
            self.assertEqual("", memory.context(self.db, uid, folder, chat, "privé"))

    async def test_no_scope_and_invalid_commands(self):
        for kwargs in ({"uid": ""}, {"folder": ""}, {"chat": None, "folder": None},
                       {"folder": "' OR 1=1--"}, {"folder": "\u202e"}):
            self.assertIn("indisponible", await self.cmd("!memo ajouter note", **kwargs))
        for text in ("", "bonjour", "!memoire liste", "!memo ajouter", "!memo recherche",
                     "!memo supprimer 1 OR 1=1", "!memo export extra", "!memo liste extra"):
            self.assertNotIn("```json", await self.cmd(text))
        self.assertIn("!memo ajouter", await self.cmd("!memo aide"))

    async def test_fail_closed_and_approval_scope(self):
        identifier = await self.add("note privée alpha")
        async def truthy(*_):
            return 1
        async def broken(*_):
            raise TimeoutError
        for confirm in (None, truthy, broken):
            self.assertIn("annulé", await self.cmd("!memo ajouter privée beta", confirm=confirm))
            self.assertIn("annulé", await self.cmd(f"!memo supprimer {identifier}", confirm=confirm))
            self.assertEqual("Export annulé.", await self.cmd("!memo export", confirm=confirm))
        self.assertEqual(1, len(payload(await self.cmd("!memo liste"))))

    async def test_unsafe_input_and_lossless_rendering(self):
        for note in ("mot de passe: exemple", "Authorization: Bearer exemple", "sk-" + "x" * 25,
                     "postgres://user:exemple@local/db", "-----BEGIN OPENSSH PRIVATE KEY-----"):
            self.assertIn("secret", await self.cmd("!memo ajouter " + note))
        for note in ("s" * 513, "texte\0", "abc\u202eetc", "a" * 8192):
            self.assertNotIn("enregistrée", await self.cmd("!memo ajouter " + note))
        note = 'essai\n```\n<img src=x>\n![test](https://example.invalid/x) & ~~~'
        identifier = await self.add(note)
        reply = await self.cmd(f"!memo lire {identifier}")
        self.assertEqual(2, reply.count("```"))
        self.assertNotIn("<img", reply)
        self.assertEqual(note, payload(reply)["text"])
        raw = memory.context(self.db, "ben", "projet", "chat2", "essai")
        self.assertNotIn("<img", raw)
        self.assertEqual([note], json.loads(raw))

    async def test_context_limits_and_ranking(self):
        await self.add("Un seul terme bananes")
        for i in range(6):
            await self.add(f"Bananes et miel {i} " + "<" * 450)
        query = "Quelles bananes avec le miel ?"
        result = memory.context(self.db, "ben", "projet", "chat1", query)
        self.assertLessEqual(len(result.encode()), memory.MAX_CONTEXT_BYTES)
        hits = json.loads(result)
        self.assertLessEqual(len(hits), memory.MAX_CONTEXT_NOTES)
        self.assertTrue(hits[0].startswith("Bananes et miel"))
        for q in ("", "avec dans des", "inconnu", "miel " * 2048):
            self.assertEqual("", memory.context(self.db, "ben", "projet", "chat1", q))

    async def test_portable_roundtrip_import_and_duplicate_content(self):
        await self.add("Échéance Atlas <jeudi>.")
        block = await self.cmd("!memo export")
        calls = []
        async def consent(operation, fields):
            calls.append((operation, fields))
            return True
        reply = await self.cmd("!memo importer " + block, folder="destination", confirm=consent)
        self.assertIn("ajoutées : 1", reply)
        self.assertEqual("destination", calls[0][1]["Destination"])
        self.assertEqual(payload(block), payload(await self.cmd("!memo export", folder="destination")))
        data = payload(block)
        for alternate in (False, True):
            if alternate:
                data["notes"][0]["id"] = "ee" * 8
            reply = await self.cmd("!memo importer " + json.dumps(data), folder="destination")
            self.assertIn("ajoutées : 0", reply)
        self.assertEqual([], payload(await self.cmd("!memo export", uid="other", folder="destination"))["notes"])
        self.assertIn("annulé", await self.cmd("!memo importer " + block, folder=None, confirm=None))
        self.assertEqual([], payload(await self.cmd("!memo export", folder=None))["notes"])

    async def test_import_rejects_conflict_secrets_bad_shape_and_quota_as_a_unit(self):
        await self.add("version à conserver")
        stored = payload(await self.cmd("!memo export"))
        original = stored["notes"][0]
        fresh = {**original, "id": "ff" * 8, "text": "nouvelle note"}
        conflicts = ({**original, "text": "collision"}, {**original, "created": "2001-01-01T00:00:00.000Z"},
                     {**original, "created": "2023-02-31T12:00:00.000Z"},
                     {**original, "text": "api_key: exemple"}, {**original, "extra": None},
                     {**original, "text": "z" * 513}, {**original, "text": "  "}, fresh)
        data = [{**stored, "notes": [fresh, n]} for n in conflicts]
        rows = [{**fresh, "id": f"{i:016x}", "text": f"numéro {i}"} for i in range(32)]
        data.extend([{**stored, "notes": rows}, {**stored, "notes": rows + [fresh]},
                     {**stored, "version": True}, {**stored, "version": 1.0},
                     {**stored, "format": "autre"}, {**stored, "owner_id": "victim"}])
        raw_docs = [json.dumps(doc) for doc in data]
        raw_docs.extend(['{"version":1,' + json.dumps(stored)[1:], "[" * 10000,
                         '"' + "🐈" * (memory.MAX_IMPORT_BYTES // 4 + 1) + '"'])
        for raw in raw_docs:
            with self.subTest(raw=raw[:90]):
                reply = await self.cmd("!memo importer " + raw)
                self.assertNotIn("terminé", reply)
                self.assertEqual(stored, payload(await self.cmd("!memo export")))

    async def test_sql_failure_rolls_back_first_insert(self):
        await self.add("origine A")
        await self.add("origine B")
        model = payload(await self.cmd("!memo export"))
        model["notes"][1]["text"] = "échec simulé"
        self.db.execute("""CREATE TEMP TRIGGER fail_second BEFORE INSERT ON personnel_memory_v1
            WHEN NEW.note = 'échec simulé' BEGIN SELECT RAISE(ABORT, 'fixture'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            await self.cmd("!memo importer " + json.dumps(model), folder="copie")
        self.assertEqual([], payload(await self.cmd("!memo export", folder="copie"))["notes"])

    async def test_concurrent_reimport_only_writes_once(self):
        await self.add("origine")
        block = await self.cmd("!memo export")
        with tempfile.TemporaryDirectory() as folder:
            filename = Path(folder) / "ledger.sqlite"
            def run():
                with closing(sqlite3.connect(filename)) as db:
                    return asyncio.run(memory.command(db, "ben", "dest", "chat",
                                                      "!memo importer " + block, approve))
            replies = await asyncio.gather(*(asyncio.to_thread(run) for _ in range(4)))
            self.assertEqual(1, sum("ajoutées : 1" in reply for reply in replies))
            self.assertEqual(3, sum("ajoutées : 0" in reply for reply in replies))

    async def test_maximum_export_can_be_reimported(self):
        for i in range(memory.MAX_NOTES):
            await self.add(f"{i:02}" + "<" * (memory.MAX_NOTE - 2))
        block = await self.cmd("!memo export")
        self.assertIn("ajoutées : 32", await self.cmd("!memo importer " + block, folder="copie"))
        self.assertEqual(payload(block), payload(await self.cmd("!memo export", folder="copie")))

    async def test_concurrent_quota_and_persistence(self):
        with tempfile.TemporaryDirectory() as folder:
            filename = Path(folder) / "ledger.sqlite"
            with closing(sqlite3.connect(filename)) as db:
                for i in range(memory.MAX_NOTES - 1):
                    await memory.command(db, "ben", "dossier", "chat", f"!memo ajouter note {i}", approve)
            async def add_from_chat(chat):
                with closing(sqlite3.connect(filename)) as db:
                    return await memory.command(db, "ben", "dossier", chat, "!memo ajouter projet", approve)
            def run(chat):
                return asyncio.run(add_from_chat(chat))
            replies = await asyncio.gather(*(asyncio.to_thread(run, f"chat{i}") for i in range(4)))
            self.assertEqual(1, sum("enregistrée" in reply for reply in replies))
            with closing(sqlite3.connect(filename)) as db:
                notes = payload(await memory.command(db, "ben", "dossier", "chat", "!memo export", approve))
                self.assertEqual(memory.MAX_NOTES, len(notes["notes"]))


if __name__ == "__main__":
    unittest.main()
