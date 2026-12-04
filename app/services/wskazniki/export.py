"""Pliki .md dla asystenta AI (Gemini, Grok): dane wskaźników (odświeżane), wiedza o wskaźnikach (stała) i instrukcja pisania opisu.

  gielda-wskazniki-dane.md       — liczby i stany policzone w kodzie (nie przez model), z datami ostatnich obserwacji
  gielda-wskazniki-wiedza.md     — opis każdego wskaźnika, poziomy i ich znaczenie, słownik, powiązania
  gielda-wskazniki-instrukcja.md — jak asystent AI ma napisać opis sytuacji rynkowej

Stan względem progów („stan wg progów”) liczy `_state` na podstawie progów opisanych w descr.py; model tylko opowiada.
Raz w tygodniu zapisujemy migawkę (tabela `snap` w wskazniki.db) — plik z danymi pokazuje zmianę względem poprzedniej.
"""
from __future__ import annotations

import datetime as dt
import json
from zoneinfo import ZoneInfo

from . import db, panel, panel_list
from .descr import DESC

TZ = ZoneInfo("Europe/Warsaw")
FILES = ("gielda-wskazniki-dane.md", "gielda-wskazniki-wiedza.md", "gielda-wskazniki-instrukcja.md")

# seria -> (opis, częstotliwość, jednostka po przeliczeniu, dzielnik, rodzaj zmiany: abs | pct, próg „nieświeże” w dniach)
RAW = {
    "EFFR": ("Efektywna stopa Fed Funds", "dzienna", "%", 1, "abs", 5),
    "IORB": ("Oprocentowanie rezerw (IORB)", "dzienna", "%", 1, "abs", 5),
    "SOFR": ("SOFR (repo zabezpieczone)", "dzienna", "%", 1, "abs", 5),
    "SRFTSYD": ("Stawka Standing Repo Facility (sufit SRF)", "dzienna", "%", 1, "abs", 5),
    "SOFRVOL": ("Wolumen SOFR", "dzienna", "mld USD", 1, "pct", 5),
    "DGS2": ("Rentowność 2Y", "dzienna", "%", 1, "abs", 5),
    "DGS10": ("Rentowność 10Y", "dzienna", "%", 1, "abs", 5),
    "BAMLH0A0HYM2": ("Spread HY OAS", "dzienna", "pp", 1, "abs", 5),
    "VIXCLS": ("VIX (FRED)", "dzienna", "pkt", 1, "abs", 5),
    "NFCI": ("NFCI — warunki finansowe (ujemny = luźne)", "tygodniowa", "pkt", 1, "abs", 12),
    "WALCL": ("Bilans Fed (WALCL)", "tygodniowa", "mld USD", 1000, "pct", 12),
    "WRESBAL": ("Rezerwy banków (WRESBAL)", "tygodniowa", "mld USD", 1000, "pct", 12),
    "WTREGEN": ("Konto rządu w Fed (TGA)", "tygodniowa", "mld USD", 1000, "pct", 12),
    "WSHOMCB": ("MBS w bilansie Fed", "tygodniowa", "mld USD", 1000, "pct", 12),
    "M2SL": ("Podaż pieniądza M2", "miesięczna", "mld USD", 1, "pct", 50),
    "BOGMBASE": ("Baza monetarna", "miesięczna", "mld USD", 1, "pct", 50),
    "PCEPILFE": ("Core PCE (indeks)", "miesięczna", "pkt", 1, "pct", 50),
    "Y:^NDX": ("Nasdaq-100", "dzienna", "pkt", 1, "pct", 5),
    "Y:^RUT": ("Russell 2000", "dzienna", "pkt", 1, "pct", 5),
    "Y:DX-Y.NYB": ("Indeks dolara DXY", "dzienna", "pkt", 1, "pct", 5),
    "Y:^MOVE": ("MOVE (zmienność obligacji)", "dzienna", "pkt", 1, "abs", 5),
    "Y:^VIX": ("VIX (Yahoo)", "dzienna", "pkt", 1, "abs", 5),
    "Y:HYG": ("HYG — obligacje korporacyjne high yield (ETF)", "dzienna", "USD", 1, "pct", 5),
    "Y:LQD": ("LQD — obligacje korporacyjne investment grade (ETF)", "dzienna", "USD", 1, "pct", 5),
    "Y:IEF": ("IEF — obligacje skarbowe 7–10 lat (ETF)", "dzienna", "USD", 1, "pct", 5),
    "Y:JPY=X": ("USDJPY", "dzienna", "JPY", 1, "pct", 5),
}
LAGS = (5, 20, 60, 120)
TRENDING = {"M2SL", "PCEPILFE", "BOGMBASE"}   # poziomy rosnące z natury — percentyl nic nie mówi
KEEP_SNAPS = 26


# ---------------------------------------------------------------- pomocnicze

def _f(x, nd=2):
    if x is None:
        return "—"
    if abs(x) >= 1000:
        return f"{x:,.0f}".replace(",", " ")
    return f"{x:.{nd}f}".replace(".", ",")


def _sg(x, nd=2, suffix=""):
    return "—" if x is None else f"{x:+.{nd}f}".replace(".", ",") + suffix


def _chg(now, then, kind):
    if now is None or then is None:
        return "—"
    if kind == "pct":
        return "—" if not then else _sg((now / then - 1) * 100, 1, "%")
    return _sg(now - then, 2)


def _band(v, bands, default="—"):
    """bands: lista (dolna_granica_włącznie, opis) od najwyższej do najniższej; pierwszy pasujący."""
    if v is None:
        return default
    for lo, txt in bands:
        if lo is None or v >= lo:
            return txt
    return default


def _dir(now, then, eps=0.0):
    if now is None or then is None:
        return "brak danych"
    d = now - then
    return "rośnie" if d > eps else "spada" if d < -eps else "bez zmian"


