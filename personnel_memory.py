"""Mémoire locale explicite, cloisonnée par propriétaire et projet."""

from __future__ import annotations

import json
import re
import secrets
import sqlite3
import unicodedata
from collections.abc import Awaitable, Callable
from datetime import datetime

Confirm = Callable[[str, dict[str, str]], Awaitable[bool]]
Scope = tuple[str, str, str]
MAX_NOTES = 32
MAX_NOTE = 512
MAX_IMPORT_BYTES = 112 * 1024
MAX_QUERY = 4096
MAX_CONTEXT_BYTES = 2400
MAX_CONTEXT_NOTES = 4
_SCOPE_SQL = "owner_id = ? AND scope_kind = ? AND scope_id = ?"
_HELP = """**Mémoire du projet**

- `!memo ajouter texte` enregistre une note après confirmation.
- `!memo liste` affiche les identifiants et un aperçu des notes.
- `!memo lire identifiant` affiche la note complète.
- `!memo recherche mots` retrouve jusqu’à huit notes.
- `!memo supprimer identifiant` supprime la note après confirmation.
- `!memo export` affiche le JSON du projet après confirmation.
- `!memo importer JSON` fusionne un export dans ce projet après confirmation.
- `!avec-memo question` joint au modèle les notes pertinentes pour ce tour."""
_SECRET = re.compile(
    r"-----BEGIN [^-\n]*PRIVATE KEY-----|"
    r"\b(?:sk-(?:[a-z]+-)?[a-z0-9_-]{12,}|gh[pousr]_[a-z0-9_]{12,}|"
    r"github_pat_[a-z0-9_]{12,}|AKIA[A-Z0-9]{16}|ASIA[A-Z0-9]{16}|"
    r"xox[baprs]-[a-z0-9-]{12,}|AIza[a-z0-9_-]{30,})\b|"
    r"\beyJ[a-z0-9_-]+\.eyJ[a-z0-9_-]+\.[a-z0-9_-]+|"
    r"\b(?:password|passwd|mot de passe|api[ _-]?key|clé[ _-]?api|"
    r"(?:access[ _-]?|refresh[ _-]?)?token|secret|authorization|cookie)"
    r"""["']?\s*[:=]\s*\S|\bbearer\s+\S+|://[^\s/@:]+:[^\s/@]+@""",
    re.IGNORECASE,
)
_STOPWORDS = set(
    "avec cette cela dans des donc dont elle elles est etre les leur leurs mes nos "
    "nous par pas plus pour quel quelle quelles quels que qui sont sur une vos "
    "vous the and for from how that this what which with".split()
)
_SAFE_JSON = str.maketrans({"<": "\\u003c", ">": "\\u003e", "&": "\\u0026", "`": "\\u0060"})


def _valid_text(value: object, limit: int) -> bool:
    return isinstance(value, str) and 0 < len(value) <= limit and all(
        ch in "\n\r\t" or not unicodedata.category(ch).startswith("C") for ch in value
    )


def _scope(uid: object, folder_id: object, chat_id: object) -> Scope | None:
    kind, identifier = ("chat", chat_id) if folder_id is None else ("folder", folder_id)
    for value in (uid, identifier):
        if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", value):
            return None
    return uid, kind, identifier


def _setup(db: sqlite3.Connection) -> None:
    db.execute(
        """CREATE TABLE IF NOT EXISTS personnel_memory_v1 (
            owner_id TEXT NOT NULL, scope_kind TEXT NOT NULL, scope_id TEXT NOT NULL,
            id TEXT NOT NULL, note TEXT NOT NULL CHECK(length(note) BETWEEN 1 AND 512),
            created TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
            PRIMARY KEY (owner_id, scope_kind, scope_id, id)
        )"""
    )


def _notes(db: sqlite3.Connection, scope: Scope) -> list[dict[str, str]]:
    rows = db.execute(
        f"SELECT id, created, note FROM personnel_memory_v1 WHERE {_SCOPE_SQL} "
        "ORDER BY created DESC, id LIMIT ?", (*scope, MAX_NOTES),
    )
    return [{"id": row[0], "created": row[1], "text": row[2]} for row in rows]


def _words(text: str) -> set[str]:
    folded = unicodedata.normalize("NFKD", text.casefold())
    folded = "".join(ch for ch in folded if not unicodedata.combining(ch))
    return {word for word in re.findall(r"[^\W_]+", folded)
            if len(word) >= 2 and word not in _STOPWORDS}


