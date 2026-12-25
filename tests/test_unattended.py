"""Exercise the separate unattended capability through the assistant HTTP API."""

import secrets

import pytest
from fastapi.testclient import TestClient

from studio import audio, db, providers, scenes, sharing, work


@pytest.fixture()
def chat(backend, monkeypatch):
    monkeypatch.setattr(sharing, "_until", {})
    headers = {"x-assistant-key": backend.UNATTENDED_TOKEN, "x-folio-client": secrets.token_hex(16)}
    with TestClient(backend.app, headers=headers) as agent:
        yield agent


@pytest.fixture()
def book(backend):
    lines = [dict(text="Is it time?", speaker="Ada"), dict(text="Almost.", speaker="Ben")]
    return db.save_book(dict(chapters=[dict(title="One", source="", segments=lines)]))


def call(chat, command, **args):
    result = chat.post("/api/assistant/" + command, json=args)
    assert result.is_success, result.text
    data = result.json()
    if "job_id" in data:
        assert data["state"] == "done" and not data.get("needs_approval"), data
    return data


def test_immediate_access_only_to_active_books(chat, book, client):
    assert call(chat, "describe_book", book=book)["text_access"]
    assert call(chat, "read_passage", book=book)["lines"][0]["text"] == "Is it time?"
    call(chat, "save_note", book=book, title="Pacing", body="Pause here.")
    assert call(chat, "list_notes", book=book)["notes"][0]["body"] == "Pause here."
    assert call(chat, "request_book_access", book=book)["state"] == "done"
    assert not client.get("/api/chat-access").json()["grants"]

    assert client.post(f"/api/books/{book}/archive?archived=true").is_success
    assert not call(chat, "describe_book", book=book)["text_access"]
    for command in ("read_passage", "list_notes", "request_book_access"):
        assert chat.post("/api/assistant/" + command, json=dict(book=book)).status_code == 400


def test_capability_is_separate_from_desktop_and_standard_chat(chat, book, backend, monkeypatch):
    shown = []
    monkeypatch.setattr(backend.app.state, "show_window", lambda: shown.append(True), raising=False)
    assert chat.get("/api/chat-access").status_code == 403
    headers = {"x-studio-key": backend.UNATTENDED_TOKEN}
    assert chat.get("/api/setup", headers=headers).status_code == 403
    assert chat.post("/api/approval", json=dict(id="test", allow=True)).status_code == 403
    call(chat, "request_book_access", book=book)
    assert not shown

    # Keep the same client ID. A regular key cannot inherit or opt into unattended access.
    chat.headers["x-assistant-key"] = backend.ASSISTANT_TOKEN
    chat.headers["x-folio-unattended"] = "true"
    assert not call(chat, "describe_book", book=book)["text_access"]
    assert shown
    path = "/api/assistant/read_passage"
    assert chat.post(path, json=dict(book=book)).status_code == 400
    assert chat.post(path, json=dict(book=book, unattended=True)).status_code == 422


def test_unattended_access_requires_a_valid_client_id(chat, book):
    chat.headers.pop("x-folio-client")
    for headers in ({}, {"x-folio-client": "x" * 32}, {"x-folio-client": "a" * 31}):
        result = chat.post("/api/assistant/read_passage", json=dict(book=book), headers=headers)
        assert result.status_code == 400 and "Reconnect" in result.text


def test_same_client_id_in_standard_mode_does_not_own_unattended_preview(chat, backend, monkeypatch):
    monkeypatch.setattr(audio, "catalog", lambda: [dict(id="local", available=True)])
    monkeypatch.setattr(audio, "preview", lambda *a, **kw: dict(audio="private.wav"))
    preview = call(chat, "preview_voices", voices=["local"])
    job = dict(job_id=preview["job_id"])
    assert call(chat, "job_status", **job)["clips"] == preview["clips"]

    chat.headers["x-assistant-key"] = backend.ASSISTANT_TOKEN
    assert call(chat, "job_status")["state"] == "idle"
    assert call(chat, "job_status", **job)["state"] == "idle"
    assert chat.post("/api/assistant/stop_job", json=job).status_code == 400


def test_missing_import_source_never_opens_the_picker(chat, backend, monkeypatch):
    picks = []
    monkeypatch.setattr(backend.app.state, "choose_book", lambda: picks.append(1), raising=False)
    result = chat.post("/api/assistant/import_book", json={})
    assert not picks
    assert result.status_code == 400 and "file path" in result.text


def test_import_local_file_without_a_prompt(chat, tmp_path):
    source = tmp_path / "Story.txt"
    source.write_text("A bat flew past the window.", encoding="utf8")
    imported = call(chat, "import_book", file_path=str(source))
    page = call(chat, "read_passage", book=imported["book"], query="bat")
    assert page["lines"][0]["text"] == "A bat flew past the window."


def test_speaker_changes_still_check_expected_speaker_and_locks(chat, book):
    first, second = call(chat, "read_passage", book=book)["lines"]
    with db.db() as con:
        db.change(con, "lines", second["id"], dict(locked=1))
    change = dict(line=first["id"], expected_speaker="Ada", speaker="Ben")
    locked = dict(line=second["id"], expected_speaker="Ben", speaker="Ada")
    stale = dict(change, expected_speaker="Narrator")
    for changes, reason in (([stale], "changed"), ([change, locked], "locked")):
        result = chat.post("/api/assistant/assign_speakers", json=dict(book=book, changes=changes))
        assert result.status_code == 400 and reason in result.text
    assert call(chat, "assign_speakers", book=book, changes=[change])["done"] == 1
    updated, untouched = call(chat, "read_passage", book=book)["lines"]
    assert updated["speaker"] == "Ben" and updated["manual"]
    assert untouched["speaker"] == "Ben" and untouched["locked"]


def test_connected_jobs_confirm_only_the_connections_they_use(chat, book, monkeypatch):
    a, b = db.uid(), db.uid()
    voices = [f"external:{a}:Ada", f"external:{b}:Ben"]
    confirmed = []

    def preview(info, voice, text, ids, speaker, **settings):
        confirmed.append(ids)
        return dict(audio="preview.wav")

    monkeypatch.setattr(audio, "catalog", lambda: [dict(id=v, available=True) for v in voices])
    monkeypatch.setattr(audio, "preview", preview)
    monkeypatch.setattr(audio, "render", lambda info, lines, ids, job: confirmed.append(ids))
    monkeypatch.setattr(scenes, "mix_scene", lambda *args: dict(audio="scene.wav", seconds=1))
    monkeypatch.setattr(work, "publish", lambda *args: {})
    monkeypatch.setattr(providers, "request", lambda *args: pytest.fail("Unexpected network request"))
    parts = [dict(speaker="Ada", voice=voices[0]), dict(speaker="Ben", voice=voices[1])]
    call(chat, "set_cast", book=book, parts=parts, solo=False)
    first = call(chat, "read_passage", book=book)["lines"][0]["id"]
    call(chat, "preview_voices", book=book, voices=[voices[1]], text="Hello.")
    call(chat, "preview_scene", book=book, first_line=first, count=1)
    call(chat, "make_audiobook", book=book)
    assert confirmed == [[b], [a], sorted([a, b])]
