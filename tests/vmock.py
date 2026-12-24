"""Wirtualne Google (arkusze + Dysk) ze wspólnej atrapy tests/fixtures/vault-mock/vault.json.

Ta sama atrapa jest w repo google-vault (tests/fixtures/vault-mock) i tam czyta ją tests/vmock.js — obie aplikacje
pracują na identycznych danych. Podmieniamy funkcje `app.services.google` (jedyne miejsce, przez które kontener
rozmawia z Google), więc nic nie wychodzi do sieci. Arkusze mają polskie ustawienia: przecinek jako separator
argumentów formuły daje #ERROR! (jak w prawdziwym vault).
"""
from __future__ import annotations

import contextlib
import copy
import datetime as dt
import json
import re
from pathlib import Path

FIX = Path(__file__).resolve().parent / "fixtures" / "vault-mock"
EPOCH = dt.date(1899, 12, 30)
FOLDER_MIME = "application/vnd.google-apps.folder"


def load() -> dict:
    return json.loads((FIX / "vault.json").read_text(encoding="utf-8"))


def scenarios() -> dict:
    return json.loads((FIX / "scenariusze.json").read_text(encoding="utf-8"))


def serial(iso: str) -> int:
    return (dt.date.fromisoformat(iso) - EPOCH).days


def iso_of(n) -> str:
    return (EPOCH + dt.timedelta(days=round(n))).isoformat()


def _hm(mins: int) -> str:
    return f"{mins // 60}:{mins % 60:02d}"


def _hh(mins: int) -> str:
    return f"{mins // 60:02d}:{mins % 60:02d}"


def _pl_num(x) -> str:
    if float(x) == int(x):
        return str(int(x))
    return repr(round(float(x), 10)).replace(".", ",")


def col_num(s: str) -> int:
    n = 0
    for ch in s:
        n = n * 26 + ord(ch) - 64
    return n