def _prep(d: dict) -> dict:
    """Wynik panel() -> prosty słownik: seria {n, last, m5, m20, m60, m120}, etykieta, tabela, data."""
    def back(v, n):
        return v[-1 - n] if len(v) > n else None

    ser = []
    for s in d.get("series", []):
        v = s["vals"]
        nn = [x for x in v if x is not None]
        ser.append({"n": s["name"], "last": nn[-1] if nn else None, **{f"m{n}": back(v, n) for n in LAGS + (13,)}})
    return {"title": d.get("title"), "error": d.get("error"), "date": (d.get("dates") or [None])[-1], "series": ser,
            "lab": (d.get("label") or {}).get("text"),
            "tab": [[c[0] for c in r] for r in (d.get("table") or {}).get("rows", [])], "info": d.get("info") or {}}


# ---------------------------------------------------------------- stany wg progów

def _state(pid: str, d: dict) -> list[str]:
    """Lista krótkich zdań „stan wg progów” dla panelu — liczone w kodzie (progi, patrz wiedza)."""
    ser = {s["n"]: s for s in d.get("series", [])}
    first = d["series"][0]["last"] if d.get("series") else None
    out: list[str] = []
    lab = (d.get("lab") or "").replace("\n", " — ")
    tab = {r[0]: r[1] for r in d.get("tab", []) if len(r) > 1}
    if pid in ("scanner", "scanner_v2"):
        out.append(f"scenariusz płynności: {lab}" if lab else "scenariusz: brak")
        parts = []
        for s_ in d.get("series", []):
            nm = s_["n"].split(" (")[0]
            if nm in ("Bilans Fed", "TGA", "Rezerwy") and s_["last"] is not None and s_.get("m13") is not None:
                parts.append(f"{nm} {_sg(s_['last'] - s_['m13'], 1, ' mld')}")
        if parts:
            out.append("zmiana w oknie scenariusza (13 tygodni — z niej wynika etykieta; kolumny Δ 5/20/60/120 liczą inne okna): "
                       + ", ".join(parts))
    elif pid == "effr_iorb":
        out.append("pasmo (skala 7/4/2/0 bp): " + _band(first, [(7, "≥ 7 bp — super"), (4, "4–7 bp — jeszcze okej"),
                                                               (2, "2–4 bp — wystarczająco, ale wąsko"), (0.0001, "< 2 bp — alarmująco"),
                                                               (None, "≤ 0 — krytyczne, stopy zrównane")]))
        if first is not None:
            out.append(f"{abs(first - 2):.1f} bp {'poniżej' if first < 2 else 'powyżej'} progu alarmowego 2 bp; {max(first, 0):.1f} bp od zrównania EFFR z IORB".replace(".", ","))
    elif pid == "effr_iorb_script":
        out.append("pasmo (skala skryptu 10/5/0 bp): " + _band(first, [(10, "≥ 10 bp — bezpieczny"), (5, "5–10 bp — pośredni"),
                                                                      (0.0001, "< 5 bp — alarmowy"), (None, "≤ 0 — zrównanie")]))
    elif pid == "sofr_effr":
        sp = ser.get("Spread SOFR - EFFR", d["series"][0])["last"]
        out.append("SOFR − EFFR (pp): " + _band(sp, [(0.0001, "> 0 — SOFR powyżej EFFR (czerwony, brak gotówki)"),
                                                     (-0.05, "−0,05…0 — SOFR zbliża się do EFFR (pomarańczowy)"),
                                                     (None, "< −0,05 — luz (zielony)")]))
        dist = ser.get("Odległość do Sufitu SRF")
        if dist and dist["last"] is not None:
            v = dist["last"]
            out.append(f"odległość SOFR do sufitu SRF: {_f(v)} pp — " + ("SOFR powyżej sufitu, Fed interweniuje" if v < 0 else
                                                                         "SOFR tuż pod sufitem" if v <= 0.02 else "zapas do sufitu"))
    elif pid == "repo_regime":
        out.append(f"reżim repo: {lab}" if lab else "reżim: brak")
    elif pid == "curve":
        out.append("krzywa 10Y−2Y: " + _band(first, [(0, "≥ 0 — normalna"), (None, "< 0 — odwrócona (krytyczne)")]) +
                   (f"; etykieta panelu: {lab}" if lab else ""))
    elif pid == "macro_pro":
        out.append("Indeks Makro PRO: " + _band(first, [(2, "≥ 2 — silny wzrost"), (1, "1…2 — wzrost wspierany płynnością"),
                                                       (-1, "−1…1 — faza przejściowa"), (-2, "−2…−1 — zacieśnianie finansowe"),
                                                       (None, "< −2 — ryzyko recesji")]))
        if tab:
            out.append("składniki z-score: " + ", ".join(f"{k} {v}" for k, v in tab.items() if k != "Stan"))
    elif pid == "move":
        out.append("MOVE: " + _band(first, [(150, "> 150 — kryzys"), (118, "118–150 — panika"), (100, "100–118 — wyraźny niepokój"),
                                          (79, "79–100 — strefa pośrednia (powyżej 79)"), (None, "< 79 — wszystko okej")]))
    elif pid == "gt_macro":
        sc = ser.get("GT Macro Score")
        if sc:
            v = sc["last"]
            out.append("GT Macro Score: " + _band(v, [(80, "80–100 — wysoka presja"), (60, "60–80 — podwyższona"), (40, "40–60 — umiarkowana"),
                                                    (20, "20–40 — niska"), (None, "0–20 — luźne warunki")]) +
                       f"; kierunek (20 sesji): {_dir(v, sc['m20'], 1)}; próg 50 (presja rośnie): {'powyżej' if v and v > 50 else 'poniżej'}")
        for k in ("Obecna faza cyklu makroekonomicznego wyliczoną na podstawie poziomu presji i jej przyspieszenia.", "Trend System"):
            if k in tab:
                out.append(f"{k.split(' wyliczoną')[0]}: {tab[k]}")
        for k, v in tab.items():
            if k.startswith("Prawdopodobieństwo"):
                out.append(f"prawdopodobieństwo wymuszonego cięcia/dostarczenia płynności: {v}")
    elif pid == "multiplier":
        out.append("tempo zmian mnożnika (YoY): " + _band(first, [(0.0001, "> 0 — akceleracja transmisji kredytu"), (None, "≤ 0 — spowolnienie")]))
    elif pid == "hp_index":
        a, b = d["series"][0]["last"], d["series"][1]["last"] if len(d["series"]) > 1 else None
        out.append("HP Index (0 = neutral): wygładzony " + _band(b, [(0.0001, "powyżej 0"), (None, "poniżej 0")]) +
                   "; czuły " + ("powyżej" if a is not None and b is not None and a > b else "poniżej") + " wygładzonego")
    elif pid == "eurodollar":
        out.append("Eurodollar Stress: " + _band(first, [(2, "> 2 — alarm"), (0, "0…2 — podwyższony (powyżej linii neutralnej)"),
                                                       (None, "< 0 — płynność dolara dostępna")]))
    elif pid == "credit_destr":
        idx, sig = d["series"][0]["last"], d["series"][1]["last"] if len(d["series"]) > 1 else None
        out.append("Indeks stresu: " + _band(idx, [(80, "≥ 80 — strefa krytyczna"), (20.0001, "20–80 — pośrednia"), (None, "≤ 20 — luz kredytowy")]))
        if idx is not None and sig is not None:
            out.append(f"względem linii sygnałowej (EMA): indeks {'powyżej' if idx > sig else 'poniżej'} o {abs(idx - sig):.1f}; "
                       f"{abs(80 - idx):.1f} {'poniżej' if idx < 80 else 'powyżej'} progu 80 (strefa krytyczna); linia sygnałowa: {sig:.1f}".replace(".", ","))
    elif pid == "carry":
        out.append("Carry Index: " + _band(first, [(50, "> 50 — silny carry trade"), (30, "30–50 — carry aktywny"), (-30, "−30…30 — neutralny"),
                                                  (-50, "−50…−30 — unwind"), (None, "< −50 — ryzyko unwindu (głęboko)")]))
        for k, v in tab.items():
            out.append(f"{k.strip(':')}: {v}")
    return out


