"""Private UTF-8 exports for an in-process Open WebUI 0.14.1 Pipe."""

import io
import re
import zipfile
from collections.abc import Awaitable, Callable, Iterator
from uuid import UUID

MAX_BYTES = 1_048_576
EXTENSIONS = frozenset({"txt", "md", "py", "nix", "json", "yaml", "yml", "toml", "csv", "tsv", "ini", "cfg", "log", "sql", "sh", "diff", "patch"})
MAX_BLOCKS = 32
LANGUAGES = {ext: ext for ext in EXTENSIONS}
LANGUAGES.update({"python": "py", "bash": "sh", "shell": "sh", "markdown": "md",
                  "javascript": "js", "typescript": "ts", "js": "js", "ts": "ts",
                  "rust": "rs", "go": "go", "java": "java", "c": "c", "cpp": "cpp"})
_USAGE = "Utilisation : `!export nom.ext` (réponse complète) ou `!export nom.ext 1` (premier bloc de code), ou `!export travail.zip` (tous les blocs)."
_COMMAND = re.compile(r"!export[ \t]+([A-Za-z0-9][A-Za-z0-9._-]{0,89}\.[A-Za-z0-9]{1,6})(?:[ \t]+([1-9][0-9]{0,5}))?")
_RESERVED = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])\.", re.I)
_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
Confirm = Callable[[str, dict[str, str]], Awaitable[bool]]


def _blocks(answer: str) -> Iterator[tuple[str, str]]:
    """Yield the language token and original text for each closed top-level fence."""
    mark = language = ""
    start = offset = 0
    for line in answer.splitlines(keepends=True):
        match = _FENCE.fullmatch(line.rstrip("\r\n"))
        if match:
            fence, tail = match.groups()
            if mark:
                if fence[0] == mark[0] and len(fence) >= len(mark) and not tail.strip(" \t"):
                    yield language, answer[start:offset]
                    mark = ""
            elif fence[0] != "`" or "`" not in tail:
                mark = fence
                words = tail.split(None, 1)
                language = words[0].lower() if words else ""
                start = offset + len(line)
        offset += len(line)
    if mark:
        raise ValueError("Bloc sans délimiteur de fin.")


def _encode(selected: str) -> bytes:
    if len(selected) > MAX_BYTES:
        raise ValueError("L’export dépasse la limite de 1 Mio.")
    if not selected or any(ord(char) < 32 and char not in "\r\n\t" for char in selected):
        raise ValueError("L’export nécessite du texte non vide sans caractères de contrôle.")
    try:
        payload = selected.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("Le texte sélectionné ne peut pas être encodé en UTF-8.") from None
    if len(payload) > MAX_BYTES:
        raise ValueError("L’export dépasse la limite de 1 Mio.")
    return payload


def _members(answer: str) -> list[tuple[str, bytes]]:
    members = []
    total = 0
    for number, (language, content) in enumerate(_blocks(answer), 1):
        if number > MAX_BLOCKS:
            raise ValueError(f"L’archive est limitée à {MAX_BLOCKS} blocs.")
        payload = _encode(content)
        total += len(payload)
        if total > MAX_BYTES:
            raise ValueError("Le contenu de l’archive dépasse 1 Mio.")
        members.append((f"bloc-{number:02d}.{LANGUAGES.get(language, 'txt')}", payload))
    if not members:
        raise ValueError("Aucun bloc de code à archiver.")
    return members


def _archive(members: list[tuple[str, bytes]]) -> bytes:
    with io.BytesIO() as stream:
        with zipfile.ZipFile(stream, "w", allowZip64=False) as archive:
            for filename, payload in members:
                archive.writestr(zipfile.ZipInfo(filename), payload)
        return stream.getvalue()


async def _store(uid: str, filename: str, payload: bytes) -> UUID:
    from open_webui.routers.files import upload_file_handler
    from open_webui.utils.auth import get_verified_user_by_id
    from starlette.datastructures import Headers, UploadFile

    user = await get_verified_user_by_id(uid)
    if user is None or user.id != uid:
        raise PermissionError
    with io.BytesIO(payload) as stream:
        mime = "application/zip" if filename.lower().endswith(".zip") else "text/plain"
        upload = UploadFile(stream, size=len(payload), filename=filename, headers=Headers({"content-type": mime}))
        # In 0.14.1 request is used only for processing, which we disable.
        record = await upload_file_handler(
            request=None, file=upload, metadata={}, process=False,
            process_in_background=False, user=user, background_tasks=None, db=None,
        )
    if record.user_id != uid or record.filename != filename:
        raise ValueError("Unexpected upload record")
    return UUID(record.id)


async def command(uid: str, chat_id: str, text: str, previous_answer: str, confirm: Confirm) -> str:
    """Dispatch only explicit user commands with identity and answer supplied by the Pipe."""
    if not uid or not chat_id:
        return "L’export nécessite une conversation et un utilisateur authentifié."
    match = _COMMAND.fullmatch(text.strip(" \t"))
    if not match:
        return _USAGE
    filename, block = match.groups()
    extension = filename.rsplit(".", 1)[1].lower()
    if ".." in filename or _RESERVED.match(filename) or extension not in EXTENSIONS | {"zip"}:
        return "Nom de fichier refusé. Extensions disponibles : " + ", ".join(sorted(EXTENSIONS | {"zip"})) + "."
    if not isinstance(previous_answer, str) or not previous_answer.strip():
        return "Aucune réponse précédente à exporter."
    fields = {"fichier": filename}
    members = []
    try:
        if extension == "zip":
            if block:
                return "Pour archiver tous les blocs, utilisez `!export travail.zip` sans numéro."
            members = _members(previous_answer)
            fields.update(source="tous les blocs de code", fichiers=str(len(members)),
                          octets=str(sum(len(data) for _, data in members)))
        else:
            selected = previous_answer
            if block:
                index = int(block)
                selected = next((value for n, (_, value) in enumerate(_blocks(previous_answer), 1) if n == index), None)
                if selected is None:
                    return f"Bloc {block} absent."
            payload = _encode(selected)
            fields.update(source=f"bloc {block}" if block else "réponse complète", octets=str(len(payload)))
    except ValueError as error:
        return str(error)
    try:
        approved = await confirm("export", fields)
    except Exception:
        return "Confirmation indisponible. Export annulé."
    if approved is not True:
        return "Export annulé."
    try:
        if members:
            payload = _archive(members)
        file_id = await _store(uid, filename, payload)
    except Exception:
        return "Open WebUI n’a pas confirmé le stockage du fichier. Vérifiez vos fichiers avant de réessayer."
    return f"[Télécharger {filename}](/api/v1/files/{file_id}/content?attachment=true)"
