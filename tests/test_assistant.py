"""The assistant can request work. Only the window can authorize a file or connection."""

import pytest
from fastapi.testclient import TestClient

from studio import audio, db, providers


@pytest.fixture
def chat(backend):
    with TestClient(backend.app, headers={"x-assistant-key": backend.ASSISTANT_TOKEN}) as client:
        yield client


def call(chat, command, **data):
    response = chat.post("/api/assistant/" + command, json=data)
    assert response.is_success, response.text
    return response.json()


def test_restricted_api_and_metadata_only(client, chat, backend, monkeypatch):
    assert client.post("/api/assistant/list_books", json={}).status_code == 403
    assert chat.get("/api/setup").status_code == 403
    assert chat.post("/api/run", json={}).status_code == 403
    assert chat.post("/api/assistant/approval", json={}).status_code == 400
    assert (
        chat.post("/api/assistant/import_book", json={"sample": True, "text": "Another"}).status_code
        == 400
    )
    result = call(chat, "import_book", text="Secret words buried under the sand.", title="A tale")
    book = result["book"]
    assert "Secret words" not in str(call(chat, "describe_book", book=book))
    assert call(chat, "list_books", query="TALE")["books"][0]["id"] == book
    assert (
        chat.post(
            "/api/assistant/make_audiobook", json={"book": book, "confirmed": ["abc"]}
        ).status_code
        == 422
    )
    monkeypatch.setattr(
        audio,
        "catalog",
        lambda: [
            dict(
                id="library:abc",
                name="Ada",
                engine="library",
                detail="Soft",
                available=True,
                audio="ref.wav",
                transcript="Private recording",
            )
        ],
    )
    voices = call(chat, "list_voices")
    assert voices["voices"][0]["id"] == "library:abc"
    assert "Private recording" not in str(voices) and "ref.wav" not in str(voices)
    assert backend.TOKEN not in str(voices)


def test_file_approval_cancel_and_picker(backend, chat, client, tmp_path, monkeypatch):
    source = tmp_path / "Original.txt"
    source.write_text("No one had seen that house in years.", encoding="utf8")
    pending = call(chat, "import_book", file_path=str(source))
    assert pending["needs_approval"]
    job = pending["job_id"]
    assert chat.post("/api/approval", json={"id": job, "allow": True}).status_code == 403
    assert client.post("/api/approval", json={"id": "wrong", "allow": True}).status_code == 400
    assert chat.post("/api/assistant/import_book", json={"sample": True}).status_code == 409
    call(chat, "stop_job", job_id=job)
    assert call(chat, "job_status", job_id=job, wait_seconds=2)["state"] == "stopped"
    assert not db.library()
    monkeypatch.setattr(backend.app.state, "choose_book", lambda: [str(source)], raising=False)
    picked = call(chat, "import_book")
    assert picked["state"] == "done"
    assert source.read_bytes() == (db.ORIGINALS / (picked["book"] + ".txt")).read_bytes()
    assert client.get("/api/status", params={"id": job}).json()["state"] == "stopped"
    assert client.post("/api/stop", params={"id": job}).status_code == 400
    assert chat.post("/api/assistant/stop_job", json={"job_id": job}).status_code == 400


def test_connected_preview_then_export_need_distinct_desktop_decisions(
    backend, chat, client, monkeypatch
):
    pid = providers.save(
        providers.Connection(
            name="Example",
            kind="speech",
            adapter="openai",
            endpoint="https://example.org",
            model="reader",
            voices="Ada, Ben",
        )
    )
    voices = [f"external:{pid}:{v}" for v in ("Ada", "Ben")]
    sent = []

    def preview(info, voice, text, confirmed, speaker, **settings):
        sent.append((voice, text, confirmed))
        return dict(audio="a" * 64 + ".wav")

    monkeypatch.setattr(audio, "preview", preview)
    monkeypatch.setattr(providers, "request", lambda *args: pytest.fail("Unexpected network request"))
    book = call(chat, "import_book", text="A walk in the park.", title="The Park")["book"]
    call(chat, "set_cast", book=book, parts=[dict(speaker="Narrator", voice=voices[0])], solo=True)
    text = "Café in the morning."
    first = call(chat, "preview_voices", voices=voices, book=book, text=text)
    assert first["needs_approval"] and not sent
    assert text not in str(first)
    assert client.get("/api/status").json()["approval"]["byProvider"] == {
        pid: dict(chars=len(text) * 2, bytes=len(text.encode()) * 2)
    }
    decision = {"id": first["job_id"], "allow": True}
    assert client.post("/api/approval", json=decision).is_success
    clips = call(chat, "job_status", job_id=first["job_id"], wait_seconds=2)["clips"]
    assert [c["label"] for c in clips] == ["A", "B"]
    assert sent == [(v, text, [pid]) for v in voices]
    second = call(chat, "make_audiobook", book=book)
    assert second["needs_approval"]
    assert client.get("/api/status").json()["approval"]["ids"] == [pid]
    assert client.post("/api/approval", json=decision).status_code == 400
    assert client.post("/api/approval", json={"id": second["job_id"], "allow": False}).is_success
    assert call(chat, "job_status", job_id=second["job_id"], wait_seconds=2)["state"] == "stopped"
    assert not db.project(book)["exports"]
