"""No real provider, model, network, user library or session is used by this suite."""

import base64
import json
import shutil
import subprocess
import sys
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

from studio import analysis, audio, db, openrouter_speech, providers, work
from studio.openrouter_presets import FISH_FREE, QWEN_FLASH, VOXTRAL

URL = "https://models.invalid/v1"
TOKEN = "dummy-test-key-9182"
NOTES = '{"lines":[[1,"Ari","neutral","natural",0.9]]}'


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    # The database functions read these roots at call time. Do not re-import the
    # server or initialize an unrelated user's library during test collection.
    monkeypatch.setenv("AUTOBOOK_HOME", str(tmp_path))
    for key, dest in (
        ("ROOT", tmp_path),
        ("MEDIA", tmp_path / "media"),
        ("ORIGINALS", tmp_path / "originals"),
        ("EXPORTS", tmp_path / "exports"),
    ):
        for module in (db, providers, audio, work):
            if hasattr(module, key):
                monkeypatch.setattr(module, key, dest)
    db.init()
    if sys.platform != "win32":
        # Exercise real DPAPI on the supported desktop platform.
        monkeypatch.setattr(providers, "protect", lambda s: s[::-1])
        monkeypatch.setattr(providers, "reveal", lambda s: s[::-1])
    monkeypatch.setattr(subprocess, "run", Mock(side_effect=AssertionError("unexpected CLI")))
    monkeypatch.setattr(httpx, "request", Mock(side_effect=AssertionError("unexpected request")))
    monkeypatch.setattr(httpx, "get", Mock(side_effect=AssertionError("unexpected discovery")))


def connection(adapter="openai", **kwargs):
    fields = {
        "name": "Test connection",
        "kind": "analysis",
        "model": "test-1",
        "endpoint": URL,
        "adapter": adapter,
    }
    return providers.Connection(**(fields | kwargs))


def responses(monkeypatch, *items):
    wire = Mock(side_effect=items)
    monkeypatch.setattr(httpx, "request", wire)
    return wire


def test_key_lifecycle_and_destination_guard(monkeypatch):
    p = connection(key=TOKEN, endpoint=URL + "/")
    pid = providers.save(p)
    assert providers.lookup(pid).key == TOKEN
    with db.db() as con:
        stored = db.one(con, "SELECT * FROM providers WHERE id=?", pid)
    assert TOKEN not in str(stored) and stored["secret"]
    public = next(row for row in providers.get_connections() if row["id"] == pid)
    assert public["hasKey"] and "key" not in public and TOKEN not in str(public)
    draft = providers.Connection(**public)
    providers.save(draft)
    assert providers.lookup(pid).key == TOKEN
    redirect = draft.model_copy(update={"endpoint": "https://other.invalid"})
    with pytest.raises(ValueError):
        providers.save(redirect)
    wire = responses(monkeypatch, httpx.Response(200, json={"data": []}))
    providers.discover(redirect)
    assert TOKEN not in str(wire.call_args)
    draft.clear = True
    providers.save(draft)
    assert providers.lookup(pid).key == ""
    providers.remove(pid)
    assert all(row["id"] != pid for row in providers.get_connections())


@pytest.mark.parametrize(
    "fields",
    [
        {"endpoint": "file:///tmp"},
        {"endpoint": "https://user:password@example.invalid"},
        {"endpoint": URL + "?key=secret"},
        {"model": "--bad-option"},
        {"kind": "speech", "voices": " , \n"},
        {"kind": "speech", "adapter": "codex", "voices": "A"},
        {"adapter": "eleven"},
        {"adapter": "openrouter", "model": FISH_FREE, "key": TOKEN},
        {"adapter": "openrouter", "kind": "speech", "voices": "A", "key": TOKEN},
        {"adapter": "openrouter", "kind": "speech", "voices": "A", "model": FISH_FREE},
        {"adapter": "http", "body": '["bad shape"]'},
        {"adapter": "command", "endpoint": "bad.cmd"},
        {"adapter": "command", "endpoint": "worker.exe", "args": "[1]"},
    ],
)
def test_reject_invalid_configuration(fields):
    with pytest.raises(ValueError):
        providers.save(connection(**fields))


