"""Client ACP v1 texte seul. Une connexion Unix et une session par tour."""

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import suppress

_MAX_PROMPT = 256 * 1024
_MAX_LINE = 1024 * 1024
_MAX_RECEIVED = 8 * 1024 * 1024
_MAX_MESSAGES = 32768
_SETUP_SECONDS = 15
_TURN_SECONDS = 180
_CLOSE_SECONDS = 0.5
_INVALID = "Réponse ACP invalide."
_LIMIT = "Limite de taille du flux ACP dépassée."


class AcpError(Exception):
    """Erreur affichable sans divulguer les données du service ou du système."""


def _object(value) -> dict:
    if not isinstance(value, dict):
        raise AcpError(_INVALID)
    return value


def _permission(params: dict, session: str | None) -> dict:
    # Ne jamais déduire une autorisation du libellé ou de la position d'une option.
    options = params.get("options")
    cancelled = {"outcome": "cancelled"}
    if not session or params.get("sessionId") != session or not isinstance(options, list):
        return cancelled
    ids = set()
    reject = None
    for option in options:
        option_id = option.get("optionId") if isinstance(option, dict) else None
        if not isinstance(option_id, str) or not option_id or option_id in ids:
            return cancelled
        ids.add(option_id)
        if option.get("kind") == "reject_once":
            reject = option_id
    return {"outcome": "selected", "optionId": reject} if reject else cancelled


class _Peer:
    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        self.reader = reader
        self.writer = writer
        self.messages = 0
        self.received = 0
        self.pending: str | None = None

    async def send(self, **fields) -> None:
        raw = json.dumps({"jsonrpc": "2.0", **fields}, ensure_ascii=False).encode()
        if len(raw) > _MAX_LINE:
            raise AcpError(_LIMIT)
        self.writer.write(raw + b"\n")
        await self.writer.drain()

    async def read(self) -> dict:
        try:
            raw = await self.reader.readline()
        except ValueError:
            raise AcpError(_LIMIT) from None
        self.messages += 1
        self.received += len(raw)
        if self.messages > _MAX_MESSAGES or self.received > _MAX_RECEIVED:
            raise AcpError(_LIMIT)
        if not raw.endswith(b"\n"):
            raise AcpError("Connexion ACP interrompue.")
        msg = _object(json.loads(raw.decode("utf-8")))
        if msg.get("jsonrpc") != "2.0":
            raise AcpError(_INVALID)
        return msg

    async def event(self, expected: int) -> tuple[dict | None, str]:
        """Traite une trame. Renvoie un résultat RPC ou un fragment de texte."""
        msg = await self.read()
        if "method" not in msg:
            if type(msg.get("id")) is not int or msg["id"] != expected:
                raise AcpError(_INVALID)
            if "error" in msg:
                self.pending = None  # Une erreur RPC termine aussi la requête.
                if _object(msg["error"]).get("code") == -32000:
                    raise AcpError("Authentification à configurer sur le service ACP.")
                raise AcpError("Le service ACP a signalé une erreur.")
            return _object(msg.get("result")), ""

        method = msg["method"]
        if not isinstance(method, str) or "result" in msg or "error" in msg:
            raise AcpError(_INVALID)
        if "id" in msg:
            # Une requête de l’agent peut porter le même ID que notre requête.
            if type(msg["id"]) not in (str, int):
                raise AcpError(_INVALID)
            if method == "session/request_permission":
                outcome = _permission(_object(msg.get("params")), self.pending)
                await self.send(id=msg["id"], result={"outcome": outcome})
            else:
                await self.send(id=msg["id"], error={"code": -32601, "message": "Méthode indisponible."})
        elif method == "session/update" and self.pending:
            params = _object(msg.get("params"))
            if params.get("sessionId") != self.pending:
                return None, ""
            update = _object(params.get("update"))
            if update.get("sessionUpdate") == "agent_message_chunk":
                block = _object(update.get("content"))
                if block.get("type") == "text":
                    text = block.get("text")
                    if not isinstance(text, str):
                        raise AcpError(_INVALID)
                    text.encode("utf-8")  # Vérifier que le texte JSON est transmissible en UTF-8.
                    return None, text
        return None, ""

    async def request(self, number: int, method: str, params: dict) -> dict:
        await self.send(id=number, method=method, params=params)
        while True:
            result, _ = await self.event(number)
            if result is not None:
                return result

    async def close(self) -> None:
        try:
            if self.pending:
                session, self.pending = self.pending, None
                with suppress(AcpError, OSError, ValueError, RecursionError):
                    async with asyncio.timeout(_CLOSE_SECONDS):
                        await self.send(method="session/cancel", params={"sessionId": session})
                        while (await self.event(3))[0] is None:
                            pass  # Refuser aussi les permissions en attente.
        finally:
            self.writer.close()
            try:
                async with asyncio.timeout(_CLOSE_SECONDS):
                    await self.writer.wait_closed()
            except OSError:
                self.writer.transport.abort()


