"""User-configured model connections. No credentials leave this module for the UI."""

import base64
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Literal
from urllib.parse import quote, urlsplit

import httpx
from pydantic import BaseModel, Field

from . import openrouter_speech
from .db import db, one, rows, uid

HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class Connection(BaseModel):
    id: str = ""
    name: str = Field(min_length=1, max_length=100)
    kind: Literal["speech", "analysis"]
    adapter: Literal[
        "ollama",
        "openai",
        "gemini",
        "anthropic",
        "codex",
        "claude",
        "eleven",
        "command",
        "http",
        "openrouter",
    ]
    model: str = ""
    endpoint: str = ""
    key: str = ""
    clear: bool = False
    voices: str = ""
    body: str = ""
    path: str = ""
    auth: str = "Authorization"
    prefix: str = "Bearer "
    args: str = "[]"
    plain: bool = False
    rawPcm: int = Field(default=0, ge=0, le=96000)
    speech: openrouter_speech.SpeechSettings | None = None
    copyKeyFrom: str = Field(default="", exclude=True)


def protect(token):
    if not token:
        return ""
    import win32crypt

    return base64.b64encode(
        win32crypt.CryptProtectData(token.encode(), None, None, None, None, 1)
    ).decode()


def reveal(blob):
    if not blob:
        return ""
    import win32crypt

    return win32crypt.CryptUnprotectData(base64.b64decode(blob), None, None, None, 1)[1].decode()


def get_connections():
    with db() as con:
        return [
            {
                **Connection.model_validate_json(p["settings"]).model_dump(exclude={"key", "clear"}),
                "hasKey": bool(p["secret"]),
            }
            for p in rows(con, "SELECT * FROM providers ORDER BY rowid")
        ]


def lookup(pid):
    with db() as con:
        p = one(con, "SELECT * FROM providers WHERE id=?", pid)
    return Connection.model_validate_json(p["settings"]).model_copy(update={"key": reveal(p["secret"])})


def voice_names(p):
    return [v.strip() for v in re.split(r"[,\n]", p.voices) if v.strip()]


def fingerprint(p):
    result = p.model_dump(
        include={"adapter", "id", "model", "endpoint", "body", "path", "args", "plain", "rawPcm"}
    )
    if p.adapter == "openrouter" and p.speech:
        result["speech"] = p.speech.model_dump(exclude={"price", "checked"})
    return result