@pytest.mark.parametrize(
    ("adapter", "header", "route", "result"),
    [
        (
            "openai",
            "Authorization",
            "/chat/completions",
            {"choices": [{"message": {"content": NOTES}}]},
        ),
        ("anthropic", "x-api-key", "/messages", {"content": [{"type": "text", "text": NOTES}]}),
        (
            "gemini",
            "x-goog-api-key",
            "/models/test-1:generateContent",
            {"candidates": [{"content": {"parts": [{"text": NOTES}]}}]},
        ),
    ],
)
def test_model_routes_headers_and_responses(monkeypatch, adapter, header, route, result):
    wire = responses(monkeypatch, httpx.Response(200, json=result))
    p = connection(adapter, key=TOKEN)
    assert providers.complete(p, "a short scene") == NOTES
    assert wire.call_args.args == ("POST", URL + route)
    args = wire.call_args.kwargs
    assert args["headers"][header].endswith(TOKEN) and args["trust_env"] is False
    if adapter == "anthropic":
        assert args["headers"]["anthropic-version"]
    assert TOKEN not in str(args["json"]) and "a short scene" in str(args["json"])


@pytest.mark.parametrize(
    ("adapter", "data", "expected"),
    [
        ("anthropic", {"data": [{"id": "cloud-model"}]}, ["cloud-model"]),
        ("gemini", {"models": [{"name": "models/model-1"}]}, ["model-1"]),
        ("openai", {"data": [{"id": "model/alternative"}]}, ["model/alternative"]),
        ("eleven", {"voices": [{"voice_id": "v1"}]}, ["v1"]),
    ],
)
def test_discovery_uses_saved_credentials_only_for_original_destination(
    monkeypatch, adapter, data, expected
):
    kind = "speech" if adapter == "eleven" else "analysis"
    pid = providers.save(connection(adapter, kind=kind, voices="v1", key=TOKEN))
    wire = responses(monkeypatch, httpx.Response(200, json=data))
    p = connection(adapter, id=pid, kind=kind, voices="v1")
    assert providers.discover(p) == expected
    route = "/voices" if adapter == "eleven" else "/models"
    assert wire.call_args.args == ("GET", URL + route)
    headers = wire.call_args.kwargs["headers"]
    assert TOKEN in str(headers)
    if adapter == "anthropic":
        assert headers["anthropic-version"]


@pytest.mark.parametrize(
    "failure",
    [
        httpx.Response(401, content=TOKEN.encode()),
        httpx.Response(429, content=TOKEN.encode()),
        httpx.Response(200, content=b"not JSON"),
        httpx.Response(200, json={"unexpected": TOKEN}),
        httpx.ConnectError(TOKEN),
    ],
)
def test_provider_errors_do_not_expose_keys_or_retry_elsewhere(monkeypatch, failure):
    wire = responses(monkeypatch, failure)
    with pytest.raises(ValueError) as result:
        providers.complete(connection(key=TOKEN), "private excerpt")
    assert TOKEN not in str(result.value) and "private excerpt" not in str(result.value)
    assert wire.call_count == 1


def test_ollama_uses_only_downloaded_models(monkeypatch):
    tags = httpx.Response(
        200,
        json={
            "models": [
                {"name": "elsewhere:cloud"},
                {"name": "elsewhere:70b-cloud"},
                {"name": "remote-tag", "remote_model": "remote-large"},
                {"name": "remote", "remote_host": "https://remote.invalid"},
                {"name": "gpt-oss:20b"},
            ]
        },
    )
    wire = responses(
        monkeypatch, tags, tags, tags, httpx.Response(200, json={"message": {"content": NOTES}})
    )
    p = providers.lookup("ollama")
    assert providers.discover(p) == ["gpt-oss:20b"]
    with pytest.raises(ValueError):
        providers.complete(p.model_copy(update={"model": "elsewhere:cloud"}), "private")
    assert all(call.args[0] == "GET" for call in wire.call_args_list)
    p.model = "gpt-oss:20b"
    assert providers.complete(p, "private") == NOTES
    assert wire.call_args.args == ("POST", p.endpoint + "/api/chat")
    body = wire.call_args.kwargs["json"]
    assert body["model"] == "gpt-oss:20b" and body["stream"] is False
    assert body["format"] == "json" and body["think"] == "low"