def _matches(notes: list[dict[str, str]], query: str) -> list[dict[str, str]]:
    terms = _words(query)
    matches = [(len(terms & _words(note["text"])), note) for note in notes]
    matches.sort(key=lambda result: result[0], reverse=True)
    return [note for score, note in matches if score]


def _json(obj: object, *, indent: int | None = None) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=indent).translate(_SAFE_JSON)


def _display(obj: object) -> str:
    return "```json\n" + _json(obj, indent=2) + "\n```"


async def _approved(confirm: Confirm | None, operation: str, fields: dict[str, str]) -> bool:
    if confirm is None:
        return False
    try:
        return await confirm(operation, fields) is True
    except Exception:
        return False


class _InvalidImport(ValueError):
    """Fixed local messages safe to display."""


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError
        result[key] = value
    return result


def _read_export(raw: str) -> list[dict[str, str]]:
    if len(raw.encode("utf-8")) > MAX_IMPORT_BYTES:
        raise _InvalidImport("Export trop volumineux.")
    if raw.startswith("```json\n") and raw.endswith("\n```"):
        raw = raw[8:-4]
    try:
        data = json.loads(raw, object_pairs_hook=_unique_keys)
        if (not isinstance(data, dict) or set(data) != {"format", "version", "notes"}
                or data["format"] != "personnel-memory" or type(data["version"]) is not int
                or data["version"] != 1 or not isinstance(data["notes"], list)
                or len(data["notes"]) > MAX_NOTES):
            raise ValueError
        ids = set()
        for row in data["notes"]:
            if (not isinstance(row, dict) or set(row) != {"id", "created", "text"}
                    or not isinstance(row["id"], str) or not re.fullmatch(r"[a-f0-9]{16}", row["id"])
                    or row["id"] in ids or not isinstance(row["created"], str)
                    or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z", row["created"])
                    or not _valid_text(row["text"], MAX_NOTE) or not row["text"].strip()):
                raise ValueError
            datetime.fromisoformat(row["created"])
            ids.add(row["id"])
            if _SECRET.search(row["text"]):
                raise _InvalidImport("Import refusé. Une note semble contenir un secret.")
    except _InvalidImport:
        raise
    except (ValueError, RecursionError):
        raise _InvalidImport("Export invalide. Un export personnel-memory version 1 est requis.") from None
    return data["notes"]


def _merge(db: sqlite3.Connection, scope: Scope, incoming: list[dict[str, str]]) -> int:
    # Validate against current data after consent and while holding the write lock.
    # The ledger supplies a dedicated connection for this turn.
    with db:
        db.execute("BEGIN IMMEDIATE")
        stored = _notes(db, scope)
        by_id = {n["id"]: n for n in stored}
        texts = {n["text"] for n in stored}
        inserts = []
        for n in incoming:
            previous = by_id.get(n["id"])
            if previous is not None and previous != n:
                raise _InvalidImport("Import refusé. Un identifiant correspond à une note différente.")
            if n["text"] not in texts:
                texts.add(n["text"])
                inserts.append((*scope, n["id"], n["created"], n["text"]))
        if len(stored) + len(inserts) > MAX_NOTES:
            raise _InvalidImport(f"Import refusé. Le projet dépasserait {MAX_NOTES} notes.")
        db.executemany(
            "INSERT INTO personnel_memory_v1 (owner_id, scope_kind, scope_id, id, created, note) "
            "VALUES (?, ?, ?, ?, ?, ?)", inserts,
        )
    return len(inserts)