def save(p):
    if p.kind == "speech" and p.adapter not in (
        "openai",
        "gemini",
        "eleven",
        "http",
        "command",
        "openrouter",
    ):
        raise ValueError("Choose a speech provider.")
    if p.kind == "analysis" and p.adapter == "eleven":
        raise ValueError("ElevenLabs requires a voice connection.")
    if p.kind == "speech" and not voice_names(p):
        raise ValueError("Enter at least one voice ID.")
    p.endpoint = p.endpoint.strip().rstrip("/")
    p.name = p.name.strip()
    p.model = p.model.strip()
    if not p.name:
        raise ValueError("Name your connection.")
    if p.adapter == "openrouter":
        if p.kind != "speech":
            raise ValueError("Use the OpenRouter speech connection to generate speech.")
        p.endpoint = openrouter_speech.URL
        if not re.fullmatch(r"[^/\s]+/[^/\s]+", p.model):
            raise ValueError("Enter an OpenRouter speech model ID including the provider.")
        if not p.speech or p.speech.model != p.model:
            p.speech = openrouter_speech.settings(p.model)
        p.voices = ", ".join(dict.fromkeys(voice_names(p)))
    else:
        p.speech = None
    if p.adapter == "command":
        args = json.loads(p.args)
        if not p.endpoint or not isinstance(args, list) or not all(isinstance(x, str) for x in args):
            raise ValueError("Enter a program and a JSON list of fixed arguments.")
        if Path(p.endpoint).suffix.lower() in (".bat", ".cmd", ".ps1"):
            raise ValueError(
                "Choose a program executable. For scripts, use its interpreter and put the file path in Arguments."
            )
    elif p.adapter not in ("codex", "claude"):
        target = urlsplit(p.endpoint)
        if (
            not target.hostname
            or target.scheme not in ("http", "https")
            or target.username
            or target.password
            or target.query
        ):
            raise ValueError(
                "Use an HTTP or HTTPS endpoint without embedded credentials or query parameters."
            )
        if p.adapter == "http":
            if not isinstance(json.loads(p.body), dict):
                raise ValueError("Use a JSON object for the request body.")
    if p.model.startswith("-"):
        raise ValueError("The model ID must not start with a dash.")
    if p.adapter in ("openai", "anthropic", "gemini", "eleven") and not p.model:
        raise ValueError("Enter a model ID.")
    with db() as con:
        secret = protect(p.key.strip())
        if p.copyKeyFrom:
            source = one(con, "SELECT * FROM providers WHERE id=?", p.copyKeyFrom)
            saved = Connection.model_validate_json(source["settings"])
            if (
                p.id
                or p.adapter != "openrouter"
                or p.clear
                or secret
                or saved.adapter != "openrouter"
                or saved.endpoint != openrouter_speech.URL
                or not source["secret"]
            ):
                raise ValueError("Choose a saved OpenRouter speech key.")
            secret = source["secret"]
        invalidate = False
        if p.id:
            old = one(con, "SELECT * FROM providers WHERE id=?", p.id)
            original = Connection.model_validate_json(old["settings"])
            invalidate = fingerprint(original) != fingerprint(p)
            if p.kind == "speech":
                for voice in set(voice_names(original)) - set(voice_names(p)):
                    if con.execute(
                        "SELECT 1 FROM actors WHERE voice=?", (f"external:{p.id}:{voice}",)
                    ).fetchone():
                        raise ValueError(
                            f"Reassign {voice} in your books before removing it from this connection."
                        )
            if p.kind != original.kind:
                raise ValueError("Create another connection to change its purpose.")
            if not secret and not p.clear:
                if old["secret"] and (original.endpoint, original.adapter) != (p.endpoint, p.adapter):
                    raise ValueError("Re-enter or remove your key when changing the destination.")
                secret = old["secret"]
        else:
            if p.adapter == "openrouter" and not secret:
                raise ValueError("Enter your OpenRouter API key, including for free models.")
            p.id = uid()
        value = p.model_dump_json(exclude={"key", "clear"}, exclude_none=True)
        con.execute("INSERT OR REPLACE INTO providers VALUES(?,?,?)", (p.id, value, secret))
        if invalidate and p.kind == "speech":
            con.execute(
                """UPDATE lines SET audio='',seconds=0,issue='' WHERE locked=0 AND EXISTS(
            SELECT 1 FROM actors a JOIN chapters c ON c.book=a.book WHERE c.id=lines.chapter
            AND a.name=lines.speaker AND a.voice LIKE ?)""",
                (f"external:{p.id}:%",),
            )
    return p.id


def remove(pid):
    with db() as con:
        if con.execute("SELECT 1 FROM actors WHERE voice LIKE ?", (f"external:{pid}:%",)).fetchone():
            raise ValueError("Reassign this connection’s voices in your books first.")
        con.execute("DELETE FROM providers WHERE id=?", (pid,))


def _headers(p):
    if not p.key:
        return {}
    if p.adapter == "anthropic":
        return {"x-api-key": p.key, "anthropic-version": "2023-06-01"}
    if p.adapter == "eleven":
        return {"xi-api-key": p.key}
    if p.adapter == "gemini":
        return {"x-goog-api-key": p.key}
    if p.adapter == "openrouter":
        return {"Authorization": "Bearer " + p.key}
    return {p.auth: p.prefix + p.key}


def request(p, route, payload=None, timeout=240, headers=None):
    try:
        r = httpx.request(
            "GET" if payload is None else "POST",
            p.endpoint + route,
            headers={**_headers(p), **(headers or {})},
            json=payload,
            timeout=httpx.Timeout(timeout, connect=6),
            trust_env=False,
        )
    except httpx.HTTPError:
        raise ValueError(
            f"Could not reach {p.name}. Check the URL, network and server, then try again."
        ) from None
    if not r.is_success:
        hint = {
            401: "Check the API key.",
            402: "Check your credit balance and key spending limit.",
            403: "Check account access.",
            404: "Check the endpoint and model ID.",
            429: "Rate or usage limit reached.",
        }.get(r.status_code, "Check the model, request format and server logs.")
        if p.adapter == "openrouter" and r.status_code == 400:
            hint = "Check the speech model, voice ID and length of the passage."
        raise ValueError(f"{p.name} returned HTTP {r.status_code}. {hint}")
    return r