def test_custom_http_and_command_pass_text_as_data(monkeypatch):
    manuscript = '“{{model}}”\n"$(chapter)" & !`'
    p = connection(
        "http",
        body='{"model":"{{model}}","entries":[{"value":"{{prompt}}"}]}',
        path="output.0.message",
        auth="X-Custom",
        prefix="",
        key=TOKEN,
    )
    wire = responses(
        monkeypatch, httpx.Response(200, json={"output": [{"message": json.loads(NOTES)}]})
    )
    assert json.loads(providers.complete(p, manuscript)) == json.loads(NOTES)
    assert wire.call_args.kwargs["json"]["entries"][0]["value"] == manuscript
    assert wire.call_args.kwargs["headers"] == {"X-Custom": TOKEN}
    run = Mock(return_value=subprocess.CompletedProcess([], 0, NOTES.encode(), b""))
    monkeypatch.setattr(subprocess, "run", run)
    cmd = connection("command", endpoint="worker.exe", args='["--fixed"]', key=TOKEN)
    assert providers.complete(cmd, manuscript) == NOTES
    assert run.call_args.args[0] == ["worker.exe", "--fixed"]
    args = run.call_args.kwargs
    assert not args.get("shell") and args["env"]["AUDIOBOOK_API_KEY"] == TOKEN
    assert json.loads(args["input"])["prompt"] == manuscript
    assert not Path(args["cwd"]).exists()


@pytest.mark.parametrize(
    ("adapter", "status"),
    [("codex", "Logged in using ChatGPT"), ("claude", "Login method: Claude Pro account")],
)
def test_cli_subscription_uses_restricted_temporary_session(monkeypatch, adapter, status):
    monkeypatch.setenv("OPENAI_API_KEY", TOKEN)
    monkeypatch.setenv("ANTHROPIC_API_KEY", TOKEN)
    monkeypatch.setenv("CLAUDE_CODE_USE_BEDROCK", "1")
    monkeypatch.setattr(providers.shutil, "which", lambda name: name)
    launch = Mock(
        side_effect=[
            subprocess.CompletedProcess([], 0, status.encode(), b""),
            subprocess.CompletedProcess([], 0, NOTES.encode(), b""),
        ]
    )
    monkeypatch.setattr(subprocess, "run", launch)
    assert providers.complete(connection(adapter), "private data") == NOTES
    check, command = launch.call_args_list
    assert "status" in check.args[0]
    for call in (check, command):
        assert "OPENAI_API_KEY" not in call.kwargs["env"]
        assert "ANTHROPIC_API_KEY" not in call.kwargs["env"]
        assert "CLAUDE_CODE_USE_BEDROCK" not in call.kwargs["env"]
    argv = command.args[0]
    assert "private data" not in str(argv)
    assert command.kwargs["input"] == b"private data"
    assert not Path(command.kwargs["cwd"]).exists()
    if adapter == "codex":
        assert "--ephemeral" in argv and "--ignore-user-config" in argv
        assert argv[argv.index("--web-search") + 1] == "disabled"
        assert argv[argv.index("--sandbox") + 1] == "read-only"
    else:
        assert "--restricted" in argv and "--no-session-persistence" in argv
        assert argv[argv.index("--tools") + 1] == ""


@pytest.mark.parametrize("adapter", ["codex", "claude"])
def test_cli_rejects_api_key_login_before_sending_any_text(monkeypatch, adapter):
    monkeypatch.setattr(providers.shutil, "which", lambda name: name)
    launch = Mock(return_value=subprocess.CompletedProcess([], 0, b"Login method: API key", b""))
    monkeypatch.setattr(subprocess, "run", launch)
    with pytest.raises(ValueError):
        providers.complete(connection(adapter), "private data")
    assert launch.call_count == 1 and "input" not in launch.call_args.kwargs


