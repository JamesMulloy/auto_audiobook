"""Exercise desktop approvals and MCP scoping across real HTTP request boundaries."""

import secrets
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from studio import audio, db, providers, reading, sharing


@pytest.fixture()
def chat(backend, monkeypatch):
    monkeypatch.setattr(sharing, "_until", {})
    headers = {"x-assistant-key": backend.ASSISTANT_TOKEN, "x-folio-client": secrets.token_hex(16)}
    with TestClient(backend.app, headers=headers) as agent:
        yield agent


def call(chat, command, **args):
    result = chat.post("/api/assistant/" + command, json=args)
    assert result.is_success, result.text
    return result.json()


def decide(client, chat, request, allow=True):
    assert request["needs_approval"]
    job_id = request["job_id"]
    assert client.post("/api/approval", json=dict(id=job_id, allow=allow)).is_success
    return call(chat, "job_status", job_id=job_id, wait_seconds=2)


def grant(client, chat, book):
    assert decide(client, chat, call(chat, "request_book_access", book=book))["state"] == "done"


def private(chat, book):
    assert not call(chat, "describe_book", book=book)["text_access"]
    for command in (
        "read_passage",
        "casting_brief",
        "list_notes",
        "suggest_scenes",
        "find_pronunciations",
    ):
        response = chat.post("/api/assistant/" + command, json=dict(book=book))
        assert response.status_code == 400 and "request_book_access" in response.text


def test_connection_and_book_scoped_approval_and_revoke(client, chat, backend):
    book = call(chat, "import_book", sample=True)["book"]
    other = call(chat, "import_book", text="A different book.", title="Other")["book"]
    private(chat, book)
    assert chat.get("/api/chat-access").status_code == 403
    assert chat.get(f"/api/books/{book}/notes").status_code == 403
    pending = call(chat, "request_book_access", book=book)
    private(chat, book)
    assert decide(client, chat, pending, False)["state"] == "stopped"
    private(chat, book)
    grant(client, chat, book)
    assert call(chat, "describe_book", book=book)["text_access"]
    assert call(chat, "read_passage", book=book, limit=1)["next_offset"] == 1
    assert call(chat, "casting_brief", book=book)["total"] >= 2
    pick = call(chat, "suggest_scenes", book=book)["scenes"][0]
    around = call(chat, "read_passage", book=book, line=pick["first_line"], context=2)
    assert [row["id"] for row in around["lines"] if row["match"]] == [pick["first_line"]]
    assert call(chat, "find_pronunciations", book=book)["total"] > 0
    private(chat, other)

    client_id = chat.headers["x-folio-client"]
    data = client.get("/api/chat-access").json()
    assert Path(data["command"]).is_file() and Path(data["args"][0]).is_file()
    assert not any(
        secret in str(data) for secret in (client_id, backend.ASSISTANT_TOKEN, backend.TOKEN)
    )
    assert [g["book"] for g in data["grants"]] == [book]
    chat.headers.pop("x-folio-client")
    private(chat, book)
    assert chat.post("/api/assistant/request_book_access", json=dict(book=book)).status_code == 400
    chat.headers["x-folio-client"] = secrets.token_hex(16)
    private(chat, book)
    grant(client, chat, book)
    assert len(client.get("/api/chat-access").json()["grants"]) == 1
    url = f"/api/chat-access/revoke?book={book}"
    assert chat.post(url).status_code == 403
    assert client.post(url).is_success
    private(chat, book)
    chat.headers["x-folio-client"] = client_id
    private(chat, book)
    assert not client.get("/api/chat-access").json()["grants"]


def test_grant_expires_and_archiving_revokes(client, chat):
    book = call(chat, "import_book", sample=True)["book"]
    grant(client, chat, book)
    key = book, chat.headers["x-folio-client"]
    assert sharing._until[key] - sharing.time.monotonic() == pytest.approx(3600, abs=5)
    sharing._until[key] = 0
    private(chat, book)
    assert not client.get("/api/chat-access").json()["grants"]
    grant(client, chat, book)
    assert client.post(f"/api/books/{book}/archive?archived=true").is_success
    private(chat, book)
    assert chat.post("/api/assistant/request_book_access", json=dict(book=book)).status_code == 400


def test_notebook_is_append_only_from_chat_and_filterable(client, chat):
    book = call(chat, "import_book", sample=True)["book"]
    actor = call(chat, "describe_book", book=book)["cast"][0]["id"]
    url = f"/api/books/{book}/notes"
    note = dict(title="A pact", body="Every promise is a whisper.", actor=actor)
    result = client.post(url, json=note).json()
    assert client.get(url).json() == [result]
    assert "Every promise" not in str(call(chat, "describe_book", book=book))
    assert chat.post("/api/assistant/save_note", json=dict(book=book, **note)).status_code == 400
    grant(client, chat, book)
    attempt = dict(book=book, note_id=result["id"], **note)
    assert chat.post("/api/assistant/save_note", json=attempt).status_code == 422
    for i in range(5):
        call(chat, "save_note", book=book, title=f"Scene {i}", body="Tense")
    assert call(chat, "list_notes", book=book)["next_offset"] == 5
    assert call(chat, "list_notes", book=book, offset=5)["notes"] == [result]
    assert call(chat, "list_notes", book=book, actor=actor)["notes"] == [result]
    update = dict(note_id=result["id"], title="A correction", body="Speak clearly.")
    assert client.post(url, json=update).is_success
    assert not call(chat, "list_notes", book=book, actor=actor)["notes"]
    assert client.delete(url + "/" + result["id"]).is_success
    assert call(chat, "list_notes", book=book)["total"] == 5