def discover(p):
    if p.adapter == "openrouter":
        return [m["id"] for m in openrouter_speech.catalog()["models"]]
    if p.id and not p.key and not p.clear:
        stored = lookup(p.id)
        if stored.endpoint == p.endpoint.rstrip("/") and stored.adapter == p.adapter:
            p.key = stored.key
    p.endpoint = p.endpoint.rstrip("/")
    if p.adapter == "ollama":
        items = request(p, "/api/tags", timeout=4).json()["models"]
        return [
            x["name"]
            for x in items
            if not x.get("remote_host")
            and not x.get("remote_model")
            and not x["name"].endswith((":cloud", "-cloud"))
        ]
    if p.adapter == "eleven":
        return [x["voice_id"] for x in request(p, "/voices", timeout=12).json()["voices"]]
    data = request(p, "/models", timeout=10).json()
    items = data.get("data", data.get("models", [])) if isinstance(data, dict) else data
    if not isinstance(items, list):
        raise ValueError("Could not read the model list. Enter the model ID manually.")
    names = [
        i if isinstance(i, str) else i.get("id") or i.get("name", "")
        for i in items
        if isinstance(i, (str, dict))
    ]
    return [i.removeprefix("models/") for i in names if isinstance(i, str) and i]


def _run(argv, stdin, cwd, env, name):
    try:
        result = subprocess.run(
            argv,
            cwd=cwd,
            input=stdin.encode(),
            capture_output=True,
            env=env,
            timeout=300,
            creationflags=HIDDEN,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise ValueError(f"Cannot run {name}. Check the executable, sign-in and timeout.") from None
    if result.returncode:
        raise ValueError(
            f"{name} exited with code {result.returncode}. Check sign-in, plan limits and model access."
        )
    return result.stdout


def codex_exe():
    binary = shutil.which("codex.exe") or shutil.which("codex")
    if binary and binary.lower().endswith(".cmd"):
        bins = list(
            (Path(binary).parent / "node_modules" / "@openai" / "codex").glob(
                "node_modules/@openai/codex-win32-*/vendor/*/bin/codex.exe"
            )
        )
        return str(bins[0]) if bins else None
    return binary


def session_cli(p, prompt):
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith(("OPENAI_", "ANTHROPIC_", "CLAUDE_", "CODEX_", "CLAUDECODE"))
    }
    model = ["--model", p.model] if p.model else []
    with tempfile.TemporaryDirectory() as folder:
        if p.adapter == "codex":
            exe = codex_exe()
            if not exe or not re.search(
                r"(?im)^logged in (using|with) chatgpt\b", _status([exe, "login", "status"], env)
            ):
                raise ValueError(
                    "Sign in to ChatGPT with “codex login” first. API-key login is disabled for this connection."
                )
            cmd = [
                exe,
                "exec",
                "--skip-git-repo-check",
                "--ephemeral",
                "--ignore-user-config",
                "--no-read-memories",
                "--no-subagents",
                "--web-search",
                "disabled",
                "--sandbox",
                "read-only",
                "-c",
                "features.shell_tool=false",
                *model,
                "-",
            ]
        else:
            exe = shutil.which("claude")
            if not exe or not re.search(
                r"(?im)^login method:\s*(?:claude )?\b(pro|max|team|enterprise|subscription|claude\.ai)\b",
                _status([exe, "auth", "status", "--text"], env),
            ):
                raise ValueError("Sign in to a supported account with “claude auth login” first.")
            cmd = [
                exe,
                "-p",
                "--restricted",
                "--no-session-persistence",
                "--strict-mcp-config",
                "--tools",
                "",
                "--output-format",
                "text",
                *model,
            ]
        return _run(cmd, prompt, folder, env, p.name).decode("utf-8")


def _status(cmd, env):
    try:
        result = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=env,
            timeout=12,
            creationflags=HIDDEN,
        )
        return result.stdout.decode("utf-8", "replace") if result.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def walk(value, path):
    for k in path.split(".") if path else []:
        value = value[int(k)] if isinstance(value, list) else value[k]
    return value


def template(node, fields):
    if isinstance(node, dict):
        return {k: template(v, fields) for k, v in node.items()}
    if isinstance(node, list):
        return [template(v, fields) for v in node]
    if isinstance(node, str):
        return re.sub(r"\{\{(\w+)\}\}", lambda m: fields.get(m[1], m[0]), node)
    return node


def custom(p, fields):
    if p.adapter == "command":
        env = os.environ.copy()
        if p.key:
            env["AUDIOBOOK_API_KEY"] = p.key
        with tempfile.TemporaryDirectory() as folder:
            stdin = fields["text"] if p.plain else json.dumps(fields, ensure_ascii=False)
            return _run([p.endpoint, *json.loads(p.args)], stdin, folder, env, p.name)
    r = request(p, "", template(json.loads(p.body), fields))
    if not p.path:
        return r.content
    item = walk(r.json(), p.path)
    if p.kind == "speech":
        return base64.b64decode(item)
    return (item if isinstance(item, str) else json.dumps(item)).encode()


