"""Aplikacja na telefon: podawanie APK i wspólna komenda aktualizacji."""
import json
import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "deploy" / "update-all.sh"


@pytest.fixture
def apk_dir(tmp_path, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "android_dir", str(tmp_path / "wydanie"))
    (tmp_path / "wydanie").mkdir()
    return tmp_path / "wydanie"


def _put(d):
    (d / "vault.apk").write_bytes(b"PK-apk")
    (d / "wersja.json").write_text(json.dumps({"versionCode": 3, "versionName": "0.3"}))


def test_login_required(client, apk_dir):
    _put(apk_dir)
    for path in ("/android/wersja", "/android/vault.apk"):
        assert client.get(path, follow_redirects=False).status_code == 303


def test_missing_apk(logged_in, apk_dir):
    assert logged_in.get("/android/wersja").status_code == 404
    assert logged_in.get("/android/vault.apk").status_code == 404
    assert "Aplikacja na telefon" not in logged_in.get("/settings").text


def test_serves_release(logged_in, apk_dir):
    _put(apk_dir)
    assert logged_in.get("/android/wersja").json() == {"versionCode": 3, "versionName": "0.3"}
    r = logged_in.get("/android/vault.apk")
    assert r.content == b"PK-apk" and r.headers["content-type"] == "application/vnd.android.package-archive"
    assert "Pobierz 0.3" in logged_in.get("/settings").text


def _run(tmp_path, npm_ok=True):
    """Prawdziwe repozytoria git, atrapy npm i install.sh."""
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    log, bin_ = tmp_path / "log", tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "npm").write_text(f'#!/bin/sh\necho "npm $*" >> {log}\nexit {0 if npm_ok else 1}\n')
    (bin_ / "npm").chmod(0o755)
    env["PATH"] = f"{bin_}:{env['PATH']}"
    files = {"google": {"a": "1"}, "android": {"wydanie/wersja.json": '{"versionCode": 2}'},
             "invoice": {"deploy/install.sh": f'echo "install" >> {log}\n'}}
    for name, content in files.items():
        src = tmp_path / f"src-{name}"
        subprocess.run(["git", "init", "-q", "-b", "main", src], check=True, env=env)
        for p, text in content.items():
            (src / p).parent.mkdir(parents=True, exist_ok=True)
            (src / p).write_text(text)
        subprocess.run(["git", "-C", src, "add", "-A"], check=True, env=env)
        subprocess.run(["git", "-C", src, "commit", "-qm", "x", "--no-gpg-sign"], check=True, env=env)
        subprocess.run(["git", "clone", "-q", src, tmp_path / name], check=True, env=env)
        env[f"VAULT_{name.upper()}_DIR"] = str(tmp_path / name)
    r = subprocess.run(["bash", SCRIPT], env=env, capture_output=True, text=True)
    return r, log.read_text()


def test_update_all(tmp_path):
    r, log = _run(tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "npm run deploy" in log and "install" in log.splitlines()
    assert r.stdout.count("OK    ") == 3


def test_one_failure_does_not_stop_others(tmp_path):
    r, log = _run(tmp_path, npm_ok=False)
    assert r.returncode == 1 and "BŁĄD  Apps Script" in r.stdout
    assert "OK    Telefon (APK)" in r.stdout and "OK    Kontener" in r.stdout and "install" in log.splitlines()