@pytest.mark.parametrize(
    ("exit_code", "message"),
    [(1, b"Logged in using ChatGPT"), (0, b"Sign in using ChatGPT before continuing.")],
)
def test_codex_requires_explicit_successful_status(monkeypatch, exit_code, message):
    monkeypatch.setattr(providers.shutil, "which", lambda name: name)
    launch = Mock(return_value=subprocess.CompletedProcess([], exit_code, message, b""))
    monkeypatch.setattr(subprocess, "run", launch)
    with pytest.raises(ValueError):
        providers.complete(connection("codex"), "private data")
    assert launch.call_count == 1 and "input" not in launch.call_args.kwargs


def test_speech_routes_and_pcm_wrapper(monkeypatch, tmp_path):
    # Dummy payloads only. Do not synthesize speech or invoke a real voice.
    blob = b"opaque fixture"
    inline = {"inlineData": {"data": base64.b64encode(blob).decode()}}
    wire = responses(
        monkeypatch,
        httpx.Response(200, content=blob),
        httpx.Response(200, content=blob),
        httpx.Response(200, json={"candidates": [{"content": {"parts": [inline]}}]}),
    )
    output = tmp_path / "response.wav"
    p = connection(kind="speech", voices="Ace, Echo\nNyx", model="gpt-4o-mini-tts", key=TOKEN)
    with pytest.raises(ValueError):
        providers.speak(p, "Missing", "hello", "quiet", "English", output)
    assert not wire.called and not output.exists()
    providers.speak(p, "Echo", "hello", "quiet", "English", output)
    assert wire.call_args.args[1] == URL + "/audio/speech"
    assert wire.call_args.kwargs["json"]["instructions"] == "quiet"
    assert output.read_bytes() == blob
    p.adapter = "eleven"
    providers.speak(p, "Nyx", "hello", "", "English", output)
    assert wire.call_args.args[1] == URL + "/text-to-speech/Nyx"
    assert wire.call_args.kwargs["headers"]["xi-api-key"] == TOKEN
    p.adapter = "gemini"
    providers.speak(p, "Ace", "hello", "", "English", output)
    with wave.open(str(output), "rb") as reader:
        assert (reader.getframerate(), reader.getnchannels(), reader.getsampwidth()) == (24000, 1, 2)
        assert reader.readframes(reader.getnframes()) == blob


def test_openrouter_copies_keys_only_between_its_speech_connections():
    source = providers.save(
        connection("openrouter", kind="speech", model=FISH_FREE, voices="A", key=TOKEN)
    )
    draft = connection(
        "openrouter", kind="speech", model=QWEN_FLASH, voices="Brian_v3.1", copyKeyFrom=source
    )
    with pytest.raises(ValueError):
        providers.save(draft.model_copy(update={"adapter": "openai"}))
    other = providers.save(connection(key=TOKEN))
    with pytest.raises(ValueError):
        providers.save(draft.model_copy(update={"copyKeyFrom": other}))
    pid = providers.save(draft)
    public = next(p for p in providers.get_connections() if p["id"] == pid)
    assert public["endpoint"] == "https://openrouter.ai/api/v1" and public["hasKey"]
    assert TOKEN not in str(public) and "copyKeyFrom" not in public
    with db.db() as con:
        stored = db.one(con, "SELECT * FROM providers WHERE id=?", pid)
    assert TOKEN not in str(stored) and "copyKeyFrom" not in stored["settings"]
    providers.remove(source)
    assert providers.lookup(pid).key == TOKEN
    with pytest.raises(ValueError):
        providers.save(
            providers.Connection(**public).model_copy(update={"adapter": "openai", "endpoint": URL})
        )