# ---------------------------------------------------------------- dane

def _raw_rows(now: dt.datetime) -> tuple[list[str], list[dict], list[str]]:
    c = db()
    lines, flags, snap = [], [], []
    for s, (name, freq, unit, div, kind, stale) in RAW.items():
        rows = c.execute("select d,v from obs where s=? order by d desc", (s,)).fetchall()
        if not rows:
            lines.append(f"| `{s}` | {name} | {freq} | brak danych | | | | | | | |")
            flags.append(f"{name} ({s}): brak danych")
            continue
        vals = [r[1] / div for r in rows]
        last = vals[0]
        age = (now.date() - dt.date.fromisoformat(rows[0][0])).days
        ch = {n: _chg(last, vals[n] if len(vals) > n else None, kind) for n in LAGS}
        pct = sum(1 for v in vals if v <= last) / len(vals) * 100
        lines.append(f"| `{s}` | {name} | {freq} | {rows[0][0]} ({age} d) | {_f(last)} {unit} | {ch[5]} | {ch[20]} | {ch[60]} | {ch[120]} | {pct:.0f} | "
                     f"{_f(min(vals))} – {_f(max(vals))} |")
        if age > stale:
            flags.append(f"{name} ({s}): ostatnia obserwacja z {rows[0][0]} ({age} dni temu) — dane nieświeże")
        if (pct >= 97 or pct <= 3) and s not in TRENDING:
            flags.append(f"{name} ({s}): {_f(last)} {unit} — skrajna wartość względem własnej historii (percentyl {pct:.0f}); to informacja o skali, "
                         f"nie zarzut błędu danych — warto ją odnotować w opisie")
        snap.append({"s": s, "last": last, "d": rows[0][0]})
    c.close()
    return lines, snap, flags


def _snapshot(now: dt.datetime, panels: dict) -> str:
    """Zapisuje migawkę tygodnia (jeśli jej nie ma) i zwraca sekcję „zmiana względem poprzedniego tygodnia”."""
    c = db()
    c.execute("create table if not exists snap(wk text primary key, taken text, js text)")
    wk = f"{now.isocalendar().year}-W{now.isocalendar().week:02d}"
    cur = {pid: {"stan": p["stan"], "last": p["last"]} for pid, p in panels.items()}
    if not c.execute("select 1 from snap where wk=?", (wk,)).fetchone():
        c.execute("insert into snap values(?,?,?)", (wk, now.isoformat(timespec="minutes"), json.dumps(cur, ensure_ascii=False)))
        c.execute("delete from snap where wk not in (select wk from snap order by wk desc limit ?)", (KEEP_SNAPS,))
        c.commit()
    prev = c.execute("select wk, taken, js from snap where wk < ? order by wk desc limit 1", (wk,)).fetchone()
    c.close()
    if not prev:
        return ("## Zmiana względem poprzedniego tygodnia\n\nBrak migawki z poprzedniego tygodnia (pierwszy tydzień działania). "
                f"Bieżąca migawka ({wk}) została zapisana — porównanie będzie dostępne od następnego tygodnia.\n")
    old = json.loads(prev[2])
    out = [f"## Zmiana względem poprzedniego tygodnia\n\nPorównanie z migawką {prev[0]} (zapisana {prev[1]}).\n",
           "| Panel | Główna wartość teraz | Wtedy | Stan zmienił się? |", "|---|---|---|---|"]
    for pid, p in panels.items():
        o = old.get(pid)
        if not o:
            continue
        chg = "tak" if o["stan"] != p["stan"] else "nie"
        out.append(f"| {p['title']} | {_f(p['last'])} | {_f(o['last'])} | {chg}" + (f" (było: {o['stan'][:90]})" if chg == "tak" else "") + " |")
    return "\n".join(out) + "\n"