def test_proposed_corrections_need_specific_approval_and_active_access(client, chat):
    book = call(chat, "import_book", sample=True)["book"]
    grant(client, chat, book)
    lines = call(chat, "read_passage", book=book, speaker="Tomas")["lines"]
    line = next(item for item in lines if item["kind"] == "dialogue")
    change = dict(line=line["id"], expected_speaker="Tomas", speaker="Nell")

    def propose():
        return call(chat, "assign_speakers", book=book, changes=[change])

    pending = propose()
    approval = client.get("/api/status").json()["approval"]
    assert approval["changes"][0]["text"] == line["text"]
    assert line["text"] not in str(call(chat, "job_status"))
    assert decide(client, chat, pending, False)["state"] == "stopped"
    pending = propose()
    assert client.post(f"/api/chat-access/revoke?book={book}").is_success
    assert decide(client, chat, pending)["state"] == "error"
    grant(client, chat, book)
    pending = propose()
    with db.db() as con:
        db.change(con, "lines", line["id"], dict(text="A revision"))
    assert decide(client, chat, pending)["state"] == "error"
    assert decide(client, chat, propose())["done"] == 1
    changed = call(chat, "read_passage", book=book, query="A revision")["lines"][0]
    assert changed["manual"] and changed["speaker"] == "Nell"
    request = chat.post("/api/assistant/assign_speakers", json=dict(book=book, changes=[change]))
    assert request.status_code == 400 and "manually" in request.text


def test_revocation_during_page_load_drops_the_result(client, chat, monkeypatch):
    book = call(chat, "import_book", sample=True)["book"]
    grant(client, chat, book)
    read = reading.read_passage

    def revoke_while_reading(*args):
        data = read(*args)
        sharing.revoke(book)
        return data

    monkeypatch.setattr(reading, "read_passage", revoke_while_reading)
    result = chat.post("/api/assistant/read_passage", json=dict(book=book))
    assert result.status_code == 400 and "Greyhaven" not in result.text


def test_failed_jobs_keep_manuscript_diagnostics_in_folio(client, chat, backend, monkeypatch):
    book = call(chat, "import_book", sample=True)["book"]

    def fail(*args):
        raise ValueError("Chapter 3, line 42 (Narrator) · Cannot decode the secret message")

    monkeypatch.setattr(backend, "perform", fail)
    result = call(chat, "make_audiobook", book=book)
    assert result["state"] == "error" and "Chapter 3, line 42" in result["message"]
    assert "secret message" not in str(result)
    assert "secret message" in client.get("/api/status").json()["message"]


def test_other_connection_cannot_discover_or_stop_active_request(client, chat):
    book = call(chat, "import_book", sample=True)["book"]
    owner = chat.headers["x-folio-client"]
    pending = call(chat, "request_book_access", book=book)
    chat.headers["x-folio-client"] = secrets.token_hex(16)
    assert call(chat, "job_status")["state"] == "idle"
    job = dict(job_id=pending["job_id"])
    assert call(chat, "job_status", **job)["state"] == "idle"
    assert chat.post("/api/assistant/stop_job", json=job).status_code == 400
    assert owner not in str(client.get("/api/status").json())
    chat.headers["x-folio-client"] = owner
    assert decide(client, chat, pending, False)["state"] == "stopped"


def test_estimates_and_scene_approval_use_solo_and_exclude_cached_lines(client, chat, monkeypatch):
    book = call(chat, "import_book", sample=True)["book"]
    grant(client, chat, book)
    pid = providers.save(
        providers.Connection(
            name="Reader",
            kind="speech",
            adapter="openrouter",
            key="synthetic-test-only",
            model="example/reader",
            speech=dict(
                model="example/reader",
                price=dict(basis="byte", perCharacter=0.001),
                checked="2026-12-01",
            ),
            voices="River",
        )
    )
    call(
        chat,
        "set_cast",
        book=book,
        solo=True,
        parts=[dict(speaker="Narrator", voice=f"external:{pid}:River")],
    )
    monkeypatch.setattr(audio, "render", lambda *a: pytest.fail("Unapproved recording"))
    with db.db() as con:
        first, _, third = db.select_lines(con, book, limit=3)["items"]
        con.execute("UPDATE lines SET audio='cached.wav' WHERE id<>?", (third["id"],))
    checked = []

    def validate(name):
        checked.append(name)
        return 1.0

    monkeypatch.setattr(audio, "take_duration", validate)
    plan = call(chat, "describe_book", book=book, estimate=True)["connected_speech"]
    assert checked == ["cached.wav"]
    assert plan["lines"] == 1
    expected_bytes = len(third["text"].encode())
    assert plan["connections"][0]["estimated_usd"] == pytest.approx(0.001 * expected_bytes)
    assert plan["connections"][0]["price_checked"] == "2026-12-01"
    assert "https://" not in str(plan)
    assert "synthetic-test-only" not in str(plan)
    pending = call(chat, "preview_scene", book=book, first_line=first["id"], count=3)
    approval = client.get("/api/status").json()["approval"]
    assert approval["ids"] == [pid]
    assert approval["byProvider"][pid] == dict(chars=len(third["text"]), bytes=expected_bytes)
    assert decide(client, chat, pending, False)["state"] == "stopped"
