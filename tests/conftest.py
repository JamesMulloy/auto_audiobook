"""Desktop API tests use an isolated library and job manager."""

import pytest
from fastapi.testclient import TestClient

from studio import audio, db, work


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