def build_data(now: dt.datetime | None = None) -> str:
    now = now or dt.datetime.now(TZ)
    raw_lines, _, flags = _raw_rows(now)
    panels: dict[str, dict] = {}
    blocks = []
    for p in panel_list():
        d = _prep(panel(p["id"], 400))
        if d.get("error") or not d.get("series"):
            blocks.append(f"### {p['id']}\n\nBłąd obliczeń: {d.get('error', 'brak danych')}\n")
            continue
        main = d["series"][0]
        ser_lines = ["| Seria | Teraz | Δ 5 | Δ 20 | Δ 60 | Δ 120 |", "|---|---|---|---|---|---|"]
        for s in d["series"]:
            ser_lines.append(f"| {s['n']} | {_f(s['last'])} | " + " | ".join(_chg(s["last"], s[f"m{n}"], "abs") for n in LAGS) + " |")
        stan = _state(p["id"], d)
        panels[p["id"]] = {"title": d["title"], "stan": " | ".join(stan), "last": main["last"]}
        extra = ""
        if d.get("tab"):
            extra = "\nTabela panelu: " + "; ".join(f"{r[0]}: {r[1]}" for r in d["tab"] if len(r) > 1) + "\n"
        blocks.append(f"### {d['title']} (`{p['id']}`)\n\nOstatnia sesja: {d['date']}\n\n" + "\n".join(ser_lines) + "\n\n**Stan wg progów:**\n" +
                      "\n".join(f"- {x}" for x in stan) + "\n" + extra)
    head = (
        "---\n"
        "description: Bieżące wartości wskaźników z zakładki Giełda (FRED i Yahoo) z policzonym stanem wg progów — dane do opisu sytuacji rynkowej\n"
        "tags: [gielda, wskazniki, dane, grok]\n"
        f"generated: {now.isoformat(timespec='minutes')}\n"
        "---\n\n"
        "# Giełda — wskaźniki: dane bieżące\n\n"
        f"Wygenerowano: **{now.strftime('%Y-%m-%d %H:%M')}** (czas warszawski). Odświeżanie danych: 7:00 i 19:00. "
        "Źródła: FRED (stopy, płynność, rentowności, spready) i Yahoo Finance (Nasdaq-100, Russell 2000, DXY, MOVE, VIX, ETF-y, USDJPY).\n\n"
        "**Jak czytać:** liczby i „stan wg progów” są policzone w kodzie — nie przeliczaj ich ponownie. Znaczenie wskaźników i progów jest w pliku "
        "`gielda-wskazniki-wiedza.md`, a sposób pisania opisu w `gielda-wskazniki-instrukcja.md`. Zmiany Δ: dla serii dziennych w sesjach, "
        "tygodniowych w tygodniach, miesięcznych w miesiącach (liczba obserwacji wstecz); procentowa dla poziomów (ceny, bilans), "
        "bezwzględna dla stóp i wskaźników.\n"
    )
    flags_md = "## Uwagi o danych\n\n" + ("\n".join(f"- {f}" for f in flags) if flags else "- brak flag") + "\n"
    raw_md = ("## Surowe serie\n\n| Seria | Opis | Częstotliwość | Ostatnia obserwacja (wiek) | Wartość | Δ 5 | Δ 20 | Δ 60 | Δ 120 | "
              "Percentyl w historii (%) | Zakres w historii |\n|---|---|---|---|---|---|---|---|---|---|---|\n" + "\n".join(raw_lines) + "\n")
    snap_md = _snapshot(now, panels)
    return head + "\n" + flags_md + "\n" + raw_md + "\n## Panele — wartości i stan wg progów\n\n" + "\n".join(blocks) + "\n" + snap_md


# ---------------------------------------------------------------- wiedza

GLOSSARY = [
    ("EFFR", "Effective Federal Funds Rate — efektywna stopa pożyczek międzybankowych overnight w USA."),
    ("IORB", "Interest on Reserve Balances — oprocentowanie rezerw banków w Fed; praktyczny „sufit” dla EFFR."),
    ("SOFR", "Secured Overnight Financing Rate — koszt overnight na rynku repo zabezpieczonym obligacjami skarbowymi."),
    ("SRF", "Standing Repo Facility — stała linia repo Fed; jej stawka to sufit dla SOFR. SOFR przy suficie = rynek repo pod presją."),
    ("WALCL", "Całkowity bilans Fed. Rośnie = Fed dodaje płynność, spada = zacieśnia."),
    ("WRESBAL", "Rezerwy banków komercyjnych w Fed — „paliwo” systemu bankowego."),
    ("TGA", "Treasury General Account — konto rządu USA w Fed. Rośnie = rząd wysysa gotówkę z systemu, spada = wpuszcza ją do gospodarki."),
    ("HY OAS", "Spread obligacji korporacyjnych high yield nad skarbowymi; rośnie wraz z awersją do ryzyka."),
    ("MOVE", "Indeks zmienności rynku obligacji skarbowych (odpowiednik VIX dla obligacji)."),
    ("NFCI", "National Financial Conditions Index (Chicago Fed); ujemny = warunki finansowe luźniejsze niż średnia, dodatni = zacieśnione."),
    ("DXY", "Indeks dolara amerykańskiego wobec koszyka walut."),
    ("Carry trade", "Pożyczanie w walucie o niskim oprocentowaniu (jen) i inwestowanie w aktywa o wyższej stopie; unwind = gwałtowne zamykanie tych pozycji."),
    ("ROC", "Rate of change — tempo zmiany w oknie. EMA — wykładnicza średnia krocząca. Z-score — odchylenie od średniej w jednostkach odchylenia standardowego."),
]