def complete(p, prompt, *, last=False):
    messages = [dict(role="user", content=prompt)]
    try:
        if p.adapter in ("codex", "claude"):
            return session_cli(p, prompt)
        if p.adapter in ("command", "http"):
            return custom(p, dict(model=p.model, prompt=prompt, text=prompt)).decode("utf-8")
        if p.adapter == "ollama":
            available = discover(p)
            if not available or (p.model and p.model not in available):
                raise ValueError("Choose a downloaded local Ollama model. Cloud tags are excluded.")
            payload = dict(
                model=p.model or available[0],
                messages=messages,
                stream=False,
                keep_alive=0 if last else "45s",
                format="json",
                options=dict(temperature=0, num_ctx=8192),
            )
            if "gpt-oss" in payload["model"]:
                payload["think"] = "low"
            elif "qwen3" in payload["model"]:
                payload["think"] = False
            return request(p, "/api/chat", payload).json()["message"]["content"]
        if p.adapter == "anthropic":
            payload = dict(model=p.model, messages=messages, max_tokens=4096)
            parts = request(
                p, "/messages", payload, headers={"anthropic-version": "2023-06-01"}
            ).json()["content"]
            return next(i["text"] for i in parts if i["type"] == "text")
        if p.adapter == "gemini":
            payload = dict(
                contents=[dict(parts=[dict(text=prompt)])],
                generationConfig=dict(responseMimeType="application/json"),
            )
            return request(p, f"/models/{quote(p.model, safe='')}:generateContent", payload).json()[
                "candidates"
            ][0]["content"]["parts"][0]["text"]
        return request(p, "/chat/completions", dict(model=p.model, messages=messages)).json()[
            "choices"
        ][0]["message"]["content"]
    except (KeyError, IndexError, StopIteration, TypeError, json.JSONDecodeError):
        raise ValueError(
            f"{p.name} did not return readable model text. Check its response format."
        ) from None


def speak(p, voice, text, instructions, language, output):
    if voice not in voice_names(p):
        raise ValueError(f"Add {voice} to {p.name} or choose another voice.")
    pcm = 0
    try:
        if p.adapter in ("command", "http"):
            content = custom(
                p,
                dict(
                    model=p.model, voice=voice, text=text, instructions=instructions, language=language
                ),
            )
            pcm = p.rawPcm
        elif p.adapter == "openrouter":
            if not p.key or p.endpoint != openrouter_speech.URL:
                raise ValueError("Check the OpenRouter connection and API key.")
            options = p.speech or openrouter_speech.settings(p.model)
            payload = dict(input=text, model=p.model, response_format=options.format)
            if voice != openrouter_speech.DEFAULT_VOICE:
                payload["voice"] = voice
            if instructions and options.instructions:
                payload["instructions"] = instructions
            response = request(p, "/audio/speech", payload)
            if "json" in response.headers.get("content-type", ""):
                raise ValueError("OpenRouter returned no speech. Check the model and voice ID.")
            content = response.content
            if options.format == "pcm":
                # HeyGen currently only offers signed 16-bit mono PCM at 44.1 kHz.
                pcm = 44100
        elif p.adapter == "eleven":
            content = request(
                p, "/text-to-speech/" + quote(voice, safe=""), dict(text=text, model_id=p.model)
            ).content
        elif p.adapter == "gemini":
            payload = {
                "contents": [{"parts": [{"text": f"Read this verbatim. {instructions}\n{text}"}]}],
                "generationConfig": {
                    "responseModalities": ["AUDIO"],
                    "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}},
                },
            }
            b64 = request(p, f"/models/{quote(p.model, safe='')}:generateContent", payload).json()[
                "candidates"
            ][0]["content"]["parts"][0]["inlineData"]["data"]
            content = base64.b64decode(b64)
            pcm = 24000
        else:
            payload = dict(input=text, model=p.model, voice=voice, response_format="wav")
            if instructions and "gpt-4o" in p.model:
                payload["instructions"] = instructions
            content = request(p, "/audio/speech", payload).content
        if not content or len(content) > 64 * 1024 * 1024:
            raise ValueError("Expected a short recording for one line.")
        if pcm:
            import wave

            with wave.open(str(output), "wb") as f:
                f.setparams((1, 2, pcm, 0, "NONE", ""))
                f.writeframes(content)
        else:
            output.write_bytes(content)
    except (KeyError, IndexError, TypeError, json.JSONDecodeError):
        raise ValueError("No audio returned. Check the voice ID and audio response format.") from None