def col_letter(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def cell_from(x) -> dict:
    """{k: text|num|date|time|formula, v, f, d} — data/godzina jako numer seryjny / ułamek doby (jak w Sheets)."""
    if x is None or x == "":
        return {"k": "text", "v": ""}
    if isinstance(x, bool):
        return {"k": "text", "v": x}
    if isinstance(x, (int, float)):
        return {"k": "num", "v": x}
    if isinstance(x, str):
        return {"k": "text", "v": x}
    if "date" in x:
        return {"k": "date", "v": serial(x["date"])}
    if "time" in x:
        h, m = map(int, x["time"].split(":"))
        return {"k": "time", "v": (h * 60 + m) / 1440}
    if "f" in x:
        return {"k": "formula", "f": x["f"], "v": x.get("v"), "d": x.get("d")}
    return {"k": "num" if isinstance(x.get("v"), (int, float)) else "text", "v": x.get("v"), "d": x.get("d")}


class Tab:
    def __init__(self, name: str, gid: int, rows: list, fmt: dict):
        self.name, self.gid, self.rows, self.fmt = name, gid, [[cell_from(c) for c in r] for r in rows], fmt or {}

    def at(self, r: int, c: int) -> dict:
        row = self.rows[r - 1] if 0 < r <= len(self.rows) else []
        return row[c - 1] if 0 < c <= len(row) else {"k": "text", "v": ""}

    def put(self, r: int, c: int, cell: dict) -> None:
        while len(self.rows) < r:
            self.rows.append([])
        row = self.rows[r - 1]
        while len(row) < c:
            row.append({"k": "text", "v": ""})
        row[c - 1] = cell

    def col_fmt(self, c: int):
        return self.fmt.get(col_letter(c))


class Book:
    def __init__(self, sid: str, d: dict):
        self.id, self.name = sid, d["name"]
        self.tabs = {n: Tab(n, i + 1, rows, (d.get("formats") or {}).get(n)) for i, (n, rows) in enumerate(d["tabs"].items())}


_RANGE = re.compile(r"^(?:'?(?P<tab>[^'!]+)'?!)?(?P<c1>[A-Z]+)(?P<r1>\d*)(?::(?P<c2>[A-Z]+)(?P<r2>\d*))?$")


class VirtualGoogle:
    """Podmienia `app.services.google` na atrapę z vault.json (monkeypatch)."""

    def __init__(self):
        self.fx = load()
        self.today = self.fx["today"]
        self.today_serial = serial(self.today)
        self.books = {sid: Book(sid, b) for sid, b in self.fx["spreadsheets"].items()}
        self.nodes: dict[str, dict] = {}
        self.created: list[str] = []
        self.trashed: list[str] = []
        self._seq = 0
        now = dt.datetime.now(dt.timezone.utc)
        for f in self.fx["drive"]["folders"]:
            self.nodes[f["id"]] = {"id": f["id"], "name": f["name"], "parent": f["parent"], "mimeType": FOLDER_MIME}
        for f in self.fx["drive"]["files"]:
            self._seq += 1
            fid = f"file{self._seq}"
            text = f.get("text")
            data = (text if isinstance(text, str) else json.dumps(text, ensure_ascii=False, indent=1)) if text is not None else "%" + f.get("bytes", "bin")
            age = f.get("ageMin", 60)
            self.nodes[fid] = {"id": fid, "name": f["name"], "parent": f["parent"], "mimeType": _mime(f["name"]),
                               "data": data.encode("utf-8"), "modifiedTime": (now - dt.timedelta(minutes=age)).isoformat().replace("+00:00", "Z")}

    # ───────── instalacja ─────────
    def install(self, mp) -> "VirtualGoogle":
        from app.services import google
        for name in ("sheet_values", "sheet_links", "sheet_update", "sheet_insert_row", "sheet_insert_col", "sheet_gid", "sheet_copy_formulas",
                     "sheet_titles", "drive_list", "drive_folder", "drive_upload", "drive_trash", "drive_update", "drive_newest",
                     "drive_text", "drive_bytes", "drive_children", "drive_move"):
            mp.setattr(google, name, getattr(self, name))
        mp.setattr(google, "refresh_sheet", lambda sid: None)
        mp.setattr(google, "fresh", lambda flag=True: contextlib.nullcontext())
        return self

    # ───────── formuły ─────────
    def _ref(self, book: Book, t: Tab, a1: str, depth: int):
        m = re.match(r"^([A-Z]+)(\d+)$", a1.upper())
        return self._value(book, t, int(m.group(2)), col_num(m.group(1)), depth + 1)

    def _eval(self, book: Book, t: Tab, f: str, depth: int = 0):
        if depth > 30:
            return "#REF!"
        s = f.lstrip("=").strip()
        if re.search(r"HYPERLINK\(", s, re.I):
            if re.search(r'"\s*,\s*"', s):
                return "#ERROR!"
            return " | ".join(re.findall(r'HYPERLINK\(\s*"[^"]*"\s*;\s*"([^"]*)"\s*\)', s, re.I))
        m = re.match(r'^IF\(([A-Z]+\d+)=""\s*([;,])\s*""\s*[;,]\s*(.+)\)$', s, re.I)
        if m:
            if m.group(2) == ",":
                return "#ERROR!"
            x = self._ref(book, t, m.group(1), depth)
            if x in ("", None):
                return ""
            s = m.group(3)
        m = re.match(r"^VLOOKUP\(([A-Z]+\d+);(\w+)!([A-Z]+):[A-Z]+;(\d+);0\)$", s, re.I)
        if m:
            key = str(self._ref(book, t, m.group(1), depth) or "").strip()
            lt, kc = book.tabs.get(m.group(2)), col_num(m.group(3).upper())
            for r in (lt.rows if lt and key else []):
                if kc <= len(r) and str(r[kc - 1].get("v") or "").strip() == key:
                    i = kc - 1 + int(m.group(4)) - 1
                    return r[i].get("v") if i < len(r) else ""
            return "#N/A"
        if re.search(r"[;,]", s) or re.search(r"[A-Z]+\(", re.sub(r"TODAY\(\)", "", s, flags=re.I), re.I):
            return "#N/A"
        acc, op = 0.0, "+"
        for tk in re.findall(r"TODAY\(\)|[A-Z]+\d+|\d+(?:\.\d+)?|[+-]", s, re.I):
            if tk in "+-":
                op = tk
                continue
            if tk.upper().startswith("TODAY"):
                val = self.today_serial
            elif tk[0].isdigit():
                val = float(tk)
            else:
                v = self._ref(book, t, tk, depth)
                val = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0
            acc = acc + val if op == "+" else acc - val
        acc = round(acc, 9)
        return int(acc) if acc == int(acc) else acc

    def _value(self, book: Book, t: Tab, r: int, c: int, depth: int = 0):
        cell = t.at(r, c)
        if cell["k"] == "formula":
            if cell.get("v") is not None and cell.get("d") is not None:
                return cell["v"]
            return self._eval(book, t, cell["f"], depth)
        return cell["v"]

    def _display(self, book: Book, t: Tab, r: int, c: int) -> str:
        cell, fm = t.at(r, c), t.col_fmt(c)
        if cell.get("d") is not None:
            return cell["d"]
        v = self._eval(book, t, cell["f"]) if cell["k"] == "formula" else cell["v"]
        if v in ("", None):
            return ""
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return str(v)
        if cell["k"] == "date" or (fm == "date" and cell["k"] != "text"):
            return iso_of(v)
        mins = round(v * 1440)
        if cell["k"] == "time" or fm in ("time", "duration"):
            return _hm(mins) if fm == "duration" else _hh(mins)
        return _pl_num(v)

    def _raw(self, book: Book, t: Tab, r: int, c: int):
        v = self._value(book, t, r, c)
        if isinstance(v, float) and v == int(v) and t.at(r, c)["k"] in ("num", "date"):
            return int(v)
        return v

    # ───────── zakresy ─────────
    def _rng(self, sid: str, rng: str):
        book = self.books[sid]
        tab, _, a = rng.rpartition("!")
        tab = tab.strip("'")
        t = book.tabs.get(tab)
        if t is None:
            from app.services.google import GoogleError
            raise GoogleError(f"Google API 400: Unable to parse range: {rng}")
        m = _RANGE.match(a)
        c1, r1 = col_num(m.group("c1")), int(m.group("r1") or 1)
        c2 = col_num(m.group("c2")) if m.group("c2") else c1
        r2 = int(m.group("r2")) if m.group("r2") else (r1 if not m.group("c2") and m.group("r1") else 10 ** 6)
        return book, t, r1, c1, r2, c2

    def _grid(self, sid: str, rng: str, fn) -> list[list]:
        """Jak Sheets API: bez pustych wierszy i komórek na końcu."""
        book, t, r1, c1, r2, c2 = self._rng(sid, rng)
        out = []
        for r in range(r1, min(r2, len(t.rows)) + 1):
            row = [fn(book, t, r, c) for c in range(c1, min(c2, max(len(t.rows[r - 1]), c1)) + 1)]
            while row and row[-1] in ("", None):
                row.pop()
            out.append(row)
        while out and not out[-1]:
            out.pop()
        return out

    def sheet_values(self, sid: str, rng: str, formatted: bool = True) -> list[list]:
        return self._grid(sid, rng, self._display if formatted else self._raw)

    def sheet_links(self, sid: str, rng: str) -> list[list]:
        return self._grid(sid, rng, lambda b, t, r, c: t.at(r, c)["f"] if t.at(r, c)["k"] == "formula" else self._raw(b, t, r, c))

    def sheet_titles(self, sid: str) -> list[str]:
        return list(self.books[sid].tabs)

    def sheet_gid(self, sid: str, title: str) -> int:
        return self.books[sid].tabs[title].gid

    def _tab_by_gid(self, sid: str, gid: int) -> Tab:
        return next(t for t in self.books[sid].tabs.values() if t.gid == gid)

    def sheet_insert_row(self, sid: str, gid: int, index0: int) -> None:
        t = self._tab_by_gid(sid, gid)
        t.rows.insert(index0, [])
        for row in t.rows:   # odwołania w formułach przesuwają się jak w Sheets
            for cell in row:
                if cell["k"] == "formula":
                    cell["f"] = re.sub(r"\b([A-Z]{1,2})(\d+)\b", lambda m: m.group(1) + str(int(m.group(2)) + 1) if int(m.group(2)) > index0 else m.group(0), cell["f"])

    def sheet_insert_col(self, sid: str, gid: int, index0: int, inherit_before: bool = True) -> None:
        for row in self._tab_by_gid(sid, gid).rows:
            if len(row) > index0:
                row.insert(index0, {"k": "text", "v": ""})

    def sheet_copy_formulas(self, sid: str, gid: int, src_row: int, dst_row: int, col1: int, col2: int, paste: str = "PASTE_FORMULA") -> None:
        if paste == "PASTE_FORMAT":
            return   # format: bez skutków w atrapie
        t = self._tab_by_gid(sid, gid)
        for c in range(col1, col2 + 1):
            src = t.at(src_row, c)
            if src["k"] == "formula":
                f = re.sub(r"\b([A-Z]{1,2})(\d+)\b", lambda m: m.group(1) + str(int(m.group(2)) + dst_row - src_row), src["f"])
                t.put(dst_row, c, {"k": "formula", "f": f})

    @staticmethod
    def _as_cell(x, raw: bool) -> dict:
        if x is None or x == "":
            return {"k": "text", "v": ""}
        if isinstance(x, bool):
            return {"k": "text", "v": "TRUE" if x else "FALSE"}
        if isinstance(x, (int, float)):
            return {"k": "num", "v": x}
        s = str(x)
        if raw:
            return {"k": "text", "v": s}
        if s.startswith("="):
            return {"k": "formula", "f": s}
        if s.startswith("'"):
            return {"k": "text", "v": s[1:]}
        if re.match(r"^\d{4}-\d{2}-\d{2}$", s):
            return {"k": "date", "v": serial(s)}   # USER_ENTERED: tekst daty → data
        if re.match(r"^-?\d+([.,]\d+)?$", s) and not re.match(r"^-?0\d", s):
            return {"k": "num", "v": float(s.replace(",", "."))}
        return {"k": "text", "v": s}

    def sheet_update(self, sid: str, rng: str, values: list[list], raw: bool = True) -> None:
        book, t, r1, c1, _, _ = self._rng(sid, rng)
        for i, row in enumerate(values):
            for j, x in enumerate(row):
                t.put(r1 + i, c1 + j, self._as_cell(x, raw))

    # ───────── Dysk ─────────
    def _kids(self, parent: str) -> list[dict]:
        return [n for n in self.nodes.values() if n["parent"] == parent and not n.get("trashed")]

    def _meta(self, n: dict) -> dict:
        return {k: n[k] for k in ("id", "name", "mimeType", "modifiedTime") if k in n}

    def path_of(self, fid: str) -> str:
        p, n = [], self.nodes.get(fid)
        while n:
            p.insert(0, n["name"])
            n = self.nodes.get(n["parent"])
        return "/".join(p)

    def drive_list(self, name: str, parent: str) -> list[dict]:
        return [self._meta(n) for n in self._kids(parent) if n["name"] == name]

    def drive_folder(self, name: str, parent: str) -> str:
        for n in self._kids(parent):
            if n["name"] == name and n["mimeType"] == FOLDER_MIME:
                return n["id"]
        self._seq += 1
        fid = f"dir{self._seq}"
        self.nodes[fid] = {"id": fid, "name": name, "parent": parent, "mimeType": FOLDER_MIME}
        return fid

    def drive_upload(self, name: str, data: bytes, mime: str, parent: str) -> dict:
        self._seq += 1
        fid = f"new{self._seq}"
        self.nodes[fid] = {"id": fid, "name": name, "parent": parent, "mimeType": mime, "data": data,
                           "modifiedTime": dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")}
        self.created.append(self.path_of(fid))
        return {"id": fid, "name": name}

    def drive_trash(self, fid: str) -> None:
        self.nodes[fid]["trashed"] = True
        self.trashed.append(self.nodes[fid]["name"])

    def drive_update(self, fid: str, data: bytes, mime: str) -> dict:
        self.nodes[fid]["data"] = data
        return {"id": fid}

    def drive_newest(self, prefix: str, parent: str, limit: int = 1):
        files = sorted((self._meta(n) for n in self._kids(parent) if n["mimeType"] != FOLDER_MIME and n["name"].startswith(prefix)),
                       key=lambda f: f.get("modifiedTime", ""), reverse=True)
        return (files[0] if files else None) if limit == 1 else files[:limit]

    def drive_text(self, fid: str, mime: str = "") -> str:
        return self.nodes[fid]["data"].decode("utf-8")

    def drive_bytes(self, fid: str) -> bytes:
        return self.nodes[fid]["data"]

    def drive_children(self, parent: str) -> list[dict]:
        return [self._meta(n) for n in self._kids(parent)]

    def drive_move(self, fid: str, add: str, remove: str) -> None:
        assert self.nodes[fid]["parent"] == remove, "plik nie jest w folderze, z którego go przenosimy"
        self.nodes[fid]["parent"] = add

    # ───────── pomocnicze dla testów ─────────
    def book(self, name: str) -> Book:
        return next(b for b in self.books.values() if b.name == name)

    def display_row(self, book_name: str, tab: str, row: int, header_row: int = 1) -> dict:
        b = self.book(book_name)
        t = b.tabs[tab]
        out = {}
        width = max(len(t.rows[header_row - 1]), len(t.rows[row - 1]) if row <= len(t.rows) else 0)
        for c in range(1, width + 1):
            h = str(self._display(b, t, header_row, c) or "").strip() or f"#{c}"
            out[h] = self._display(b, t, row, c)
        return out

    def formula(self, book_name: str, tab: str, row: int, col: int) -> str:
        cell = self.book(book_name).tabs[tab].at(row, col)
        return cell["f"] if cell["k"] == "formula" else ""

    def file(self, name: str) -> dict | None:
        n = next((n for n in self.nodes.values() if n["name"] == name and not n.get("trashed")), None)
        return {"id": n["id"], "path": self.path_of(n["id"]), "data": n.get("data")} if n else None


def _mime(name: str) -> str:
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return {"json": "application/json", "pdf": "application/pdf", "jpg": "image/jpeg", "png": "image/png", "md": "text/markdown"}.get(ext, "application/octet-stream")


def fresh_copy(obj):
    return copy.deepcopy(obj)
