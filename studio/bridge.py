"""Connect local MCP processes to the same Windows user's Folio worker."""

import json
import logging
import os
import secrets
import subprocess
import sys
import time
from contextlib import contextmanager, suppress
from pathlib import Path

import httpx
import pywintypes

from . import providers
from .db import ROOT

SESSION = ROOT / "assistant.session"
UNATTENDED_SESSION = ROOT / "unattended.session"
_CLIENT = secrets.token_hex(16)


@contextmanager
def _publish(session, port, token):
    tmp = session.with_suffix(f".{os.getpid()}.tmp")
    try:
        blob = providers.protect(json.dumps([port, token]))
        tmp.write_text(blob, encoding="ascii")
        tmp.replace(session)
    except (OSError, pywintypes.error):
        logging.exception("Assistant discovery unavailable. Continuing with the desktop window.")
        with suppress(OSError):
            tmp.unlink(missing_ok=True)
        yield
        return
    try:
        yield
    finally:
        with suppress(OSError):
            if session.read_text(encoding="ascii") == blob:
                session.unlink()


@contextmanager
def announce(port, token, unattended_token):
    """Separate DPAPI-protected capabilities. Neither accepts desktop API calls."""
    with _publish(SESSION, port, token), _publish(UNATTENDED_SESSION, port, unattended_token):
        yield


def _connect(client, unattended=False):
    session = UNATTENDED_SESSION if unattended else SESSION
    try:
        port, token = json.loads(providers.reveal(session.read_text(encoding="ascii")))
        url = f"http://127.0.0.1:{int(port)}/api/assistant/"
        headers = {"x-assistant-key": token, "x-folio-client": _CLIENT}
        response = client.get(url + "ready", headers=headers, timeout=1)
        if response.is_success and response.json() == "Folio":
            return url, headers
    except (OSError, ValueError, pywintypes.error, httpx.HTTPError):
        pass
    return None


def _desktop(client, unattended=False):
    if connection := _connect(client, unattended):
        return connection
    home = Path(__file__).resolve().parents[1]
    command = [str(Path(sys.executable).with_name("pythonw.exe")), str(home / "folio.py")]
    if unattended:
        command.append("--background")
    subprocess.Popen(
        command,
        cwd=home,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=providers.HIDDEN,
    )
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        time.sleep(0.2)
        if connection := _connect(client, unattended):
            return connection
    raise ValueError("Could not reach Folio. Restart the desktop app after updating or run setup.cmd.")


def invoke(command, arguments, *, unattended=False):
    # Never retry a write. A lost response may still mean a recording has started.
    with httpx.Client(trust_env=False, timeout=35) as client:
        url, headers = _desktop(client, unattended)
        try:
            response = client.post(url + command, headers=headers, json=arguments)
        except httpx.HTTPError:
            raise ValueError(
                "Lost contact with Folio. Check task status before trying again."
            ) from None
        if not response.is_success:
            raise ValueError(response.json().get("detail", "Folio could not run this command."))
        return response.json()
