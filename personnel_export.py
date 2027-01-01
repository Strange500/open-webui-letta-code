"""Private UTF-8 exports for an in-process Open WebUI 0.14.1 Pipe."""

import io
import re
from collections.abc import Awaitable, Callable
from uuid import UUID

MAX_BYTES = 1_048_576
EXTENSIONS = frozenset({"txt", "md", "py", "nix", "json", "yaml", "yml", "toml", "csv", "tsv", "ini", "cfg", "log", "sql", "sh", "diff", "patch"})
_USAGE = "Utilisation : `!export nom.ext` (réponse complète) ou `!export nom.ext 1` (premier bloc de code)."
_COMMAND = re.compile(r"!export[ \t]+([A-Za-z0-9][A-Za-z0-9._-]{0,89}\.[A-Za-z0-9]{1,6})(?:[ \t]+([1-9][0-9]{0,5}))?")
_RESERVED = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])\.", re.I)
_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
Confirm = Callable[[str, dict[str, str]], Awaitable[bool]]


def _block(answer: str, index: int) -> str:
    """Extract a closed top-level fenced block, preserving its original bytes."""
    mark = ""
    count = 0
    start = offset = 0
    for line in answer.splitlines(keepends=True):
        match = _FENCE.fullmatch(line.rstrip("\r\n"))
        if match:
            fence, tail = match.groups()
            if mark:
                if fence[0] == mark[0] and len(fence) >= len(mark) and not tail.strip(" \t"):
                    if count == index:
                        return answer[start:offset]
                    mark = ""
            elif fence[0] != "`" or "`" not in tail:
                mark = fence
                count += 1
                start = offset + len(line)
        offset += len(line)
    raise ValueError(f"Bloc {index} absent ou sans délimiteur de fin.")


async def _store(uid: str, filename: str, payload: bytes) -> UUID:
    from open_webui.routers.files import upload_file_handler
    from open_webui.utils.auth import get_verified_user_by_id
    from starlette.datastructures import Headers, UploadFile

    user = await get_verified_user_by_id(uid)
    if user is None or user.id != uid:
        raise PermissionError
    with io.BytesIO(payload) as stream:
        upload = UploadFile(stream, size=len(payload), filename=filename, headers=Headers({"content-type": "text/plain"}))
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
    if ".." in filename or _RESERVED.match(filename) or filename.rsplit(".", 1)[1].lower() not in EXTENSIONS:
        return "Nom de fichier refusé. Extensions disponibles : " + ", ".join(sorted(EXTENSIONS)) + "."
    if not isinstance(previous_answer, str) or not previous_answer.strip():
        return "Aucune réponse précédente à exporter."
    try:
        selected = _block(previous_answer, int(block)) if block else previous_answer
    except ValueError as error:
        return str(error)
    if not selected or any(ord(char) < 32 and char not in "\r\n\t" for char in selected):
        return "L’export nécessite du texte non vide sans caractères de contrôle."
    try:
        payload = selected.encode("utf-8")
    except UnicodeEncodeError:
        return "Le texte sélectionné ne peut pas être encodé en UTF-8."
    if len(payload) > MAX_BYTES:
        return "L’export dépasse la limite de 1 Mio."
    try:
        approved = await confirm("export", {
            "fichier": filename,
            "source": f"bloc {block}" if block else "réponse complète",
            "octets": str(len(payload)),
        })
    except Exception:
        return "Confirmation indisponible. Export annulé."
    if approved is not True:
        return "Export annulé."
    try:
        file_id = await _store(uid, filename, payload)
    except Exception:
        return "Open WebUI n’a pas confirmé le stockage du fichier. Vérifiez vos fichiers avant de réessayer."
    return f"[Télécharger {filename}](/api/v1/files/{file_id}/content?attachment=true)"