@pytest.mark.parametrize(
    ("model", "voice", "label", "fmt", "directed"),
    [
        (FISH_FREE, "9a9cf47702da476aa4629e2506d4a857", "Hannah", "mp3", True),
        ("fish-audio/s3-pro", "933563129e564b19a115bedd57b7406a", "Sarah", "mp3", True),
        (QWEN_FLASH, "Abby_v3.1", "Abby", "mp3", True),
        (VOXTRAL, "en_paul_neutral", "Paul", "mp3", False),
        ("google/gemini-3.8-flash-tts", "Kore", "Kore", "wav", True),
        ("heygen/voice", "custom-id", "custom-id", "pcm", False),
        (
            "qwen/qwen-audio-3.1-tts-next",
            openrouter_speech.DEFAULT_VOICE,
            "Provider default",
            "mp3",
            False,
        ),
    ],
)
def test_openrouter_speech_request(monkeypatch, tmp_path, model, voice, label, fmt, directed):
    p = connection("openrouter", kind="speech", model=model, voices=voice, key=TOKEN)
    saved = providers.lookup(providers.save(p))
    entry = next(v for v in audio.catalog() if v["id"] == f"external:{saved.id}:{voice}")
    assert entry["name"] == label and entry["detail"] == model
    wire = responses(monkeypatch, httpx.Response(200, content=b"fixture!"))
    output = tmp_path / "take.wav"
    providers.speak(saved, voice, "Hello!", "softly", "English", output)
    assert wire.call_args.args == ("POST", "https://openrouter.ai/api/v1/audio/speech")
    assert wire.call_args.kwargs["headers"] == {"Authorization": f"Bearer {TOKEN}"}
    expected = {"model": model, "input": "Hello!", "response_format": fmt}
    if voice != openrouter_speech.DEFAULT_VOICE:
        expected["voice"] = voice
    if directed:
        expected["instructions"] = "softly"
    assert wire.call_args.kwargs["json"] == expected
    if fmt == "pcm":
        with wave.open(str(output), "rb") as reader:
            assert reader.getparams()[:3] == (1, 2, 44100)
            assert reader.readframes(4) == b"fixture!"
    else:
        assert output.read_bytes() == b"fixture!"


@pytest.mark.parametrize("status", [200, 400, 402, 429])
def test_openrouter_errors_never_retry_or_switch_to_paid_speech(monkeypatch, tmp_path, status):
    p = connection("openrouter", kind="speech", model=FISH_FREE, key=TOKEN, voices="custom-id")
    saved = providers.lookup(providers.save(p))
    wire = responses(monkeypatch, httpx.Response(status, json={"error": TOKEN}))
    output = tmp_path / "audio.wav"
    with pytest.raises(ValueError) as error:
        providers.speak(saved, "custom-id", "private", "", "English", output)
    assert TOKEN not in str(error.value) and not output.exists()
    assert wire.call_count == 1 and wire.call_args.kwargs["json"]["model"] == "fish-audio/s3-pro:free"


def test_openrouter_preview_respects_consent_limit_and_cache(monkeypatch, tmp_path):
    model = "vendor/narrator"
    p = connection(
        "openrouter",
        kind="speech",
        model=model,
        key=TOKEN,
        voices="custom-id, custom-id",
        speech={"model": model, "format": "wav", "maxCharacters": 6},
    )
    pid = providers.save(p)
    voice = f"external:{pid}:custom-id"
    assert [v["name"] for v in audio.catalog() if v["id"] == voice] == ["custom-id"]
    sample = tmp_path / "fixture.wav"
    with wave.open(str(sample), "wb") as f:
        f.setparams((1, 2, 24000, 0, "NONE", ""))
        f.writeframes(b"\x00\x10" * 2400)
    response = httpx.Response(200, content=sample.read_bytes())
    wire = responses(monkeypatch, response, response)
    monkeypatch.setattr(audio, "convert", shutil.copyfile)
    with pytest.raises(ValueError, match="Confirm"):
        audio.preview({}, voice, "First. Next.", [])
    assert not wire.called
    take = audio.preview({}, voice, "First. Next.", [pid])
    assert [call.kwargs["json"]["input"] for call in wire.call_args_list] == ["First.", "Next."]
    assert all(call.kwargs["json"]["response_format"] == "wav" for call in wire.call_args_list)
    with wave.open(str(audio.MEDIA / take["audio"]), "rb") as result:
        assert result.getnframes() == 4800
    p.speech = openrouter_speech.SpeechSettings(
        model=model, format="wav", maxCharacters=6, price={"perCharacter": 0.001, "basis": "character"}
    )
    providers.save(p)
    assert audio.preview({}, voice, "First. Next.", [pid]) == take
    assert wire.call_count == 2


