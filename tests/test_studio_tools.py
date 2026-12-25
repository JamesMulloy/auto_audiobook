"""Integrated desktop and chat workflows in a temporary library."""

import pytest

from studio import audio, db, editing, work


def _book():
    return db.save_book(
        dict(
            chapters=[
                dict(
                    title="At dusk",
                    source="",
                    segments=[
                        dict(text="The ferry left.", speaker="Narrator"),
                        dict(text="Next stop, Château.", speaker="Ada", review="Check"),
                        dict(text="Where?", speaker="Bo"),
                    ],
                )
            ]
        )
    )


def _lines(book):
    with db.db() as con:
        return db.select_lines(con, book)["items"]


def test_pins_and_lookup_respect_book_boundaries(client):
    book, other = _book(), _book()
    line = _lines(book)[1]
    with db.db() as con:
        con.execute("UPDATE lines SET idx=idx*10")
    assert client.get(f"/api/books/{book}/locate/{line['id']}").json() == dict(
        chapter=line["chapter"], offset=1
    )
    assert client.get(f"/api/books/{other}/locate/{line['id']}").status_code == 400
    assert client.post("/api/pins", json=dict(book="missing", pinned=True)).status_code == 400
    assert client.post("/api/pins", json=dict(book=book, pinned=True)).json() == [book]
    assert client.get("/api/pins").json() == [book]
    assert client.post("/api/pins", json=dict(book=book, pinned=False)).json() == []


def test_cast_transfer_requires_the_current_preview(client, monkeypatch):
    book, source = _book(), _book()
    monkeypatch.setattr(audio, "catalog", lambda: [dict(id="local", available=True)])
    with db.db() as con:
        con.execute("UPDATE actors SET voice='local' WHERE book=?", (source,))
    path = f"/api/books/{book}/transfer"

    def preview():
        rows = client.get(path, params=dict(source=source)).json()["roles"]
        return dict(source=source, actors=[rows[0]["actor"]], roles=rows[:1])

    pending = preview()
    original = db.project(book)
    with db.db() as con:
        con.execute("UPDATE actors SET direction='Calm' WHERE book=?", (source,))
    assert client.post(path, json=pending).status_code == 400
    assert db.project(book) == original
    pending = preview()
    with db.db() as con:
        con.execute("UPDATE actors SET rate=1.15 WHERE book=?", (book,))
    assert client.post(path, json=pending).status_code == 400
    assert db.project(book)["actors"][0]["rate"] == 1.15
    assert client.post(path, json=preview()).json() == dict(changed=1)
    changed = [a["name"] for a in db.project(book)["actors"] if a["direction"] == "Calm"]
    assert changed == ["Narrator"]


def test_scene_usage_counts_only_selected_spoken_text_and_checks_consent(client, backend, monkeypatch):
    book = _book()
    first, second, third = _lines(book)
    with db.db() as con:
        con.execute("UPDATE actors SET voice='external:one:reader' WHERE book=?", (book,))
        con.execute(
            "UPDATE actors SET voice='external:other:reader' WHERE book=? AND name='Bo'", (book,)
        )
        editing.save_word(
            con,
            book,
            editing.Word(word="Château", fallback="Sha toh 🏰", scope="line", line=second["id"]),
        )
    payload = dict(kind="scene", book=book, line=first["id"], limit=2)
    spoken = first["text"] + "Next stop, Sha toh 🏰."
    expected = dict(chars=len(spoken), bytes=len(spoken.encode()))
    plan = client.post("/api/usage", json=payload).json()
    assert plan == dict(ids=["one"], chars=len(spoken), lines=2, byProvider={"one": expected})
    full = client.post("/api/usage", json=dict(kind="export", book=book, formats=["m4b"])).json()
    assert full["byProvider"]["one"] == expected
    assert full["byProvider"]["other"]["chars"] == len(third["text"])
    preview = dict(
        kind="preview",
        book=book,
        actor="Ada",
        voice="external:one:reader",
        text=second["text"],
        line=second["id"],
    )
    saved = client.post("/api/usage", json=preview).json()
    assert saved["byProvider"]["one"]["chars"] == len("Next stop, Sha toh 🏰.")
    draft = client.post("/api/usage", json=preview | dict(word="Château", fallback="Castle")).json()
    assert draft["byProvider"]["one"]["bytes"] == len("Next stop, Castle.")
    assert client.post("/api/usage", json=payload | dict(limit=4)).status_code == 400
    monkeypatch.setattr(audio, "speak", lambda *args, **kw: pytest.fail("Unapproved recording"))
    with pytest.raises(ValueError, match="Confirm"):
        work.perform(backend.Action(**payload), work.Job())


def test_pronunciation_comparison_needs_single_scoped_approval_and_leaves_book_untouched(
    client, backend, monkeypatch
):
    book = _book()
    voice = "external:test:one"
    with db.db() as con:
        con.execute("UPDATE actors SET voice=? WHERE book=?", (voice, book))
        editing.save_word(con, book, editing.Word(word="Château", fallback="Old rule"))
    original = db.project(book)
    monkeypatch.setattr(audio, "catalog", lambda: [dict(id=voice, available=True)])
    samples = []

    def preview(info, voice, passage, confirmed, speaker, **kwargs):
        assert info["words"] == [] and confirmed == ["test"]
        samples.append(passage)
        return dict(audio="a" * 64 + ".wav")

    monkeypatch.setattr(audio, "preview", preview)
    headers = {"x-assistant-key": backend.ASSISTANT_TOKEN, "x-folio-client": "b" * 32}

    def chat(tool, **kwargs):
        return client.post("/api/assistant/" + tool, json=kwargs, headers=headers)

    args = dict(book=book, word="Château", spellings=["Sha toh", "Chat oh"], text="A Château!")
    cmd = "preview_pronunciations"
    assert chat(cmd, **(args | dict(text="No match"))).status_code == 400
    assert chat(cmd, **(args | dict(spellings=["same", " same"]))).status_code == 400
    result = chat(cmd, **args).json()
    assert result["needs_approval"] and not samples
    assert "Château" not in str(result) and "Sha toh" not in str(result)
    expected = ["A Sha toh!", "A Chat oh!"]
    size = len("".join(expected))
    assert client.get("/api/status").json()["approval"]["byProvider"] == {
        "test": dict(chars=size, bytes=size)
    }
    assert client.post("/api/approval", json=dict(id=result["job_id"], allow=True)).is_success
    clips = chat("job_status", job_id=result["job_id"], wait_seconds=2).json()["clips"]
    assert [clip["spoken_as"] for clip in clips] == args["spellings"]
    assert samples == expected and original == db.project(book)