LINKS = [
    ("Płynność systemowa (klaster 1)",
     "Panele: Skaner płynności Fed, EFFR vs IORB (dwie skale), SOFR vs EFFR, Wolumen SOFR / reżim repo. Pytanie: czy w systemie jest dość rezerw i gotówki? "
     "Najmocniejszy sygnał niedoboru rezerw to jednoczesne: EFFR blisko IORB (mała luka), SOFR powyżej EFFR i blisko sufitu SRF, wysoki wolumen SOFR, "
     "spadające rezerwy przy rosnącym TGA."),
    ("Dolar i kredyt (klaster 2)",
     "Panele: Eurodollar Stress, Tempo niszczenia kredytu, plus DXY, spread HY i ETF-y HYG/LQD/IEF z danych surowych. Pytanie: czy dolar jest drogi i trudno dostępny? "
     "Rosnące DXY + rosnący spread HY + stres eurodolara powyżej 2 + indeks niszczenia kredytu blisko lub powyżej 80 = „głód dolarów”."),
    ("Sentyment i cykl (klaster 3)",
     "Panele: Krzywa 10Y−2Y, Indeks Makro PRO, MOVE, GT Macro Engine, Carry Trade, plus VIX z danych surowych. Pytanie: jak rynek wycenia ryzyko i cykl? "
     "Spłaszczanie krzywej + mocny dolar (wysoki z-score DXY) obniżają Indeks Makro PRO; wysoki MOVE i VIX wskazują stres wyceny, spadek obu po szczycie to uspokojenie."),
    ("Inflacja i pieniądz (klaster 4)",
     "Panele: HP Index, Mnożnik pieniężny, plus M2, baza monetarna i Core PCE z danych surowych. Dane miesięczne/tygodniowe, więc opóźnione. "
     "HP Index jest wskaźnikiem wyprzedzającym inflację (poniżej 0 = impuls inflacyjny słabnie)."),
    ("Jak łączyć klastry",
     "1) Zacznij od płynności i dolara — to „tło”. 2) Sprawdź, czy rynek (akcje, MOVE, VIX, spread HY) już na to zareagował. "
     "3) Oceń, czy napięcie rośnie czy schodzi (porównaj Δ 5 i Δ 20 oraz zmianę względem poprzedniego tygodnia). "
     "4) GT Macro Score, Indeks Makro PRO i Carry traktuj jako podsumowanie, nie jako osobny dowód."),
]


def build_knowledge() -> str:
    out = [
        "---\n"
        "description: Opis wskaźników Giełda — co mierzą, progi, kolory i ich znaczenie, słownik, powiązania\n"
        "tags: [gielda, wskazniki, wiedza, grok]\n"
        "---\n\n"
        "# Giełda — wskaźniki: wiedza\n\n"
        "Opis każdego panelu z aplikacji (zakładka Giełda › Wskaźniki). Wzory, progi i kolory są przyjęte w aplikacji; uwagi zaznaczają, gdzie coś jest założeniem autora aplikacji. "
        "**Progi i skale są autorskie, nie są standardem rynkowym** "
        "i nie są sygnałami inwestycyjnymi.\n",
        "## Słownik\n\n" + "\n".join(f"- **{k}** — {v}" for k, v in GLOSSARY) + "\n",
        "## Powiązania między wskaźnikami\n\n_Ta sekcja to autorska synteza autora aplikacji — traktuj jako wskazówkę, nie dogmat._\n\n" +
        "\n\n".join(f"**{t}.** {x}" for t, x in LINKS) + "\n",
        "## Wskaźniki\n",
    ]
    infos = {}
    for p in panel_list():
        d = panel(p["id"], 120)
        infos[p["id"]] = (d.get("title") or p["id"], d.get("info") or {})
    for pid, ds in DESC.items():
        title, info = infos.get(pid, (pid, {}))
        block = [f"### {title} (`{pid}`)\n"]
        meta = [f"- **Wskaźnik:** {info['script']}" if info.get("script") else "",
                f"- **Interwał:** {info['tf']}" if info.get("tf") else "",
                f"- **Dane:** {info['data']}" if info.get("data") else "",
                f"- **Parametry / źródło:** {info['lesson']}" if info.get("lesson") else ""]
        block += [m for m in meta if m]
        block.append(f"\n**Czym jest.** {ds.get('what', '')}\n\n**Znaczenie.** {ds.get('meaning', '')}\n\n**Jak pomaga w analizie.** {ds.get('use', '')}\n")
        if ds.get("effects"):
            block.append("**Skutki dla gospodarki i rynków:**\n" + "\n".join(f"- {e}" for e in ds["effects"]) + "\n")
        if ds.get("levels"):
            block.append("**Poziomy i ich znaczenie:**\n" + "\n".join(f"- {l['t']}" for l in ds["levels"]) + "\n")
        if ds.get("note"):
            block.append(f"**Uwaga:** {ds['note']}\n")
        out.append("\n".join(block))
    return "\n".join(out)


