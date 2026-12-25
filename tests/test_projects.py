"""Durability, selective invalidation and editorial safety across book operations."""

import io
import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from studio import audio, db, editing, engines, providers, work
from studio.pronunciation import Lexicon


@pytest.fixture()
def backend(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTOBOOK_HOME", str(tmp_path))
    roots = dict(
        ROOT=tmp_path,
        MEDIA=tmp_path / "media",
        ORIGINALS=tmp_path / "originals",
        EXPORTS=tmp_path / "exports",
    )
    for name, path in roots.items():
        for module in (db, work, audio):
            if hasattr(module, name):
                monkeypatch.setattr(module, name, path)
    from studio import api

    for name, path in roots.items():
        if hasattr(api, name):
            monkeypatch.setattr(api, name, path)
    db.init()
    monkeypatch.setattr(api, "job", work.Job())
    return api


@pytest.fixture()
def client(backend):
    with TestClient(backend.app, headers={"x-studio-key": backend.TOKEN}) as test:
        yield test


def book(series="The sea"):
    return db.save_book(
        {
            "title": "A trip to the coast",
            "chapters": [
                {
                    "title": "Harbor",
                    "source": "Original text",
                    "segments": [
                        dict(text="Tess waited on the dock.", speaker="Narrator"),
                        dict(text="The promised tide has come.", speaker="Tess", kind="dialogue"),
                        dict(text="Tess looked up.", speaker="Narrator"),
                    ],
                }
            ],
        },
        series=series,
    )


def lines(bid):
    with db.db() as con:
        return db.select_lines(con, bid)["items"]


def wait(client):
    for _ in range(200):
        status = client.get("/api/status").json()
        if status["state"] not in ("running", "stopping"):
            assert status["state"] == "done", status
            return status
        time.sleep(0.02)
    pytest.fail("Task did not finish")


def test_anonymous_clients_and_bad_hosts_have_no_access(client):
    assert client.get("/api/setup", headers={"x-studio-key": ""}).status_code == 403
    assert client.get("/api/library", headers={"host": "example.invalid"}).status_code == 400
    assert client.get("/media/1234567890123456.wav").status_code == 403
    assert client.get("/api/library").json() == []


def test_input_and_archive(client):
    data = b"Chapter One\n\nThe winds are blowing.\n\nChapter Two\n\nA new beginning."
    assert client.post("/api/import", files={"file": ("sample.txt", data)}).is_success
    bid = wait(client)["book"]
    project = db.project(bid)
    assert project["title"] == "sample"
    assert len(project["chapters"]) == 2
    assert (db.ORIGINALS / (bid + ".txt")).read_bytes() == data
    assert client.post("/api/books/" + bid + "/archive?archived=true").is_success
    assert not db.library()
    assert db.library(True)[0]["total"] == 4
    assert client.post("/api/books/" + bid + "/archive?archived=false").is_success
    assert db.library()[0]["id"] == bid


def test_nonspeech_export_does_not_generate(client, monkeypatch):
    monkeypatch.setattr(audio, "render", lambda *_: pytest.fail("unexpected speech"))
    bid = book()
    for _ in range(2):
        client.post("/api/run", json={"kind": "export", "book": bid, "formats": ["json", "csv"]})
        wait(client)
    paths = [Path(e["path"]) for e in db.project(bid)["exports"]]
    assert len(set(paths)) == len(paths) == 2
    script = json.loads((paths[0] / "Script/Dialogue.json").read_text(encoding="utf-8"))
    assert script["chapters"][0]["segments"][1]["speaker"] == "Tess"
    assert len(script["characters"]) == 2


def test_selective_changes_keep_approved_performances(backend):
    bid = book()
    with db.db() as con:
        con.execute("UPDATE lines SET audio='old.wav', seconds=5, locked=(idx=1)")
    a, b, c = lines(bid)
    editing.edit(b["id"], editing.LineEdit(pause=900))
    assert lines(bid)[1]["audio"] == "old.wav"
    with pytest.raises(ValueError):
        editing.edit(a["id"], editing.LineEdit(text="Correction"))
    assert editing.recast(bid, ["mesmer:heart"], True) == 1
    assert [v["audio"] for v in lines(bid)] == ["old.wav", "", "old.wav"]
    with db.db() as con:
        editing.save_word(con, bid, editing.Word(word="Tess", fallback="Tehss"))
    assert [v["audio"] for v in lines(bid)] == ["old.wav", "", ""]
    assert lines(bid)[2]["text"] == c["text"]


def test_clip_lookup_priorities_and_word_boundaries():
    words = [
        dict(word="Tide", ipa="taɪd", fallback="Tyde", line="example"),
        dict(word="tide", ipa="", fallback="tied", actor="Nell"),
        dict(word="TIDE", ipa="", fallback="normal"),
        dict(word="High tide", ipa="", fallback="High tyde"),
    ]
    lex = Lexicon(words)
    l1 = dict(text="High tide, TIDE and riptide.", id="example", speaker="Nell")
    assert lex.apply(l1, True) == ("High tyde, TIDE and riptide.", {"TIDE": "taɪd"})
    assert lex.apply(l1, False) == ("High tyde, Tyde and riptide.", {})
    assert lex.apply(dict(text="Tide", speaker="Nell"), True)[0] == "tied"
    assert lex.apply(dict(text="Tide"), False)[0] == "normal"


def test_bulk_dictionary_is_atomic(client):
    bid = book()
    url = f"/api/books/{bid}/dictionary"
    bad = io.BytesIO(b"word,ipa,fallback\nTess,,Tess\nWind,,\n")
    assert client.post(url, files={"file": ("test.csv", bad)}).status_code == 400
    assert db.project(bid)["words"] == []
    assert client.post(url, files={"file": ("test.txt", b"Tess\t\tTehss\nwind\twind\n")}).json() == 2
    assert len(db.project(bid)["words"]) == 2


def test_stop_resume_and_audit(backend, monkeypatch):
    bid = book()
    original = lines(bid)
    attempts = []

    def perform(voice, text, *a, **kwargs):
        attempts.append(text)
        key = db.uid() + ".wav"
        (db.MEDIA / key).touch()
        return key, 1.4

    monkeypatch.setattr(audio, "speak", perform)
    job = work.Job()
    job.data.update(seconds=0, done=0)

    def stop_after_one(seconds):
        job.stop.set()

    job.completed = stop_after_one
    with pytest.raises(InterruptedError):
        work.perform(backend.Action(kind="record", book=bid), job)
    first = lines(bid)
    assert first[0]["audio"] and not first[1]["audio"]
    job = work.Job()
    job.data.update(seconds=0, done=0)
    work.perform(backend.Action(kind="record", book=bid), job)
    assert attempts == [v["text"] for v in original]
    assert lines(bid)[0]["audio"] == first[0]["audio"]
    checked = []

    def verify(text, path):
        checked.append(text)
        return "Check the words" if "looked" in text else ""

    monkeypatch.setattr(engines, "audit", verify)
    for _ in range(2):
        work.perform(backend.Action(kind="audit", book=bid), job)
    assert checked == attempts
    assert lines(bid)[2]["issue"] == "Check the words"


def test_roles_in_series_and_split_safeguards(backend):
    bid = book()
    t = next(a for a in db.project(bid)["actors"] if a["name"] == "Tess")
    editing.cast(
        bid, t["id"], editing.Actor(name="Tess", voice="mesmer:heart", aliases="Theresa", rate=1.1)
    )
    bid2 = book()
    tess = next(a for a in db.project(bid2)["actors"] if a["name"] == "Tess")
    assert (tess["voice"], tess["rate"], tess["aliases"]) == ("mesmer:heart", 1.1, "Theresa")
    first = lines(bid2)[0]
    with pytest.raises(ValueError):
        editing.split(first["id"], 0)
    editing.split(first["id"], 4)
    assert [r["idx"] for r in lines(bid2)] == [1, 2, 3, 4]
    assert " ".join(line["text"] for line in lines(bid2)[:2]) == first["text"]


def test_external_voices_need_confirmation_and_stay_assigned(backend):
    bid = book()
    p = providers.Connection(
        name="Local API",
        kind="speech",
        adapter="openai",
        endpoint="http://localhost:8888/v1",
        model="local",
        voices="A,B",
    )
    pid = providers.save(p)
    editing.recast(bid, ["external:" + pid + ":B"], False)
    data = backend.Action(kind="record", book=bid)
    assert backend.usage(data)["ids"] == [pid]
    with pytest.raises(ValueError, match="Confirm"):
        work.perform(data, work.Job())
    with pytest.raises(ValueError, match="Reassign"):
        providers.save(p.model_copy(update={"voices": "A"}))


def test_usage_counts_unicode_per_connection_and_skips_finished_takes(backend):
    bid = book()
    editing.recast(bid, ["external:reader:one", "external:actor:two"], False)
    a, b, c = lines(bid)
    editing.edit(a["id"], editing.LineEdit(text="Café ☕"))
    editing.edit(b["id"], editing.LineEdit(text="你好🌊"))
    editing.edit(c["id"], editing.LineEdit(text="End."))
    export = backend.Action(kind="export", book=bid, formats=["mp3"])
    assert backend.usage(export) == dict(
        ids=["actor", "reader"],
        lines=3,
        chars=13,
        byProvider={"reader": dict(chars=10, bytes=13), "actor": dict(chars=3, bytes=10)},
    )
    with db.db() as con:
        con.execute("UPDATE lines SET audio='saved.wav' WHERE idx=1")
        con.execute("UPDATE lines SET audio='missing.wav' WHERE idx=2")
        con.execute("UPDATE lines SET kind='silence' WHERE idx=3")
    (db.MEDIA / "saved.wav").touch()
    assert backend.usage(export)["byProvider"] == {"actor": dict(chars=3, bytes=10)}
    assert backend.usage(backend.Action(kind="record", book=bid, limit=1))["byProvider"] == {}
    retake = backend.Action(kind="retake", book=bid, line=a["id"])
    assert backend.usage(retake)["byProvider"] == {"reader": dict(chars=6, bytes=9)}
    script = backend.Action(kind="export", book=bid, formats=["json"])
    assert backend.usage(script)["byProvider"] == {}


def test_busy_job_blocks_writes_and_chooses_export_folder(client, backend, monkeypatch, tmp_path):
    destination = tmp_path / "Music"
    monkeypatch.setattr(backend.app.state, "choose_folder", lambda _: [str(destination)], raising=False)
    assert client.post("/api/destination").json() == str(destination)
    assert db.export_folder() == destination
    backend.job.data.update(state="running")
    assert client.post("/api/import", data={"text": "A new chapter."}).status_code == 409
    assert client.post("/api/stop").json()["state"] == "stopping"


def test_whisper_warning_pauses_export_and_approval_keeps_the_take(backend, monkeypatch):
    bid = book()
    with db.db() as con:
        con.execute("UPDATE lines SET audio='same.wav',seconds=4")
    (db.MEDIA / "same.wav").touch()
    monkeypatch.setattr(
        engines, "audit", lambda text, path: "Listen again" if text.startswith("The") else ""
    )
    monkeypatch.setattr(work, "publish", lambda *args: dict(export="ok"))
    data = backend.Action(kind="export", book=bid, formats=["m4b"], check_speech=True)
    assert work.perform(data, work.Job())["review"]
    assert work.perform(data, work.Job())["review"]
    line = lines(bid)[1]
    editing.edit(line["id"], editing.LineEdit(approve=True))
    assert work.perform(data, work.Job())["export"] == "ok"
    assert lines(bid)[1]["audio"] == "same.wav"


def test_headings_preserve_display_text_and_add_a_spoken_stop(backend, monkeypatch):
    bid = book()
    original = "Chapter One — A sea of stars"
    line = lines(bid)[0]
    editing.edit(line["id"], editing.LineEdit(kind="heading", text=original))
    editing.recast(bid, ["qwen:ryan"], False)
    inputs = []

    def collect(voice, text, *args, **kwargs):
        inputs.append(text)
        return "example.wav", 1.5

    monkeypatch.setattr(audio, "speak", collect)
    job = work.Job()
    job.data.update(seconds=0, done=0)
    work.perform(backend.Action(kind="record", book=bid, line=line["id"]), job)
    assert inputs == [original + "."]
    assert lines(bid)[0]["text"] == original


def test_solo_is_reversible_and_only_changes_affected_unlocked_takes(client):
    bid = book()
    url = "/api/books/" + bid
    with db.db() as con:
        con.execute("UPDATE lines SET audio='cast.wav', seconds=4, locked=(idx=3)")
        con.execute("UPDATE lines SET speaker='Tess' WHERE idx=3")
    initial = client.get(url).json()
    assert initial["solo"] is False
    assert client.post(url + "/solo", json={"solo": True}).is_success
    assert client.get(url).json()["solo"] is True
    assert client.get("/api/library").json()[0]["solo"] is True
    assert [r["audio"] for r in lines(bid)] == ["cast.wav", "", "cast.wav"]
    with db.db() as con:
        con.execute("UPDATE lines SET audio='solo.wav', seconds=3 WHERE idx=2")
    assert client.post(url + "/solo", json={"solo": True}).is_success
    assert lines(bid)[1]["audio"] == "solo.wav"
    assert client.post(url + "/solo", json={"solo": False}).is_success
    restored = client.get(url).json()
    assert restored["solo"] is False
    assert restored["actors"] == initial["actors"]
    assert [r["audio"] for r in lines(bid)] == ["cast.wav", "", "cast.wav"]
    assert client.post("/api/books/missing/solo", json={"solo": True}).status_code == 400


def test_solo_defaults_to_narrator_settings_but_keeps_character_pronunciations(client, monkeypatch):
    bid = book()
    narrator, tess = db.project(bid)["actors"]
    editing.cast(
        bid,
        narrator["id"],
        editing.Actor(name="Narrator", voice="fish:hollis", direction="Gently", rate=1.1),
    )
    editing.set_solo(bid, True)
    with db.db() as con:
        editing.save_word(
            con, bid, editing.Word(word="tide", fallback="tied", scope="actor", actor="Tess")
        )
    line = lines(bid)[1]
    editing.edit(line["id"], editing.LineEdit(speed=1.2, emotion="hopeful"))
    takes = []

    def record(voice, text, direction, language, speed, *args, **kwargs):
        takes.append((voice, text, direction, speed))
        return "test.wav", 3

    monkeypatch.setattr(audio, "speak", record)
    assert client.post("/api/run", json={"kind": "record", "book": bid}).is_success
    wait(client)
    assert [take[0] for take in takes] == ["fish:hollis"] * 3
    assert takes[1][1:] == ("The promised tied has come.", "Gently, hopeful", 1.32)
    assert client.post("/api/run", json={"kind": "export", "book": bid, "formats": ["json"]}).is_success
    wait(client)
    path = Path(db.project(bid)["exports"][0]["path"])
    script = json.loads((path / "Script/Dialogue.json").read_text(encoding="utf-8"))
    assert script["solo"] is True
    assert script["characters"][1] == tess
    assert script["chapters"][0]["segments"][1]["speaker"] == "Tess"


def test_solo_edits_and_recasting_invalidate_only_active_voice_changes(backend):
    bid = book()
    narrator, tess = db.project(bid)["actors"]
    editing.set_solo(bid, True)
    with db.db() as con:
        con.execute("UPDATE lines SET audio='old.wav', seconds=3, locked=(idx=1)")
    editing.cast(bid, tess["id"], editing.Actor(name="Tess", voice="mesmer:hugh"))
    assert [r["audio"] for r in lines(bid)] == ["old.wav"] * 3
    editing.cast(bid, narrator["id"], editing.Actor(name="Narrator", voice="mesmer:wren"))
    assert [r["audio"] for r in lines(bid)] == ["old.wav", "", ""]
    with db.db() as con:
        con.execute("UPDATE lines SET audio='new.wav' WHERE locked=0")
    editing.recast(bid, ["mesmer:hugh", "mesmer:wren"], False)
    assert db.project(bid)["solo"] is False
    assert [r["audio"] for r in lines(bid)] == ["old.wav", "new.wav", ""]


def test_solo_uses_narrator_for_provider_estimates_and_consent_even_without_narration(backend):
    bid = book()
    editing.recast(bid, ["external:reader:one", "external:actor:two"], False)
    with db.db() as con:
        con.execute("UPDATE lines SET speaker='Tess', locked=(idx=3)")
        con.execute("UPDATE lines SET audio='locked.wav' WHERE locked=1")
    (db.MEDIA / "locked.wav").touch()
    data = backend.Action(kind="record", book=bid, confirmed=["actor"])
    assert backend.usage(data)["ids"] == ["actor"]
    editing.set_solo(bid, True)
    a, b, _ = lines(bid)
    chars = len(a["text"]) + len(b["text"])
    assert backend.usage(data) == dict(
        ids=["reader"], lines=2, chars=chars, byProvider={"reader": dict(chars=chars, bytes=chars)}
    )
    retake = backend.Action(kind="retake", book=bid, line=b["id"])
    assert backend.usage(retake)["ids"] == ["reader"]
    with pytest.raises(ValueError, match="Confirm"):
        work.perform(data, work.Job())
    editing.set_solo(bid, False)
    assert backend.usage(retake)["ids"] == ["actor"]


def test_preferred_narrator_is_installed_local_only_and_respects_series(client, monkeypatch):
    voices = [
        dict(id="fish:hollis", available=True),
        dict(id="breeze:hollis", available=False),
    ]
    monkeypatch.setattr(engines, "catalog", lambda: voices)
    original = book()
    url = "/api/preferred-narrator"
    assert client.get("/api/setup").json()["preferred_narrator"] == ""
    assert client.post(url, json={"voice": "fish:hollis"}).is_success
    for invalid in ("external:reader:remote", "breeze:hollis", "fish:unknown"):
        assert client.post(url, json={"voice": invalid}).status_code == 400
    assert client.get("/api/setup").json()["preferred_narrator"] == "fish:hollis"
    assert db.project(original)["actors"][0]["voice"] == "mesmer:edwin"
    assert db.project(book())["actors"][0]["voice"] == "mesmer:edwin"
    assert db.project(book(series=""))["actors"][0]["voice"] == "fish:hollis"
    voices[0]["available"] = False
    assert db.project(book(series=""))["actors"][0]["voice"] == "mesmer:edwin"
    voices[0]["available"] = True
    assert client.post(url, json={"voice": ""}).is_success
    assert client.get("/api/setup").json()["preferred_narrator"] == ""
    assert db.project(book(series=""))["actors"][0]["voice"] == "mesmer:edwin"
