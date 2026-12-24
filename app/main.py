from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import __version__
from .auth import LoginRequired, check_credentials, login_redirect
from .config import settings
from .routers import android, contractors, dashboard, dodaj, dom, overview, gielda, invoices, osobiste, purchases, samolot, taxes, wskazniki, settings as settings_router
from .routers.common import redirect
from .templating import templates

@asynccontextmanager
async def lifespan(_app):
    from .services import ksef_sync
    from .services import google
    google.warm()  # tło: odśwież cache arkuszy z dysku (strony działają od razu)
    from .services import wskazniki as wsk
    wsk.start_worker()  # tło: dane do Giełda › Wskaźniki (FRED/Yahoo), tylko gdy jest klucz FRED
    from .services import health_sync
    health_sync.start_worker()  # tło: dane z zegarka (Health Sync na Dysku) → BIO i Treningi, tylko gdy jest token Google
    ksef_sync.start_worker()  # tło: ponawianie i rozliczanie kolejki KSeF (tylko gdy jest token)
    yield
    ksef_sync.stop_worker()
    wsk.stop_worker()
    health_sync.stop_worker()


app = FastAPI(title="Faktury — Haft", version=__version__, docs_url=None, redoc_url=None, lifespan=lifespan)
app.add_middleware(SessionMiddleware, secret_key=settings.secret_key, same_site="lax",
                   https_only=settings.session_https_only, max_age=60 * 60 * 24 * 14)
app.add_exception_handler(LoginRequired, login_redirect)
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")


def _safe_next(url: str | None) -> str:
    return url if url and url.startswith("/") and not url.startswith("//") else "/pulpit"


@app.get("/login")
def login_form(request: Request, next: str = "/pulpit"):
    return templates.TemplateResponse(request, "login.html", {"next": _safe_next(next), "error": None,
                                                              "configured": bool(settings.admin_password_hash)})


@app.post("/login")
def login(request: Request, username: str = Form(...), password: str = Form(...), next: str = Form("/pulpit")):
    if check_credentials(username, password):
        request.session.clear()
        request.session["user"] = username
        return redirect(_safe_next(next))
    return templates.TemplateResponse(request, "login.html", {
        "next": _safe_next(next), "error": "Niepoprawny login lub hasło.",
        "configured": bool(settings.admin_password_hash)}, status_code=401)


@app.post("/logout")
def logout(request: Request):
    request.session.clear()
    return redirect("/login")


@app.get("/health")
def health():
    return {"status": "ok", "version": __version__}


app.include_router(dashboard.router)
app.include_router(invoices.router)
app.include_router(contractors.router)
app.include_router(purchases.router)
app.include_router(taxes.router)
app.include_router(wskazniki.router)
app.include_router(osobiste.router)
app.include_router(dom.router)
app.include_router(dodaj.router)
app.include_router(overview.router)
app.include_router(samolot.router)
app.include_router(gielda.router)
app.include_router(settings_router.router)
app.include_router(android.router)