def test_unconfirmed_actions_cannot_send_manuscript_or_preview():
    for kind in ("analyze", "test"):
        action = SimpleNamespace(kind=kind, provider="codex", confirmed=[])
        with pytest.raises(ValueError, match="Confirm"):
            work.perform(action, Mock())
    with pytest.raises(ValueError, match="Confirm"):
        audio.preview({}, "external:abc:Echo", "private", [])


@pytest.mark.parametrize(
    "bad",
    [
        "not JSON",
        '{"lines":[]}',
        '{"lines":[[1,"A","neutral","natural",0.5],[1,"B","neutral","natural",0.9]]}',
        '{"lines":[[99,"A","neutral","natural",0.9]]}',
        '{"lines":[[1,"<b>","neutral","natural",0.9]]}',
        '{"lines":[[1,"A","neutral","natural",NaN]]}',
        '{"lines":[[1,"A","neutral","natural",2]]}',
        '{"lines":[[1,"A","neutral","natural",0.9,"rewritten text"]]}',
    ],
)
def test_untrusted_analysis_output(bad):
    with pytest.raises(ValueError):
        analysis.parse_result(bad, {1})


def book_with(*chapters):
    raw = []
    for n, segments in enumerate(chapters, 1):
        raw.append(
            {
                "title": f"Chapter {n}",
                "source": "\n".join(s["text"] for s in segments),
                "segments": segments,
            }
        )
    return db.save_book({"chapters": raw}, title="Fixture")


def lines(book):
    with db.db() as con:
        return db.select_lines(con, book)["items"]


def test_analyze_only_requested_unlocked_lines_and_preserve_aliases(monkeypatch):
    book = book_with(
        [
            {"text": "Heading", "kind": "heading", "review": "heading"},
            {"text": "Look up.", "kind": "dialogue", "speaker": "Unknown", "review": "ambiguous"},
            {"text": "Manual.", "review": "manual"},
            {"text": "Locked.", "review": "locked"},
            {"text": "Trust me.", "speaker": "Aria"},
            {"text": "***", "kind": "silence", "review": "silence"},
            {"text": "Who is it?", "kind": "dialogue", "review": "unknown"},
        ],
        [{"text": "Different chapter.", "review": "other"}],
    )
    with db.db() as con:
        con.execute("UPDATE actors SET aliases='Ari' WHERE name='Aria'")
        con.execute("UPDATE lines SET audio='take.wav',seconds=1.2,manual=(idx=3),locked=(idx=4)")
    before = lines(book)
    pid = providers.save(connection())
    result = '{"lines":[[2,"Ari","urgent","loud",0.95],[7,"Unknown","neutral","soft",0.4]]}'
    complete = Mock(return_value=result)
    monkeypatch.setattr(providers, "complete", complete)
    chapter = before[0]["chapter"]
    analysis.analyze(book, chapter, pid, True, Mock())
    sent = json.loads(complete.call_args.args[1].removeprefix(analysis.PROMPT))
    assert [s[0] for s in sent["story"] if isinstance(s[0], int)] == [2, 7]
    assert "Different chapter" not in str(sent)
    after = lines(book)
    assert [s["text"] for s in after] == [s["original"] for s in before]
    assert after[1]["speaker"] == "Aria" and not after[1]["review"]
    assert (after[1]["audio"], after[1]["seconds"]) == ("", 0)
    assert after[6]["review"] and after[6]["confidence"] == 0.4
    for i in (0, 2, 3, 4, 5, 7):
        assert before[i] == after[i]
    analysis.analyze(book, chapter, pid, True, Mock())
    assert complete.call_count == 1