async def command(db: sqlite3.Connection, uid: str, folder_id: str | None,
                  chat_id: str | None, text: str, confirm: Confirm | None) -> str:
    """Traite une commande utilisateur complète et renvoie une réponse WebUI locale."""
    if not _valid_text(text, MAX_IMPORT_BYTES + 64):
        return "Commande de mémoire invalide ou trop longue."
    parts = text.strip().split(maxsplit=2)
    if not parts or parts[0].casefold() != "!memo":
        return "Commande inconnue. Utilisez `!memo aide`."
    action = parts[1].casefold() if len(parts) >= 2 else "aide"
    arg = parts[2].strip() if len(parts) >= 3 else ""
    if action != "importer" and len(text) > MAX_QUERY + 64:
        return "Commande de mémoire trop longue."
    if action == "aide" and not arg:
        return _HELP
    scope = _scope(uid, folder_id, chat_id)
    if scope is None:
        return "Mémoire indisponible. Le propriétaire et le dossier ou la conversation doivent être identifiés."
    _setup(db)
    fields = {"Portée": "dossier courant" if scope[1] == "folder" else "conversation courante"}
    if action == "importer":
        try:
            incoming = _read_export(arg)
            destination = {**fields, "Destination": scope[2], "Notes reçues": str(len(incoming))}
            if not await _approved(confirm, "Importer la mémoire", destination):
                return "Import annulé."
            count = _merge(db, scope, incoming)
        except _InvalidImport as error:
            return str(error)
        return f"Import terminé. Notes ajoutées : {count}."
    if action == "ajouter":
        if not _valid_text(arg, MAX_NOTE):
            return f"Une note doit contenir entre 1 et {MAX_NOTE} caractères."
        if _SECRET.search(arg):
            return "La note semble contenir un secret. Retirez-le avant l’enregistrement."
        preview = arg[:96] + ("…" if len(arg) > 96 else "")
        if not await _approved(confirm, "Enregistrer la note", {**fields, "Aperçu": preview}):
            return "Enregistrement annulé."
        identifier = secrets.token_hex(8)
        # One write statement enforces the project limit even with concurrent writers.
        with db:
            changed = db.execute(
                "INSERT INTO personnel_memory_v1 (owner_id, scope_kind, scope_id, id, note) "
                "SELECT ?, ?, ?, ?, ? WHERE (SELECT COUNT(*) FROM personnel_memory_v1 "
                f"WHERE {_SCOPE_SQL}) < ?", (*scope, identifier, arg, *scope, MAX_NOTES),
            ).rowcount
        if changed != 1:
            return f"La mémoire de ce projet contient déjà {MAX_NOTES} notes."
        return f"Note enregistrée sous `{identifier}`."
    if action in ("lire", "supprimer"):
        if not re.fullmatch(r"[a-f0-9]{16}", arg):
            return "Indiquez un identifiant affiché par `!memo liste`."
        row = db.execute(
            f"SELECT note FROM personnel_memory_v1 WHERE {_SCOPE_SQL} AND id = ?", (*scope, arg),
        ).fetchone()
        if row is None:
            return "Note introuvable dans ce projet."
        if action == "lire":
            return _display({"id": arg, "text": row[0]})
        if not await _approved(confirm, "Supprimer la note", {**fields, "Identifiant": arg}):
            return "Suppression annulée."
        with db:
            deleted = db.execute(
                f"DELETE FROM personnel_memory_v1 WHERE {_SCOPE_SQL} AND id = ?", (*scope, arg),
            ).rowcount
        return "Note supprimée." if deleted else "Note déjà supprimée."
    if action == "recherche" and _valid_text(arg, MAX_QUERY):
        hits = _matches(_notes(db, scope), arg)[:8]
        return _display(hits) if hits else "Aucune note correspondante."
    if action == "liste" and not arg:
        notes = _notes(db, scope)
        previews = [{"id": n["id"], "aperçu": n["text"][:96]} for n in notes]
        return _display(previews) if previews else "Ce projet ne contient aucune note."
    if action == "export" and not arg:
        notes = _notes(db, scope)
        if not await _approved(confirm, "Afficher l’export JSON", {**fields, "Notes": str(len(notes))}):
            return "Export annulé."
        return _display({"format": "personnel-memory", "version": 1, "notes": notes})
    return "Commande de mémoire invalide. Utilisez `!memo aide`."


def context(db: sqlite3.Connection, uid: str, folder_id: str | None,
            chat_id: str | None, query: str) -> str:
    """JSON de notes non fiables, exclusivement pour un tour explicitement demandé."""
    scope = _scope(uid, folder_id, chat_id)
    if scope is None or not _valid_text(query, MAX_QUERY) or not query.strip():
        return ""
    _setup(db)
    result: list[str] = []
    for note in _matches(_notes(db, scope), query)[:MAX_CONTEXT_NOTES]:
        excerpt = note["text"]
        # Ensure at least a partial first match, even for heavily escaped Unicode.
        while excerpt and len(_json([*result, excerpt]).encode("utf-8")) > MAX_CONTEXT_BYTES:
            excerpt = excerpt[:len(excerpt) // 2]
        if excerpt:
            result.append(excerpt)
    return _json(result) if result else ""