async def stream(socket_path: str, prompt: str) -> AsyncIterator[str]:
    """Envoie le texte préparé par le connecteur. Fermer le flux en cas d'abandon."""
    if not isinstance(socket_path, str) or not socket_path.startswith("/") or "\x00" in socket_path:
        raise AcpError("Le chemin du socket ACP doit être absolu.")
    if not isinstance(prompt, str) or not prompt.strip():
        raise AcpError("Un message texte est requis pour ACP.")

    peer = None
    try:
        if len(prompt) > _MAX_PROMPT or len(prompt.encode()) > _MAX_PROMPT:
            raise AcpError("Le texte et son historique dépassent la limite ACP.")
        async with asyncio.timeout(_SETUP_SECONDS):
            reader, writer = await asyncio.open_unix_connection(socket_path, limit=_MAX_LINE)
            peer = _Peer(reader, writer)
            hello = await peer.request(1, "initialize", {
                "protocolVersion": 1,
                "clientCapabilities": {},
                "clientInfo": {"name": "personnel", "version": "1"},
            })
            if type(hello.get("protocolVersion")) is not int or hello["protocolVersion"] != 1:
                raise AcpError("Le service doit prendre en charge ACP version 1.")
            created = await peer.request(2, "session/new", {"cwd": "/work", "mcpServers": []})
            session = created.get("sessionId")
            if not isinstance(session, str) or not session or len(session) > 4096:
                raise AcpError(_INVALID)

        # Ne pas laisser un délai asyncio actif chez l'appelant pendant un yield.
        loop = asyncio.get_running_loop()
        deadline = loop.time() + _TURN_SECONDS
        peer.pending = session
        async with asyncio.timeout_at(deadline):
            await peer.send(id=3, method="session/prompt", params={
                "sessionId": session, "prompt": [{"type": "text", "text": prompt}],
            })
        has_text = False
        while True:
            if loop.time() >= deadline:  # Même si une trame est déjà en mémoire.
                raise TimeoutError
            async with asyncio.timeout_at(deadline):
                result, text = await peer.event(3)
            if result is not None:
                peer.pending = None
                reason = result.get("stopReason")
                if reason == "end_turn":
                    if not has_text:
                        raise AcpError("Le service ACP n’a renvoyé aucun texte.")
                    return
                if reason == "refusal":
                    raise AcpError("L’agent ACP a refusé la demande.")
                if reason == "cancelled":
                    raise AcpError("Le tour ACP a été annulé.")
                if reason in ("max_tokens", "max_turn_requests"):
                    raise AcpError("Réponse ACP incomplète, limite du moteur atteinte.")
                raise AcpError(_INVALID)
            if text:
                has_text = has_text or bool(text.strip())
                yield text
    except TimeoutError:
        raise AcpError("Délai de réponse du service ACP dépassé.") from None
    except OSError:
        raise AcpError("Service ACP indisponible.") from None
    except (ValueError, RecursionError):
        raise AcpError(_INVALID) from None
    finally:
        if peer is not None:
            await peer.close()
