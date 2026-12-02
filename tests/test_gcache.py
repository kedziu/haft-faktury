import json
import threading
import time

import pytest

from app.services import google


@pytest.fixture
def gc(monkeypatch, tmp_path):
    monkeypatch.setattr(google, "CACHE_FILE", tmp_path / "gcache.json")
    monkeypatch.setattr(google, "_cmem", {})
    monkeypatch.setattr(google, "_busy", set())
    monkeypatch.setattr(google, "_last_save", 0.0)
    calls = []
    data = {"v": [["a"]]}

    def fake(args):
        calls.append(list(args))
        return data["v"]
    monkeypatch.setattr(google, "_fetch", fake)
    return calls, data


def _wait(cond, t=2.0):
    end = time.time() + t
    while time.time() < end and not cond():
        time.sleep(0.01)


def test_second_read_within_minute_uses_cache(gc):
    calls, _ = gc
    assert google.sheet_values("S", "Tab!A1:B2") == [["a"]]
    assert google.sheet_values("S", "Tab!A1:B2") == [["a"]]
    assert len(calls) == 1


def test_stale_is_served_at_once_and_refreshed_in_background(gc):
    calls, data = gc
    google.sheet_values("S", "Tab!A1:B2")
    for e in google._cmem.values():
        e["t"] -= 120                                   # starsze niż FRESH_S
    data["v"] = [["nowe"]]
    assert google.sheet_values("S", "Tab!A1:B2") == [["a"]]      # od razu stare
    _wait(lambda: google.sheet_values("S", "Tab!A1:B2") == [["nowe"]])
    assert google.sheet_values("S", "Tab!A1:B2") == [["nowe"]]   # kolejny widok już nowe


def test_fresh_bypasses_cache(gc):
    calls, data = gc
    google.sheet_values("S", "Tab!A1:B2")
    data["v"] = [["x"]]
    with google.fresh():
        assert google.sheet_values("S", "Tab!A1:B2") == [["x"]]
    assert len(calls) == 2


def test_cache_persists_and_loads(gc, monkeypatch):
    google.sheet_values("S", "Tab!A1:B2")
    google._save_cache(True)
    saved = json.loads(google.CACHE_FILE.read_text(encoding="utf-8"))
    assert len(saved) == 1
    monkeypatch.setattr(google, "_cmem", {})
    google._load_cache()
    assert list(google._cmem.values())[0]["v"] == [["a"]]


def test_refresh_sheet_rereads_only_that_sheet(gc):
    calls, data = gc
    google.sheet_values("S", "Tab!A1:B2")
    google.sheet_values("OTHER", "Tab!A1:B2")
    data["v"] = [["po zapisie"]]
    google.refresh_sheet("S")
    assert google.sheet_values("S", "Tab!A1:B2") == [["po zapisie"]]
    assert google.sheet_values("OTHER", "Tab!A1:B2") == [["a"]]


def test_failed_background_refresh_keeps_old_value(gc, monkeypatch):
    google.sheet_values("S", "Tab!A1:B2")
    for e in google._cmem.values():
        e["t"] -= 120
    monkeypatch.setattr(google, "_fetch", lambda a: (_ for _ in ()).throw(google.GoogleError("500")))
    assert google.sheet_values("S", "Tab!A1:B2") == [["a"]]
    _wait(lambda: not google._busy)
    assert google.sheet_values("S", "Tab!A1:B2") == [["a"]]