# ---------------------------------------------------------------- czyszczenie odwołań do materiałów źródłowych
# Opisy w descr.py / panels.py pochodzą z notatek do lekcji; do plików dla Groka trafia tylko merytoryka.
_SCRUB = [
    (r" ?\(lekcja \d\)", ""),
    (r"„duża strefa popytowa” z lekcji \d: wiemy", "„duża strefa popytowa”: wiemy"),
    (r"[Kk]luczowe pytanie z lekcji \d:", "Kluczowe pytanie:"),
    (r" Prowadzący pokazuje też, że trzeba zerknąć", " Trzeba też zerknąć"),
    (r" prowadzący zwraca uwagę, że liczy się dynamika", " liczy się dynamika"),
    (r"; prowadzący nazywa to najgorszym scenariuszem niedźwiedzim", "; to najgorszy scenariusz niedźwiedzi"),
    (r" \(jak w czasie lekcji\)", ""),
    (r"Wersja 1 odwzorowuje skrypt z lekcji 1: jeden próg", "Wersja 1: jeden próg"),
    (r" Prowadzący użył go do sprzedaży Bitcoina w lipcu 2021 i do potwierdzenia dołków w 2020 r\.", ""),
    (r"; w skrypcie „BEARISH”", "; „BEARISH”"),
    (r"Poziomy 7/4/2/0 bp to skala prowadzącego z lekcji 7, nie standard rynkowy\. W transkrypcji luka 1–2 bp nie ma osobnej nazwy – zaliczyłem ją do alarmu\.",
     "Poziomy 7/4/2/0 bp to skala autorska, nie standard rynkowy. Luka 1–2 bp nie ma osobnej nazwy – zaliczona do alarmu."),
    (r"Dokładna kopia skryptu z lekcji 7: spread", "Wersja uproszczona: spread"),
    (r"zamiast skali z wypowiedzi prowadzącego \(7/4/2/0\)", "zamiast skali 7/4/2/0 bp"),
    (r"na progach ze skryptu \(10 i 5 bp\)", "na progach 10 i 5 bp"),
    (r"Progi 10 i 5 bp są ze skryptu; w transkrypcji prowadzący mówi o innej skali, stąd dwa panele\.", "Progi 10 i 5 bp; skala 7/4/2/0 bp jest w osobnym panelu."),
    (r"Progi kolorów odwzorowują skrypt z lekcji 2\. W lekcji 6 prowadzący dodaje, że spadek SOFR", "Spadek SOFR"),
    (r"W lekcji 6 nie było skryptu; reżimy zbudowałem z opisu\. Progi \(5 bp „napięcia”, −3% „spada”, ≤ −10% razem z napięciem = stres\) to moje założenia\.",
     "Reżimy zbudowane z opisu zjawiska. Progi (5 bp „napięcia”, −3% „spada”, ≤ −10% razem z napięciem = stres) to założenia autora aplikacji."),
    (r"Cztery stany i SMA 60 pochodzą ze skryptu „Krzywa Rentowności USA – Interpretacja”; z transkrypcji wynika głównie znaczenie zera i spowolnienie widoczne od początku roku\.",
     "Cztery stany i SMA 60 to oprawa wskaźnika; najważniejsze jest znaczenie zera."),
    (r" – tak ocenia to prowadzący\.", "."),
    (r"Wartości progów i wzór są ze skryptu z lekcji 5\.", "Wartości progów i wzór są autorskie."),
    (r"Poziomy to własne wyliczenie prowadzącego względem zachowania giełdy, nie oficjalna skala\.", "Poziomy to autorskie wyliczenie względem zachowania giełdy, nie oficjalna skala."),
    (r"Wagi i progi są autorskie \(prowadzącego\)\.", "Wagi i progi są autorskie."),
    (r"Prowadzący wspomina także relację rezerw i gotówki do M2; używam M2SL i BOGMBASE z FRED\.", "Używane serie: M2SL i BOGMBASE z FRED."),
    (r"Wykres tygodniowy to moje założenie \(skrypt nie podaje interwału\)\. Wagi pochodzą ze skryptu\.", "Interwał tygodniowy to założenie autora aplikacji."),
    (r"Wzór i próg tła \(2\) są ze skryptu; interpretacja progów jest z lekcji w skrócie\. Dane od 2019 r\., jak w lekcji\.", "Wzór i próg tła (2) są autorskie. Dane od 2019 r."),
    (r"więc prowadzący użył „z przymrużeniem oka” spreadu", "więc użyto „z przymrużeniem oka” spreadu"),
    (r"Poziomy 80 i 20 są wprost z lekcji i skryptu\. „Tempo niszczenia kredytu” to przybliżenie, jak sam zaznacza prowadzący\.", "Poziomy 80 i 20 są autorskie. „Tempo niszczenia kredytu” to przybliżenie."),
    (r"W lekcji nie ma dodatkowych progów liczbowych; ±20 \(kolor linii\) i ±30 \(status\) pochodzą ze skryptu\.", "Progi ±20 (kolor linii) i ±30 (status) są autorskie."),
    (r"Strefy prowadzącego: ", "Strefy: "),
    (r"; to jego wyliczenie względem zachowania giełdy", "; autorskie wyliczenie względem zachowania giełdy"),
    (r"Lekcja 5; krytyczne zero = odwrócenie krzywej", "Krytyczne zero = odwrócenie krzywej"),
    (r"Skala 4-stopniowa z lekcji 7 \(7/4/2–3/0–1 bp\)\. Oryginalny skrypt miał progi 10/5 – tu wg lekcji\.", "Skala 4-stopniowa (7/4/2–3/0–1 bp); wersja uproszczona ma progi 10/5 bp."),
    (r"Dokładnie wg skryptu: limonkowy ≥10 bp, czerwony <5 bp, pomarańczowy pomiędzy\. W lekcji prowadzący mówi o skali 7/4/2/0 bp - to osobny panel „EFFR vs IORB”\.",
     "Limonkowy ≥10 bp, czerwony <5 bp, pomarańczowy pomiędzy. Skala 7/4/2/0 bp jest w osobnym panelu „EFFR vs IORB”."),
    (r"Wykres tygodniowy to założenie \(skrypt nie podaje interwału wykresu\)", "Interwał tygodniowy to założenie autora aplikacji"),
    (r"norm = SMA/stdev \(tak jak w skrypcie\)", "norm = SMA/stdev"),
    (r"Wykres tygodniowy wg lekcji", "Wykres tygodniowy"),
    (r"Progi \(−3%/−10% w 20 dni, 5 bp\) są moje, nie z lekcji\.", "Progi (−3%/−10% w 20 dni, 5 bp) są założeniami autora aplikacji."),
    (r"brak skryptu - panel z transkrypcji lekcji 6", "panel zbudowany z opisu zjawiska"),
    (r"Wartości NFCI i MOVE pobieram z FRED/Yahoo, co może dawać drobne różnice względem TradingView\.", "Wartości NFCI i MOVE pochodzą z FRED/Yahoo, co może dawać drobne różnice względem TradingView."),
    (r"jeden próg dla obu serii, jak w skrypcie", "jeden próg dla obu serii"),
    (r"skala skryptu", "skala uproszczona"),
    (r"Spadek SOFR sam w sobie nie jest problemem – problemem jest SOFR rosnący ponad FFR\.", "Spadek SOFR sam w sobie nie jest problemem – problemem jest SOFR rosnący ponad FFR."),
    (r"Z lekcji 5: „prorok z papierowych kwitów” – rentowności wyceniają", "Rentowności to „prorok z papierowych kwitów” – wyceniają"),
    (r"; w lekcji tak opisano stan z czasu nagrania\.", "."),
    (r"[Zz] lekcji \d: ([a-ząćęłńóśźż])", lambda m: m.group(1).upper()),
    (r"[Zz] lekcji \d: ", ""),
]


def _scrub(text: str) -> str:
    import re
    for pat, rep in _SCRUB:
        text = re.sub(pat, rep, text)
    return text


BANNED = r"(?i)lekcj|prowadz|transkrypc|Architekt|skrypt|z kursu|kursem|pine"


# ---------------------------------------------------------------- instrukcja

