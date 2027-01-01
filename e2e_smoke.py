"""Opt-in browser smoke test for Personnel on Open WebUI 0.14.1."""

import argparse
import ipaddress
import json
import os
import re
import secrets
import stat
import sys
from urllib.parse import urlsplit


def origin(value):
    parsed = urlsplit(value)
    if (not parsed.hostname or parsed.username is not None or parsed.password is not None
            or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
        raise ValueError
    try:
        loopback = ipaddress.ip_address(parsed.hostname).is_loopback
    except ValueError:
        loopback = parsed.hostname == "localhost"
    if parsed.scheme != "https" and not (loopback and parsed.scheme == "http"):
        raise ValueError
    # Accessing port also rejects malformed or out-of-range ports.
    port = parsed.port
    if port == 0:
        raise ValueError
    host = parsed.hostname
    if ":" in host:
        host = f"[{host}]"
    default = 443 if parsed.scheme == "https" else 80
    return f"{parsed.scheme}://{host}" + (f":{port}" if port and port != default else "")


def private_state(path, base):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        props = os.fstat(stream.fileno())
        if (not stat.S_ISREG(props.st_mode) or props.st_uid != os.getuid()
                or props.st_mode & 0o077 or props.st_size > 8 * 1024 * 1024):
            raise ValueError
        state = json.load(stream)
    host = urlsplit(base).hostname
    cookies = []
    for cookie in state["cookies"]:
        domain = cookie["domain"].lower()
        if domain == host or (domain.startswith(".") and (host == domain[1:] or host.endswith(domain))):
            cookies.append(cookie)
    origins = [entry for entry in state["origins"] if entry["origin"] == base]
    if not cookies and not origins:
        raise ValueError
    return {"cookies": cookies, "origins": origins}


def test_ui(args):
    from playwright.sync_api import expect, sync_playwright

    phase = "vérification de l’origine et du fichier de session"
    try:
        base = origin(args.url)
        state = private_state(args.state, base)
        phase = "démarrage de Chromium"
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, chromium_sandbox=True, executable_path=args.chromium)
            context = browser.new_context(storage_state=state, service_workers="block")
            context.set_default_timeout(args.timeout * 1000)
            # Avoid third-party requests from a signed-in test browser.
            def guard(route):
                parsed = urlsplit(route.request.url)
                if f"{parsed.scheme}://{parsed.netloc}" != base:
                    route.abort()
                elif parsed.path.rstrip("/") == "/api/chat/completions" and route.request.method == "POST":
                    data = route.request.post_data_json
                    if not isinstance(data, dict) or data.get("model") != "personnel.default":
                        route.abort()
                    else:
                        route.continue_()
                else:
                    route.continue_()

            context.route("**/*", guard)
            page = context.new_page()
            phase = "sélection du modèle Personnel et vérification de la session"
            page.goto(base + "/?models=personnel.default", wait_until="domcontentloaded")
            expect(page.locator("#model-selector-model-button")).to_have_text("Personnel", timeout=args.timeout * 1000)

            def send(message, expected):
                page.locator("#chat-input[contenteditable=true]").fill(message)
                page.locator("#send-message-button").click()
                response = page.locator("#response-content-container").last
                expect(response).to_contain_text(expected, timeout=args.timeout * 1000)
                message = response.locator('xpath=ancestor::div[starts-with(@id, "message-")][1]')
                message.locator(".copy-response-button").last.wait_for(state="attached")

            phase = "réponse à !aide"
            send("!aide", "Commandes de Personnel")
            page.wait_for_url(re.compile(re.escape(base) + r"/c/[0-9a-fA-F-]+$"))
            if args.model_turn:
                phase = "réponse du modèle"
                marker = "PERSONNEL-" + secrets.token_hex(12)
                send(f"Réponds uniquement par {marker}", marker)
                phase = "réouverture du chat persistant"
                persisted_url = page.url
                page.close()
                page = context.new_page()
                page.goto(persisted_url, wait_until="domcontentloaded")
                expect(page.locator("#response-content-container").last).to_contain_text(
                    marker, timeout=args.timeout * 1000,
                )
            context.close()
            browser.close()
    except Exception:
        print(f"Échec du test pendant la phase « {phase} ».", file=sys.stderr)
        return 1
    print("Réponse locale vérifiée." if not args.model_turn else "Réponse locale, modèle et réouverture vérifiés.")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="autoriser la création du chat de test")
    parser.add_argument("--url", required=True, help="origine WebUI, HTTPS ou HTTP sur loopback")
    parser.add_argument("--state", required=True, help="session Playwright existante, fichier privé")
    parser.add_argument("--model-turn", action="store_true", help="autoriser aussi un tour du modèle")
    parser.add_argument("--chromium", help="chemin du binaire Chromium, en particulier sous NixOS")
    parser.add_argument("--timeout", type=int, default=120, help="délai par attente en secondes")
    args = parser.parse_args()
    if not args.run or args.timeout < 1:
        parser.error("--run et un délai positif sont requis")
    if any(os.getenv(name) for name in ("DEBUG", "PWDEBUG", "NODE_DEBUG", "SSLKEYLOGFILE", "CHROME_LOG_FILE")):
        parser.error("désactivez les journaux de débogage avant de lancer ce test")
    try:
        return test_ui(args)
    except ImportError:
        print("Le paquet Python playwright est requis.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
