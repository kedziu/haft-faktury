"""Aplikacja na telefon (repo kedziu/vault-android): najnowszy APK z klonu tego repo.

Telefon pyta o `/android/wersja` i sam proponuje aktualizację; pierwsza instalacja z Firma › Ustawienia.
APK buduje i podpisuje się poza serwerem, tutaj tylko go podajemy (odświeża go `deploy/update-all.sh`).
"""
import json
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from ..auth import require_user
from ..config import settings

router = APIRouter(prefix="/android", dependencies=[Depends(require_user)])


def release() -> dict | None:
    """{versionCode, versionName} najnowszego wydania albo None, gdy na serwerze nie ma APK."""
    d = Path(settings.android_dir)
    try:
        v = json.loads((d / "wersja.json").read_text(encoding="utf-8"))
        return {"versionCode": int(v["versionCode"]), "versionName": str(v["versionName"])} if (d / "vault.apk").is_file() else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


@router.get("/wersja")
def version():
    v = release()
    if not v:
        raise HTTPException(404, "Brak APK na serwerze")
    return v


@router.get("/vault.apk")
def apk():
    v = release()
    if not v:
        raise HTTPException(404, "Brak APK na serwerze")
    return FileResponse(Path(settings.android_dir) / "vault.apk", media_type="application/vnd.android.package-archive",
                        filename=f"vault-{v['versionName']}.apk", headers={"Cache-Control": "no-store"})