def build_instruction() -> str:
    return """---
description: Instrukcja dla asystenta AI (Gemini, Grok) — jak z plików danych i wiedzy napisać opis sytuacji rynkowej (wskaźniki Giełda)
tags: [gielda, wskazniki, instrukcja, ai]
---

# Giełda — wskaźniki: instrukcja opisu sytuacji rynkowej

Użytkownik prosi o stan rynku. Przeczytaj **trzy pliki**: `gielda-wskazniki-dane.md` (liczby i stany), `gielda-wskazniki-wiedza.md` (znaczenie wskaźników i progów)
oraz ten plik. Opis napisz w rozmowie, a potem zapisz go do wyjściowego Dokumentu Google `gielda-wskazniki-opis` (sekcja „Zapis odpowiedzi” na końcu). Poza tym plikiem niczego w vaultu nie zapisuj ani nie zmieniaj.

## Zasady

1. **Liczby w sekcjach odpowiedzi 1–9 tylko z pliku danych** (sekcja 10, „Własna analiza”, ma pełną swobodę i osobne reguły). Nie przeliczaj wskaźników, nie zgaduj brakujących wartości i nie dopisuj kursów z pamięci. Gdy czegoś brak, napisz „brak danych”.
2. **Stan wg progów bierz z pliku danych** (sekcja „Stan wg progów” przy każdym panelu). Znaczenie i skutki bierz z pliku wiedzy.
3. **Pisz po polsku, rzeczowo.** Długość: około jednej strony A4 (kilkanaście akapitów lub punktów), nie więcej; sekcja 10 odpowiedzi liczy się osobno.
4. **Zawsze zaznacz opóźnienia danych.** Dane Fed (bilans, rezerwy, TGA, NFCI) są tygodniowe, M2/baza/Core PCE miesięczne — podaj datę ostatniej obserwacji, jeśli wnioskujesz z takiej serii. Uwagi o nieświeżych danych są w sekcji „Uwagi o danych”.
5. **Progi są autorskie.** Gdy cytujesz próg, wspomnij, że to skala przyjęta we wskaźniku, a nie standard rynkowy; wskaż też, gdy dwa panele tego samego wskaźnika mają różne skale (np. EFFR−IORB 7/4/2/0 bp vs 10/5/0 bp).
6. **Nietypowe wartości** (sekcja „Uwagi o danych”, percentyl poniżej 3 lub powyżej 97) zasygnalizuj jako wymagające sprawdzenia, zamiast budować na nich pewne wnioski.
7. **Scenariusze są dozwolone** (co mogłoby się wydarzyć, jeśli wskaźnik przekroczy próg), ale nie podawaj konkretnych poleceń kupna i sprzedaży. Napisz krótkie zastrzeżenie, że to opis wskaźników, a nie rekomendacja.
8. **Porównuj w czasie:** używaj kolumn Δ 5 / Δ 20 / Δ 60 oraz sekcji „Zmiana względem poprzedniego tygodnia”, żeby pokazać, czy napięcie rośnie, czy schodzi po szczycie. Uwaga: dla serii tygodniowych i paneli tygodniowych (skanery, HP Index, Carry) Δ 5/20/60/120 to **tygodnie**, więc Δ 20 (20 tygodni) obejmuje DŁUŻSZY okres niż 13-tygodniowe okno skanera, a nie krótszy.
9. **Niespójności zgłaszaj, nie przepisuj.** Jeśli etykieta stanu wydaje się przeczyć kolumnom Δ lub wartości skrajnej (np. trend „spadkowy” przy kursie blisko maksimum, scenariusz z okna 13 tygodni a zmiany 5/20 sesji), najpierw sprawdź wyjaśnienie w danych (wiersz „Składniki indeksu”, „zmiana w oknie scenariusza”), a jeśli go nie ma — napisz wprost, że to niespójność do sprawdzenia.
10. **Nie pomijaj skrajnych percentyli** z danych surowych, także w ETF-ach (HYG, LQD, IEF) — jedno zdanie wystarczy.

## Struktura odpowiedzi

1. **W skrócie** — 3–5 zdań: główny obraz, czy napięcie rośnie czy maleje, co najmocniej odbiega od normy.
2. **Płynność i rynek pieniężny** — EFFR−IORB, SOFR−EFFR i odległość do sufitu SRF, wolumen SOFR, rezerwy, TGA, scenariusz skanera.
3. **Dolar i kredyt** — DXY, Eurodollar Stress, Indeks niszczenia kredytu, spread HY, HYG/LQD/IEF.
4. **Rentowności i krzywa** — 2Y, 10Y, 10Y−2Y, etykieta krzywej.
5. **Akcje i zmienność** — Nasdaq-100, Russell 2000, VIX, MOVE (oraz Carry/USDJPY, gdy jest sygnał).
6. **Wskaźniki zbiorcze** — Indeks Makro PRO, GT Macro (wynik, faza, prawdopodobieństwo), Carry, HP Index, mnożnik pieniężny.
7. **Jak to się układa w całość** — 3–4 punkty łączące klastry wg sekcji „Powiązania między wskaźnikami” w pliku wiedzy.
8. **Czego pilnować** — konkretne progi z danych, których przekroczenie zmieniłoby obraz (np. SOFR powyżej sufitu SRF, EFFR zrównany z IORB, indeks niszczenia kredytu ≥ 80).
9. **Ograniczenia** — opóźnienia danych, autorskie progi, ewentualne nietypowe wartości.
10. **Własna analiza (poza plikami)** — obowiązkowy, wyraźnie oddzielony punkt, w którym masz **pełną swobodę**. Sekcje 1–9 trzymają się plików; tu możesz z nich wyjść: zinterpretować wyniki z sekcji 1–9 po swojemu, zestawić je z aktualnymi danymi i wiadomościami z internetu, dodać własne wskaźniki i wydarzenia, które Twoim zdaniem są teraz ważne (nawet jeśli nie ma ich w plikach), i na końcu podsumować rynek własnymi przemyśleniami. Możesz się nie zgodzić z etykietą, progiem lub interpretacją z plików — napisz wtedy, dlaczego.

    Co wolno i co warto zrobić:
    - Zinterpretować wyniki z sekcji 1–9 inaczej niż w pliku wiedzy, wskazać, co wydaje Ci się niedoszacowane lub przeszacowane, i co z czym się nie zgadza.
    - Skonfrontować je ze świeżymi danymi z internetu: decyzje i wypowiedzi Fed, BoJ, EBC, publikacje makro (CPI, PCE, rynek pracy, PKB, PMI), Skarb USA i emisje, wyniki dużych spółek, ceny surowców, kryptowaluty, geopolityka, wyceny kontraktów na stopy (np. CME FedWatch).
    - Dodać własne wskaźniki i wydarzenia, jakich nie ma w plikach (np. rentowności realne, pozycjonowanie CFTC, przepływy do funduszy, szerokość rynku, kalendarz publikacji i posiedzeń z datami) i powiedzieć, dlaczego są ważne.
    - Zbudować scenariusze (bazowy i ryzyka w obie strony) z tym, co by każdy potwierdziło lub obaliło, oraz wskazać, na co patrzeć w najbliższych dniach i tygodniach.
    - Zakończyć **własnym podsumowaniem i przemyśleniami**: Twoja ocena sytuacji, najważniejsze ryzyka i okazje, poziom pewności i to, co mogłoby zmienić Twoje zdanie.

    Czego się trzymać (to chroni wiarygodność, nie ogranicza swobody):
    - Zacznij od nagłówka „Własna analiza — spoza plików”, żeby użytkownik widział granicę między plikami a Twoimi źródłami i opiniami.
    - Przy informacjach z internetu podaj źródło (adres) i datę publikacji; nie opieraj się na pamięci ani na starych artykułach. Gdy nie znajdziesz świeżych danych, napisz to. Preferuj źródła pierwotne (Fed, NY Fed, Skarb USA, BoJ, BLS, BEA, CME) przed komentarzami.
    - Nie zmieniaj liczb ani stanów z pliku danych. Jeśli źródła zewnętrzne dają inny odczyt, pokaż obie wartości i zaznacz różnicę.
    - Oddzielaj fakty od wniosków i opinii: wnioski i opinie nazywaj tak, a przy ważnych podaj, co by je obaliło.
    - Nie wydawaj konkretnych poleceń kupna i sprzedaży; możesz za to opisywać implikacje dla klas aktywów i scenariuszy.
    - Sekcja 10 jest obowiązkowa i zawsze trafia do pliku wyjściowego razem z sekcjami 1–9 — także gdy polecenie użytkownika wymienia tylko sekcje 1–9 albo mówi o samej rozmowie. Struktura i zapis z tej instrukcji mają pierwszeństwo, chyba że użytkownik wprost je zmieni.
    - Długość: swobodna, zwykle 1–3 strony; wystarczająco, żeby analiza była pełna, bez lania wody. Podpunkty i krótkie nagłówki są mile widziane.

## Zapis odpowiedzi

**Oszczędzaj wywołania narzędzi** (masz ich ograniczoną liczbę na jedno uruchomienie): odczytaj trzy pliki po jednym wywołaniu, na internet przeznacz tylko kilka wyszukiwań o największej wartości, a dokument wyjściowy zaktualizuj **jednym** wywołaniem na końcu. Jeśli zapis się nie uda, nie ponawiaj go w kółkę: podaj pełny tekst opisu w rozmowie (raz, bez powtarzania go drugi raz w innym formacie) i napisz, co zawiodło.

Po napisaniu odpowiedzi w rozmowie zapisz jej **pełny tekst** (sekcje 1–10, bez skracania i bez zmian liczb) do wyjściowego Dokumentu Google `gielda-wskazniki-opis` w tym samym folderze co pozostałe pliki (vault-new/99-system).

1. **Cel zapisu — stały Dokument Google `gielda-wskazniki-opis`** w tym samym folderze (istnieje już, jest Twoim głównym plikiem wyjściowym). **Edytuj go w miejscu**: zamień całą jego dotychczasową treść na nowy opis (nie twórz drugiego dokumentu o tej nazwie, nie usuwaj go i nie zmieniaj jego nazwy). Dokument ma zachować to samo ID i link.
   - Awaryjnie, gdy nie możesz edytować Dokumentu: zapisz plik `gielda-wskazniki-opis_RRRR-MM-DD_GGMM.md` (data i godzina zapisu) i napisz o tym w rozmowie. Nie nadpisuj ani nie kasuj innych plików o nazwie `gielda-wskazniki-opis`.
2. **Format treści** (Markdown; w Dokumencie Google nagłówki `#` i listy zamień na nagłówki i listy dokumentu):
   - na początku frontmatter: `description: Opis sytuacji rynkowej na podstawie wskaźników Giełda`, `tags: [gielda, wskazniki, opis, ai]`, `dane_z:` (czas z linii „Wygenerowano” w pliku danych), `zapisano:` (data i godzina zapisu);
   - nagłówek `# Giełda — opis sytuacji rynkowej`;
   - pod nim odpowiedź z sekcjami 1–10, z nagłówkami sekcji w tej kolejności; sekcja 10 zaczyna się od „Własna analiza — spoza plików”;
   - na końcu jedna linia z zastrzeżeniem, że to opis wskaźników, a nie rekomendacja.
3. Nie zmieniaj, nie usuwaj ani nie przenoś pozostałych plików (`gielda-wskazniki-dane.md`, `-wiedza.md`, `-instrukcja.md`).
4. W rozmowie potwierdź zapis jednym zdaniem (nazwa dokumentu i godzina). Jeśli zapis się nie udał, napisz to wprost i podaj pełny tekst w rozmowie.

## Styl

- Każdą tezę poprzyj konkretną liczbą z pliku danych i datą, jeśli seria nie jest dzienna.
- Pisz „wskaźnik wskazuje”, „wg skali wskaźnika”, a nie „rynek na pewno”.
- W sekcjach 1–9 nie wymyślaj interpretacji, których nie ma w pliku wiedzy; gdy coś jest Twoim wnioskiem, nazwij to wnioskiem. W sekcji 10 możesz interpretować po swojemu (też wbrew plikom), nazywając to opinią.
"""


def build_all(now: dt.datetime | None = None) -> dict[str, str]:
    return {FILES[0]: _scrub(build_data(now)), FILES[1]: _scrub(build_knowledge()), FILES[2]: _scrub(build_instruction())}