def test_failed_batch_resumes_without_rebilling_prior_chapter(monkeypatch):
    pid = providers.save(connection())
    book = book_with([{"text": "A sentence."}], [{"text": "Another sentence."}])
    complete = Mock(
        side_effect=[NOTES, ValueError("stopped"), '{"lines":[[2,"Bea","neutral","soft",1]]}']
    )
    monkeypatch.setattr(providers, "complete", complete)
    with pytest.raises(ValueError, match="stopped"):
        analysis.analyze(book, "", pid, False, Mock())
    one, two = lines(book)
    assert one["analyzed"] and not two["analyzed"]
    analysis.analyze(book, "", pid, False, Mock())
    assert [s["speaker"] for s in lines(book)] == ["Ari", "Bea"]
    assert complete.call_count == 3


def test_partial_notes_leave_skipped_line_available_for_retry(monkeypatch):
    pid = providers.save(connection())
    book = book_with([{"text": "A sentence."}, {"text": "Another sentence."}])
    complete = Mock(side_effect=[NOTES, '{"lines":[[2,"Bea","neutral","soft",1]]}'])
    monkeypatch.setattr(providers, "complete", complete)
    analysis.analyze(book, "", pid, False, Mock())
    one, two = lines(book)
    assert one["analyzed"] and not two["analyzed"] and two["review"]
    analysis.analyze(book, "", pid, True, Mock())
    assert [s["speaker"] for s in lines(book)] == ["Ari", "Bea"]
    assert complete.call_count == 2


def test_cancel_during_request_keeps_completed_notes(monkeypatch):
    pid = providers.save(connection())
    book = book_with([{"text": "A sentence."}], [{"text": "Another sentence."}])
    job = work.Job()

    def finish_request(*_):
        job.stop.set()
        return NOTES

    monkeypatch.setattr(providers, "complete", finish_request)
    with pytest.raises(InterruptedError):
        analysis.analyze(book, "", pid, False, job)
    one, two = lines(book)
    assert one["analyzed"] and one["speaker"] == "Ari"
    assert not two["analyzed"]


def test_ollama_default_model_stays_pinned_during_run_and_keys_the_cache(monkeypatch):
    book = book_with([{"text": "Chapter one."}], [{"text": "Chapter two."}])
    discover = Mock(return_value=["local-large", "local-small"])
    complete = Mock(side_effect=[NOTES, '{"lines":[[2,"Bea","neutral","soft",1]]}', NOTES])
    monkeypatch.setattr(providers, "discover", discover)
    monkeypatch.setattr(providers, "complete", complete)
    analysis.analyze(book, "", "ollama", False, Mock())
    assert [call.args[0].model for call in complete.call_args_list] == ["local-large", "local-large"]
    analysis.analyze(book, "", "ollama", False, Mock())
    assert complete.call_count == 2
    discover.return_value = ["local-small"]
    analysis.analyze(book, lines(book)[0]["chapter"], "ollama", False, Mock())
    assert complete.call_count == 3
    assert complete.call_args.args[0].model == "local-small"


def test_connection_rename_keeps_recordings_but_model_change_invalidates_only_unlocked_takes():
    pid = providers.save(connection(kind="speech", voices="Ace", key=TOKEN))
    book = book_with([{"text": "First."}, {"text": "Second."}])
    with db.db() as con:
        con.execute("UPDATE actors SET voice=?", (f"external:{pid}:Ace",))
        con.execute("UPDATE lines SET audio='take.wav',seconds=2,locked=(idx=2)")
    with pytest.raises(ValueError):
        providers.remove(pid)
    p = providers.lookup(pid)
    original = providers.fingerprint(p)
    assert TOKEN not in str(original)
    p.name = "Cosmetic rename"
    p.voices = "Ace, Bea"
    providers.save(p)
    assert providers.fingerprint(p) == original
    assert all(line["audio"] == "take.wav" for line in lines(book))
    p.model = "another-model"
    providers.save(p)
    assert [line["audio"] for line in lines(book)] == ["", "take.wav"]
