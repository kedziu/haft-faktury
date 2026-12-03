"""Panele odwzorowujace skrypty Pine z lekcji (wzory, okna, kolory, poziomy)."""
from .descr import DESC
from .ta import sma, stdev, ema, shift, mom, ffill_onto, sub

# Paleta stalych kolorow TradingView (Pine v5/v6)
GREEN, LIME, RED, ORANGE, YELLOW = "#4CAF50", "#00E676", "#F23645", "#FF9800", "#FDD835"
GRAY, BLUE, PURPLE, TEAL, MAROON = "#787B86", "#2962FF", "#9C27B0", "#089981", "#880E4F"


def rgba(h, transp=0):
    """color.new(h, transp): h = '#RRGGBB' lub (r,g,b)."""
    if isinstance(h, str):
        h = h.lstrip("#")
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    else:
        r, g, b = h
    return f"rgba({r},{g},{b},{round(1 - transp / 100, 3)})"


def rgb(r, g, b):
    return f"rgb({r},{g},{b})"


def get(c, key):
    return c.execute("select d,v from obs where s=? order by d", (key,)).fetchall()


def R(x, k=4):
    return None if x is None else round(x, k)


def pack(pid, title, cal, series, bars, hlines=(), fills=(), bg=None, label=None, table=None, info=None, ytitle=""):
    n = len(cal)
    s = max(0, n - bars)
    sl = lambda a: None if a is None else a[s:]
    ser = []
    for q in series:
        ser.append({"name": q["name"], "kind": q.get("kind", "line"), "width": q.get("width", 1),
                    "color": q.get("color"), "colors": sl(q.get("colors")), "base": q.get("base"),
                    "vals": [R(v) for v in sl(q["vals"])]})
    info = dict(info or {})
    info["desc"] = DESC.get(pid)
    return {"id": pid, "title": title, "dates": cal[s:], "series": ser, "hlines": list(hlines),
            "fills": list(fills), "bg": sl(bg), "label": label, "table": table, "info": info,
            "ytitle": ytitle}


# ---------------------------------------------------------------- 1. Krzywa rentownosci
def p_curve(c, bars):
    d10 = get(c, "DGS10")
    cal = [d for d, _ in d10]
    us10 = [v for _, v in d10]
    us02 = ffill_onto(cal, get(c, "DGS2"))
    spread = sub(us10, us02)
    ma = sma(spread, 60)  # input trendLen = 60
    stan, col = [], []
    for sp, m in zip(spread, ma):
        rosnie = sp is not None and m is not None and sp > m
        if sp is None:
            stan.append(""); col.append(GRAY)
        elif sp > 0 and rosnie:
            stan.append("EKSPANSJA GOSPODARCZA"); col.append(GREEN)
        elif sp < 0 and rosnie:
            stan.append("OŻYWIENIE"); col.append(LIME)
        elif sp > 0 and not rosnie:
            stan.append("SPOWOLNIENIE"); col.append(ORANGE)
        else:
            stan.append("OCZEKIWANIE RECESJI"); col.append(RED)
    return pack("curve", "Krzywa Rentowności USA - Interpretacja", cal,
                [{"name": "10Y − 2Y", "width": 3, "colors": col, "vals": spread}], bars,
                hlines=[{"y": 0, "label": "Granica odwrócenia", "color": GRAY}],
                bg=[rgba(k, 90) for k in col],
                label={"text": stan[-1], "y": spread[-1], "color": col[-1], "tc": "#FFFFFF"},
                info={"script": "Krzywa Rentowności USA - Interpretacja (lekcja 5)", "tf": "dzienny",
                      "data": "TVC:US10Y → FRED DGS10, TVC:US02Y → FRED DGS2", "lesson": "Lekcja 5; krytyczne zero = odwrócenie krzywej"})


# ---------------------------------------------------------------- 2. Indeks Otoczenia Makro PRO
def zscore(x, n):
    m, s = sma(x, n), stdev(x, n)
    return [None if v is None or a is None or b is None else (0 if b == 0 else (v - a) / b) for v, a, b in zip(x, m, s)]


def p_macro(c, bars):
    rut = get(c, "Y:^RUT")
    cal = [d for d, _ in rut]
    rutv = [v for _, v in rut]
    dxy = ffill_onto(cal, get(c, "Y:DX-Y.NYB"))
    curve = sub(ffill_onto(cal, get(c, "DGS10")), ffill_onto(cal, get(c, "DGS2")))
    rz, dz, cz = zscore(rutv, 252), zscore(dxy, 252), zscore(curve, 252)
    raw = [None if a is None or b is None or k is None else a - b + k for a, b, k in zip(rz, dz, cz)]
    score = ema(raw, 20)
    reg, col = [], []
    for v in score:
        if v is None:
            reg.append(""); col.append(GRAY)
        elif v >= 2:
            reg.append("SILNY WZROST GOSPODARCZY"); col.append(GREEN)
        elif v >= 1:
            reg.append("WZROST WSPIERANY PŁYNNOŚCIĄ"); col.append(LIME)
        elif v >= -1:
            reg.append("FAZA PRZEJŚCIOWA"); col.append(YELLOW)
        elif v >= -2:
            reg.append("ZACIEŚNIANIE FINANSOWE"); col.append(ORANGE)
        else:
            reg.append("RYZYKO RECESJI"); col.append(RED)
    f2 = lambda v: "–" if v is None else f"{v:.2f}"
    tc = "#FFFFFF"
    table = {"rows": [[["Russell Z", None, tc], [f2(rz[-1]), None, tc]], [["DXY Z", None, tc], [f2(dz[-1]), None, tc]],
                      [["Krzywa Z", None, tc], [f2(cz[-1]), None, tc]], [["Stan", None, tc], [reg[-1], None, tc]]]}
    return pack("macro_pro", "Indeks Otoczenia Makro PRO", cal,
                [{"name": "Indeks", "width": 4, "colors": col, "vals": score}], bars,
                hlines=[{"y": 2, "label": "Silny wzrost", "color": GREEN}, {"y": 1, "label": "Wzrost", "color": LIME},
                        {"y": 0, "label": "Neutralnie", "color": GRAY}, {"y": -1, "label": "Zacieśnianie", "color": ORANGE},
                        {"y": -2, "label": "Recesja", "color": RED}],
                bg=[rgba(k, 90) for k in col],
                label={"text": reg[-1], "y": score[-1], "color": col[-1], "tc": "#FFFFFF"}, table=table,
                info={"script": "Indeks Otoczenia Makro PRO (lekcja 5)", "tf": "dzienny",
                      "data": "TVC:RUT → Yahoo ^RUT, TVC:DXY → Yahoo DX-Y.NYB, US10Y/US02Y → FRED DGS10/DGS2",
                      "lesson": "Wzór: Z(Russell) − Z(DXY) + Z(krzywa), wygładzenie EMA 20, okno 252"})


# ---------------------------------------------------------------- 3. Skaner scenariuszy plynnosci
def p_scanner(c, bars):
    w = get(c, "WALCL")
    cal = [d for d, _ in w]
    walcl = [v / 1000 for _, v in w]
    tga = [None if v is None else v / 1000 for v in ffill_onto(cal, get(c, "WTREGEN"))]
    res = [None if v is None else v / 1000 for v in ffill_onto(cal, get(c, "WRESBAL"))]
    L, thr_pct = 13, 0.1
    out_bg, scen_l, desc_l, chg_w, chg_t = [], [], [], [], []
    for i in range(len(cal)):
        scen, desc, col = "BRAK JASNEGO KIERUNKU", "Stabilizacja lub wzajemne znoszenie sie sil.", rgba(GRAY, 90)
        wc = tc = None
        if i >= L and walcl[i] is not None and tga[i] is not None and tga[i - L] is not None:
            wb, tb = walcl[i - L], tga[i - L]
            wc, tc = walcl[i] - wb, tga[i] - tb
            tw, tt = wb * thr_pct / 100, tb * thr_pct / 100
            wu, wd = wc > tw, wc < -tw
            wf = not wu and not wd
            tu, td = tc > tt, tc < -tt
            tf = not tu and not td
            if wu and td:
                scen, desc, col = "PODWOJNE DOLADOWANIE", "Fed kupuje, rzad wydaje. Idealne warunki dla hossy.", rgba(GREEN, 80)
            elif wf and td:
                scen, desc, col = "CICHE WSPARCIE", "Fed neutralny, rzad stymuluje rynek wydatkami z TGA.", rgba(BLUE, 85)
            elif wd and tu:
                scen, desc, col = "WIELKIE ODKURZANIE", "Fed wyciaga gotowke (QT), rzad sciaga gotowke (TGA). Najgorszy uklad.", rgba(RED, 80)
            elif wu and tu and tc > wc * 1.5:
                scen, desc, col = "PUSTY PRZEBIEG", "Fed drukuje, ale rzad przechwytuje srodki do TGA jeszcze szybciej.", rgba(ORANGE, 85)
            elif wu and tu:
                scen, desc, col = "DODRUK CZESCIOWO POCHLANIANY", "Fed drukuje, a TGA czesc tej plynnosci odsysa.", rgba(ORANGE, 90)
            elif wf and tu:
                scen, desc, col = "ODPLYW Z TGA", "Fed neutralny, rzad odsysa plynnosc przez TGA.", rgba(MAROON, 88)
            elif wd and tf:
                scen, desc, col = "ODPLYW Z FED", "Fed redukuje bilans, TGA bez zmian. Plynnosc sie kurczy.", rgba(RED, 88)
            elif wu and tf:
                scen, desc, col = "ROZBIEZNOSC", "Rynek zalezny od plynnosci dostarczanej przez Fed.", rgba(PURPLE, 85)
            elif wd and td:
                scen, desc, col = "ZATORY HYDRAULICZNE", "Fed zabiera, rzad oddaje. Wysoka zmiennosc, brak jasnego trendu.", rgba(YELLOW, 85)
        out_bg.append(col); scen_l.append(scen); desc_l.append(desc); chg_w.append(wc); chg_t.append(tc)
    f1 = lambda v: "–" if v is None else f"{v:.1f}"
    txt = f"SCENARIUSZ: {scen_l[-1]}\n{desc_l[-1]}\nZmiana Fed: {f1(chg_w[-1])} mld | Zmiana TGA: {f1(chg_t[-1])} mld"
    return pack("scanner_v2", "Skaner Scenariuszy Płynności Fed v2", cal,
                [{"name": "Bilans Fed (mld USD)", "width": 2, "color": GRAY, "vals": walcl},
                 {"name": "TGA (mld USD)", "width": 2, "color": RED, "vals": tga},
                 {"name": "Rezerwy WRESBAL (mld USD)", "width": 2, "color": BLUE, "vals": res}], bars,
                bg=out_bg, label={"text": txt, "y": res[-1], "color": out_bg[-1], "tc": "#000000"},
                info={"script": "Skaner Scenariuszy Plynnosci Fed v2 (lekcja 1)", "tf": "tygodniowy",
                      "data": "FRED WALCL, WTREGEN, WRESBAL (mln USD → mld USD)",
                      "lesson": "Okno 13 tygodni, próg neutralności 0,1% bazy"}, ytitle="mld USD")


# ---------------------------------------------------------------- 4. GT Macro Engine
W = {"NFCI": 20.0, "US02Y": 20.0, "HYG_IEF": 15.0, "LQD_IEF": 10.0, "MOVE": 10.0, "DXY": 10.0, "VIX": 10.0, "US10Y": 5.0}


def heat(v):
    if v is None:
        return rgb(120, 123, 134)
    if v <= 20: return rgb(0, 100, 0)
    if v <= 40: return rgb(76, 175, 80)
    if v <= 60: return rgb(255, 235, 59)
    if v <= 80: return rgb(255, 152, 0)
    return rgb(244, 67, 54)


def norm100(x, n=252):
    m, s = sma(x, n), stdev(x, n)
    out = []
    for v, a, b in zip(x, m, s):
        if v is None or a is None or b is None:
            out.append(None); continue
        z = (v - a) / b if b != 0 else 0.0
        z = max(-3.0, min(3.0, z))
        out.append((z + 3.0) / 6.0 * 100.0)
    return out


def p_gt(c, bars):
    hyg = get(c, "Y:HYG")
    cal = [d for d, _ in hyg]
    hygv = [v for _, v in hyg]
    F = lambda k: ffill_onto(cal, get(c, k))
    nfci, us02, us10, ief, lqd, mv, dxy, vix = F("NFCI"), F("DGS2"), F("DGS10"), F("Y:IEF"), F("Y:LQD"), F("Y:^MOVE"), F("Y:DX-Y.NYB"), F("Y:^VIX")
    neg = lambda x: None if x is None else -x
    ratio = lambda a, b: None if a is None or b is None or b == 0 else -(a / b)
    S = {"NFCI": norm100(nfci), "US02Y": norm100([neg(x) for x in us02]), "US10Y": norm100([neg(x) for x in us10]),
         "HYG_IEF": norm100([ratio(a, b) for a, b in zip(hygv, ief)]), "LQD_IEF": norm100([ratio(a, b) for a, b in zip(lqd, ief)]),
         "MOVE": norm100(mv), "DXY": norm100(dxy), "VIX": norm100(vix)}
    n = len(cal)
    score = []
    for i in range(n):
        ws = tot = 0.0
        for k, wt in W.items():
            v = S[k][i]
            if v is not None:
                ws += wt; tot += v * wt
        score.append(tot / ws if ws > 0 else 50.0)
    ef, es = ema(score, 10), ema(score, 30)
    acc = [None if a is None or b is None else a - b for a, b in zip(score, shift(score, 5))]
    div = [None if a is None or b is None else a - b for a, b in zip(S["US02Y"], S["NFCI"])]
    vol = stdev(score, 20)
    mm = mom(score, 10)
    piv = []
    for i in range(n):
        parts = (acc[i], mm[i], vol[i], div[i])
        piv.append(None if None in parts else max(0.0, min(100.0, score[i] * 0.45 + acc[i] * 1.5 + mm[i] * 1.2 + vol[i] * 1.5 + div[i] * 0.20)))
    hist_col, hist_val = [], []
    for i in range(n):
        a, p = acc[i], acc[i - 1] if i > 0 else None
        if a is None:
            hist_col.append(rgba(GRAY, 100)); hist_val.append(None); continue
        if a >= 0:
            hist_col.append(rgb(38, 166, 154) if (p is not None and a > p) else rgb(128, 203, 196))
        else:
            hist_col.append(rgb(239, 83, 80) if (p is not None and a < p) else rgb(239, 154, 154))
        hist_val.append(a * 2 + 50)
    # ostatnia swieca: tabela dashboardu
    g, a, pv, sv = score[-1], acc[-1], piv[-1], S["VIX"][-1]
    if g > 75 and pv is not None and pv > 70: phase = "Pivot Risk"
    elif g > 65 or (sv is not None and sv > 70): phase = "Financial Stress"
    elif g > 50 and a is not None and a > 0: phase = "Late Tightening"
    elif g > 50 and a is not None and a <= 0: phase = "Early Tightening"
    elif g <= 35: phase = "Liquidity Expansion"
    else: phase = "Normal"
    nz = lambda v: 50.0 if v is None else v
    credit = (nz(S["HYG_IEF"][-1]) + nz(S["LQD_IEF"][-1])) / 2
    bond = (nz(S["US02Y"][-1]) + nz(S["MOVE"][-1])) / 2 if S["MOVE"][-1] is not None else nz(S["US02Y"][-1])
    f1 = lambda v: "NaN" if v is None else f"{v:.1f}"
    WH, HD, DK = "#FFFFFF", rgb(30, 41, 59), rgb(15, 23, 42)
    cell = lambda t, bg, tc: [t, bg, tc]
    bull = ef[-1] is not None and es[-1] is not None and ef[-1] > es[-1]
    rows = [[cell("GT MACRO ENGINE", HD, WH), cell("METRYKA", HD, WH)],
            [cell("Indeks warunków finansowych", None, WH), cell(f1(S["NFCI"][-1]), heat(S["NFCI"][-1]), "#000")],
            [cell("Stosunek obligacji korporacyjnych o wysokim ryzyku do bezpiecznych obligacji skarbowych", None, WH), cell(f1(credit), heat(credit), "#000")],
            [cell("Siła dolara amerykańskiego.", None, WH), cell(f1(S["DXY"][-1]), heat(S["DXY"][-1]), "#000")],
            [cell("Zmienność na rynku obligacji (MOVE Index) oraz rentowności krótkoterminowe.", None, WH), cell(f1(bond), heat(bond), "#000")],
            [cell("Indeks strachu/zmienności na rynku akcji S&P 500.", None, WH), cell(f1(sv), heat(sv), "#000")],
            [cell("Presja na FED", None, WH), cell(f1(S["US02Y"][-1]), heat(S["US02Y"][-1]), "#000")],
            [cell("GT MACRO SCORE", HD, YELLOW), cell(f1(g), heat(g), "#000")],
            [cell("Prawdopodobieństwo, że FED zostanie zmuszony do gwałtownego cięcia stóp/dostarczenia płynności.", HD, WH), cell(f1(pv) + "%", heat(pv), "#000")],
            [cell("Obecna faza cyklu makroekonomicznego wyliczoną na podstawie poziomu presji i jej przyspieszenia.", HD, WH), cell(phase, rgb(51, 65, 85), WH)],
            [cell("Trend System", None, WH), cell("BULLISH" if bull else "BEARISH", None, RED if bull else GREEN)]]
    dash = lambda col: {"color": rgba(col, 50), "dash": True}
    hl = [{"y": 100, "label": "100", "color": rgba(GRAY, 80)}, {"y": 80, "label": "80", "color": rgba(RED, 50)},
          {"y": 60, "label": "60", "color": rgba(ORANGE, 50)}, {"y": 40, "label": "40", "color": rgba(GREEN, 50)},
          {"y": 20, "label": "20", "color": rgba(TEAL, 50)}, {"y": 0, "label": "0", "color": rgba(GRAY, 80)}]
    return pack("gt_macro", "GT Macro Engine", cal,
                [{"name": "Acceleration Histogram", "kind": "hist", "base": 50, "colors": hist_col, "vals": hist_val},
                 {"name": "GT Divergence", "width": 1, "color": rgba(YELLOW, 40), "vals": div},
                 {"name": "EMA Slow", "width": 2, "color": PURPLE, "vals": es},
                 {"name": "EMA Fast", "width": 1, "color": BLUE, "vals": ef},
                 {"name": "GT Macro Score", "width": 3, "colors": [heat(v) for v in score], "vals": score}], bars,
                hlines=hl, fills=[{"y1": 80, "y2": 100, "color": rgba(RED, 90)}, {"y1": 0, "y2": 20, "color": rgba(GREEN, 90)}],
                table={"rows": rows, "wide": True},
                info={"script": "GT Macro Engine (lekcja 8)", "tf": "dzienny",
                      "data": "NFCI → FRED; US02Y/US10Y → FRED DGS2/DGS10; HYG, IEF, LQD, ^MOVE, DX-Y.NYB, ^VIX → Yahoo",
                      "lesson": "Wagi 20/20/15/10/10/10/10/5, okno z-score 252, EMA 10/30; wagi i progi są autorskie"})


# ---------------------------------------------------------------- 5. EFFR vs IORB (skala z lekcji 7)
def p_effr_iorb(c, bars):
    io = get(c, "IORB")
    cal = [d for d, _ in io]
    iov = [v for _, v in io]
    ef = ffill_onto(cal, get(c, "EFFR"))
    sp = [None if a is None or b is None else (a - b) * 100 for a, b in zip(iov, ef)]
    col = [GRAY if v is None else GREEN if v >= 7 else YELLOW if v >= 4 else ORANGE if v >= 2 else RED for v in sp]
    names = ["super", "jeszcze okej", "wystarczająco", "alarmująco"]
    cur = "" if sp[-1] is None else names[0 if sp[-1] >= 7 else 1 if sp[-1] >= 4 else 2 if sp[-1] >= 2 else 3]
    return pack("effr_iorb", "EFFR vs IORB – Liquidity Monitor", cal,
                [{"name": "IORB − EFFR (bp)", "width": 2, "colors": col, "vals": sp}], bars,
                hlines=[{"y": 7, "label": "7 bp: super", "color": GREEN}, {"y": 4, "label": "4 bp: jeszcze okej", "color": YELLOW},
                        {"y": 2, "label": "2 bp: wystarczająco", "color": ORANGE}, {"y": 0, "label": "0: krytyczne", "color": RED}],
                fills=[{"y1": 7, "y2": 1000, "color": rgba(GREEN, 92)}, {"y1": 4, "y2": 7, "color": rgba(YELLOW, 92)},
                       {"y1": 2, "y2": 4, "color": rgba(ORANGE, 92)}, {"y1": -1000, "y2": 2, "color": rgba(RED, 92)}],
                label={"text": cur, "y": sp[-1], "color": col[-1], "tc": "#000000"},
                info={"script": "EFFR vs IORB – Liquidity Monitor (lekcja 7)", "tf": "dzienny",
                      "data": "FRED IORB, EFFR", "lesson": "Skala 4-stopniowa z lekcji 7 (7/4/2–3/0–1 bp). Oryginalny skrypt miał progi 10/5 – tu wg lekcji."}, ytitle="bp")


# ---------------------------------------------------------------- 6. SOFR - EFFR
def p_sofr(c, bars):
    s = get(c, "SOFR")
    cal = [d for d, _ in s]
    sv = [v for _, v in s]
    ef = ffill_onto(cal, get(c, "EFFR"))
    sr = ffill_onto(cal, get(c, "SRFTSYD"))
    sp = [None if a is None or b is None else a - b for a, b in zip(sv, ef)]
    dist = [None if a is None or b is None else a - b for a, b in zip(sr, sv)]
    col = [GRAY if v is None else RED if v > 0 else ORANGE if v > -0.05 else GREEN for v in sp]
    bg = [rgba(RED, 90) if (v is not None and v > 0) else "rgba(0,0,0,0)" for v in sp]
    return pack("sofr_effr", "Monitor Płynności FED: SOFR vs EFFR", cal,
                [{"name": "Spread SOFR - EFFR", "kind": "hist", "base": 0, "colors": col, "vals": sp},
                 {"name": "Odległość do Sufitu SRF", "width": 2, "color": BLUE, "vals": dist}], bars,
                hlines=[{"y": 0, "label": "Poziom Zero", "color": GRAY}], bg=bg,
                info={"script": "Monitor Płynności FED: SOFR vs EFFR (lekcja 2)", "tf": "dzienny",
                      "data": "FRED SOFR, EFFR, SRFTSYD (stawka Standing Repo)",
                      "lesson": "Spread>0 czerwony, >−0,05 pomarańczowy, inaczej zielony; tło czerwone przy spreadzie>0; niebieska linia = SRF − SOFR (p.p.)"}, ytitle="p.p.")


# ---------------------------------------------------------------- 7. MOVE
def p_move(c, bars):
    m = get(c, "Y:^MOVE")
    cal = [d for d, _ in m]
    v = [x for _, x in m]
    col = [RED if x >= 118 else ORANGE if x >= 100 else YELLOW if x >= 79 else GREEN for x in v]
    return pack("move", "MOVE Index (zmienność obligacji)", cal, [{"name": "MOVE", "width": 2, "colors": col, "vals": v}], bars,
                hlines=[{"y": 150, "label": "150 kryzys", "color": RED}, {"y": 118, "label": "118 panika", "color": MAROON},
                        {"y": 100, "label": "100 wyraźny niepokój", "color": ORANGE}, {"y": 79, "label": "79 okej poniżej", "color": GREEN}],
                info={"script": "MOVE ze strefami (lekcja 7)", "tf": "dzienny", "data": "Yahoo ^MOVE",
                      "lesson": "Strefy prowadzącego: 150 / 118 / 100 / 79; to jego wyliczenie względem zachowania giełdy"})



# ---------------------------------------------------------------- 1b. Skaner v1 (lekcja 1, dokładnie jak skrypt)
def p_scanner_v1(c, bars):
    w = get(c, "WALCL")
    cal = [d for d, _ in w]
    walcl = [v / 1000 for _, v in w]
    tga = [None if v is None else v / 1000 for v in ffill_onto(cal, get(c, "WTREGEN"))]
    res = [None if v is None else v / 1000 for v in ffill_onto(cal, get(c, "WRESBAL"))]
    L = 13
    out_bg, scen_l, desc_l = [], [], []
    for i in range(len(cal)):
        scen, desc, col = "Brak jasnego kierunku", "Stabilizacja lub wzajemne znoszenie sie sil.", rgba(GRAY, 90)
        if i >= L and walcl[i] is not None and tga[i] is not None and tga[i - L] is not None:
            wc = walcl[i] - walcl[i - L]
            tc = tga[i] - tga[i - L]
            thr = walcl[i - L] * 0.001          # jeden prog dla obu serii, jak w skrypcie
            wu, wd = wc > thr, wc < -thr
            ws = not wu and not wd
            tu, td = tc > thr, tc < -thr
            tsd = not tu and not td
            if wu and td:
                scen, desc, col = "PODWOJNE DOLADOWANIE", "Fed kupuje, Rzad wydaje. Idealne warunki dla hossy.", rgba(GREEN, 80)
            elif ws and td:
                scen, desc, col = "CICHE WSPARCIE", "Fed neutralny, ale Rzad stymuluje rynek wydatkami z TGA.", rgba(BLUE, 85)
            elif wd and tu:
                scen, desc, col = "WIELKIE ODKURZANIE", "Fed wyciaga kase (QT), Rzad sciaga gotowke (TGA). Najgorszy uklad.", rgba(RED, 80)
            elif wu and tc > wc * 1.5:
                scen, desc, col = "PUSTY PRZEBIEG", "Fed drukuje, ale Rzad przechwytuje srodki do TGA jeszcze szybciej.", rgba(ORANGE, 85)
            elif wu and tsd:
                scen, desc, col = "ROZBIEZNOSC", "Rynek calkowicie zalezny od plynnosci dostarczanej przez Fed.", rgba(PURPLE, 85)
            elif wd and td:
                scen, desc, col = "ZATORY HYDRAULICZNE", "Fed zabiera, Rzad oddaje. Wysoka zmiennosc, brak jasnego trendu.", rgba(YELLOW, 85)
        out_bg.append(col); scen_l.append(scen); desc_l.append(desc)
    txt = f"SCENARIUSZ: {scen_l[-1]}\n{desc_l[-1]}"
    return pack("scanner", "Skaner Scenariuszy Płynności Fed", cal,
                [{"name": "Bilans Fed", "width": 1, "color": rgba(GRAY, 50), "vals": walcl},
                 {"name": "TGA", "width": 2, "color": RED, "vals": tga},
                 {"name": "Rezerwy (WRESBAL)", "width": 2, "color": BLUE, "vals": res}], bars,
                bg=out_bg, label={"text": txt, "y": res[-1], "color": out_bg[-1], "tc": "#000000"},
                info={"script": "Skaner Scenariuszy Plynnosci Fed (lekcja 1)", "tf": "tygodniowy",
                      "data": "FRED WALCL, WTREGEN, WRESBAL (mln USD → mld USD)",
                      "lesson": "Okno 13 tygodni, jeden próg neutralności 0,1% bilansu Fed sprzed okna"}, ytitle="mld USD")



# ---------------------------------------------------------------- 8. Lekcja 3: Mnoznik pieniezny ROC i HP Index
def _roc(x, n):
    out = []
    for i, v in enumerate(x):
        b = x[i - n] if i >= n else None
        out.append(None if v is None or b is None or b == 0 else (v - b) / b * 100.0)
    return out


def p_multiplier(c, bars):
    m2 = get(c, "M2SL")
    cal = [d for d, _ in m2]
    m2v = [v for _, v in m2]
    base = ffill_onto(cal, get(c, "BOGMBASE"))
    mult = [None if a is None or b is None or b == 0 else a / b for a, b in zip(m2v, base)]
    roc = _roc(mult, 12)
    col = [GRAY if v is None else (rgba(GREEN, 30) if v >= 0 else rgba(RED, 30)) for v in roc]
    return pack("multiplier", "Mnożnik Pieniężny - Tempo Zmian (ROC)", cal,
                [{"name": "Tempo Zmian Delta (YoY)", "kind": "hist", "base": 0, "colors": col, "vals": roc}], bars,
                hlines=[{"y": 0, "label": "Linia Zero", "color": GRAY, "solid": True}],
                info={"script": "Mnożnik Pieniężny - Tempo Zmian (ROC) (lekcja 3)", "tf": "miesięczny",
                      "data": "FRED M2SL / BOGMBASE (mnożnik = M2 / baza monetarna)",
                      "lesson": "ROC 12 miesięcy; zielony ≥0 (akceleracja transmisji kredytu), czerwony <0; spadek przy niskich rezerwach = ostrzeżenie"}, ytitle="%")


def _weekly(pairs):
    import datetime as dt
    out = {}
    for d, v in pairs:
        if v is None:
            continue
        y, w, _ = dt.date.fromisoformat(d).isocalendar()
        out[(y, w)] = (d, v)
    return out


def p_hp(c, bars):
    import datetime as dt
    nd = _weekly(get(c, "Y:^NDX"))
    keys = sorted(nd)
    cal = [nd[k][0] for k in keys]
    def wk(pairs):
        w = _weekly(pairs); out = []; last = None
        for k in keys:
            if k in w:
                last = w[k][1]
            out.append(last)
        return out
    nasdaq = [nd[k][1] for k in keys]
    dxy = wk(get(c, "Y:DX-Y.NYB"))
    us10 = wk(get(c, "DGS10"))
    pce = ffill_onto(cal, get(c, "PCEPILFE"))
    m2 = ffill_onto(cal, get(c, "M2SL"))
    L = 12
    r = {k: _roc(v, L) for k, v in dict(n=nasdaq, d=dxy, u=us10, p=pce, m=m2).items()}
    idx = []
    for m_, n_, d_, u_, p_ in zip(r["m"], r["n"], r["d"], r["u"], r["p"]):
        idx.append(None if None in (m_, n_, d_, u_, p_) else m_ * 0.35 + n_ * 0.25 - d_ * 0.20 + u_ * 0.10 + p_ * 0.10)
    sm = ema(idx, 5)
    return pack("hp_index", "HP Index", cal,
                [{"name": "Czuły", "width": 1, "color": BLUE, "vals": idx},
                 {"name": "Wygładzony", "width": 3, "color": BLUE, "vals": sm}], bars,
                hlines=[{"y": 0, "label": "Neutral", "color": BLUE}],
                info={"script": "HP Index (lekcja 3)", "tf": "tygodniowy",
                      "data": "Yahoo ^NDX, DX-Y.NYB; FRED DGS10 (US10Y), PCEPILFE (Core PCE), M2SL",
                      "lesson": "ROC 12 z wagami M2 0,35, NDX 0,25, DXY −0,20, US10Y 0,10, Core PCE 0,10; EMA 5. Wykres tygodniowy to założenie (skrypt nie podaje interwału wykresu)"}, ytitle="")



# ---------------------------------------------------------------- 9. Lekcja 4: Eurodollar Stress i Tempo Niszczenia Kredytu
def _ffill_na(x):
    out, last = [], None
    for v in x:
        if v is not None:
            last = v
        out.append(last)
    return out


def _lowest(x, n):
    return [None if i < n - 1 or None in x[i - n + 1:i + 1] else min(x[i - n + 1:i + 1]) for i in range(len(x))]


def _highest(x, n):
    return [None if i < n - 1 or None in x[i - n + 1:i + 1] else max(x[i - n + 1:i + 1]) for i in range(len(x))]


def _daily_inputs(c):
    d = get(c, "Y:DX-Y.NYB")
    cal = [a for a, _ in d]
    dxy = [v for _, v in d]
    hy = ffill_onto(cal, get(c, "BAMLH0A0HYM2"))
    sofr = ffill_onto(cal, get(c, "SOFR"))
    return cal, dxy, hy, sofr


def p_eurodollar(c, bars):
    cal, dxy, hy, sofr = _daily_inputs(c)
    L = 20
    r = [_roc(_ffill_na(v), L) for v in (dxy, hy, sofr)]

    def norm(x):
        m, sd = sma(x, L), stdev(x, L)
        return [None if a is None or b is None or b == 0 else a / b for a, b in zip(m, sd)]
    n = [norm(v) for v in r]
    stress = [None if None in t else t[0] + t[1] + t[2] for t in zip(*n)]
    sm = ema(stress, 5)
    col = [RED if (v is not None and v > 0) else GREEN for v in sm]
    bg = [rgba(RED, 85) if (v is not None and v > 2) else "rgba(0,0,0,0)" for v in sm]
    return pack("eurodollar", "Eurodollar Liquidity Stress Index", cal,
                [{"name": "Eurodollar Stress Level", "width": 2, "colors": col, "vals": sm}], bars,
                hlines=[{"y": 0, "label": "Linia Neutralna", "color": GRAY}], bg=bg,
                info={"script": "Eurodollar Liquidity Stress Index (lekcja 4)", "tf": "dzienny",
                      "data": "Yahoo DX-Y.NYB; FRED BAMLH0A0HYM2, SOFR",
                      "lesson": "ROC 20 z DXY, spreadu HY i SOFR; norm = SMA/stdev (tak jak w skrypcie); suma, EMA 5; czerwony >0, tło przy >2"}, ytitle="")


def p_credit_destr(c, bars):
    cal, dxy, hy, sofr = _daily_inputs(c)
    L, E = 20, 9

    def normalize(x):
        ll, hh = _lowest(x, L), _highest(x, L)
        return [None if v is None or a is None or b is None or b == a else 100 * (v - a) / (b - a)
                for v, a, b in zip(x, ll, hh)]
    sn, dn = normalize(hy), normalize(dxy)
    idx = [None if a is None or b is None else (a + b) / 2 for a, b in zip(sn, dn)]
    sig = ema(idx, E)
    bg = [rgba(RED, 90) if (v is not None and v > 80) else "rgba(0,0,0,0)" for v in idx]
    return pack("credit_destr", "Tempo Niszczenia Kredytu & Popytu na USD", cal,
                [{"name": "Indeks Stresu", "width": 2, "color": BLUE, "vals": idx},
                 {"name": "Linia Sygnalna (EMA)", "width": 1, "color": ORANGE, "vals": sig}], bars,
                hlines=[{"y": 80, "label": "Strefa Krytyczna (Destrukcja)", "color": RED},
                        {"y": 20, "label": "Strefa Luzu Kredytowego", "color": GREEN}], bg=bg,
                info={"script": "Tempo Niszczenia Kredytu & Popytu na USD (lekcja 4)", "tf": "dzienny",
                      "data": "FRED BAMLH0A0HYM2; Yahoo DX-Y.NYB",
                      "lesson": "Min-max 0–100 z okna 20 dla spreadu HY i DXY, średnia, EMA 9; >80 destrukcja, <20 luz; przecięcie sygnału z dołu = głód dolarów"}, ytitle="")



# ---------------------------------------------------------------- 10. Lekcja 6: wolumen SOFR i koszt finansowania (bez skryptu - z transkrypcji)
def p_repo_regime(c, bars):
    v = get(c, "SOFRVOL")
    cal = [d for d, _ in v]
    vol = [x for _, x in v]
    sofr = ffill_onto(cal, get(c, "SOFR"))
    effr = ffill_onto(cal, get(c, "EFFR"))
    spr = sub(sofr, effr)
    L = 20  # okno porownania wolumenu (zalozenie)
    reg, col = [], []
    for i in range(len(cal)):
        b = vol[i - L] if i >= L else None
        s = spr[i]
        if b is None or not b or s is None:
            reg.append(""); col.append(GRAY); continue
        ch = (vol[i] / b - 1) * 100
        napiecie = s > 0.05
        if ch <= -10 and napiecie:
            reg.append("STRES SYSTEMU"); col.append(RED)
        elif ch < -3 and napiecie:
            reg.append("DELEWAROWANIE"); col.append(ORANGE)
        elif ch < -3:
            reg.append("MNIEJSZA AKTYWNOŚĆ"); col.append(GRAY)
        elif napiecie:
            reg.append("EKSPANSJA Z NAPIĘCIEM"); col.append(YELLOW)
        else:
            reg.append("ZDROWA EKSPANSJA"); col.append(GREEN)
    f = lambda x, k=1: "–" if x is None else f"{x:.{k}f}"
    tc = "#FFFFFF"
    table = {"rows": [[["Wolumen SOFR", None, tc], [f(vol[-1]) + " mld $", None, tc]],
                      [["SOFR − EFFR", None, tc], [f(None if spr[-1] is None else spr[-1] * 100) + " bp", None, tc]],
                      [["Stan", None, tc], [reg[-1], None, tc]]]}
    return pack("repo_regime", "Wolumen SOFR + koszt finansowania (shadow banking)", cal,
                [{"name": "Wolumen SOFR (mld $)", "width": 2, "colors": col, "vals": vol}], bars,
                bg=[rgba(k, 90) for k in col], label={"text": reg[-1], "y": vol[-1], "color": col[-1], "tc": tc}, table=table,
                info={"script": "brak skryptu - panel z transkrypcji lekcji 6", "tf": "dzienny",
                      "data": "FRED SOFRVOL, SOFR, EFFR",
                      "lesson": "Wolumen = ile finansowania zabezpieczonego papierami; SOFR−EFFR = jego koszt. Spadek wolumenu sam nie jest problemem; problem, gdy towarzyszy mu wzrost SOFR ponad FFR. Progi (−3%/−10% w 20 dni, 5 bp) są moje, nie z lekcji."},
                ytitle="mld $")



# ---------------------------------------------------------------- 11. Lekcja 7: EFFR vs IORB - dokladnie jak skrypt (progi 10/5 bp)
def p_effr_iorb_script(c, bars, safe=10, danger=5):
    ef = get(c, "EFFR")
    cal = [d for d, _ in ef]
    efv = [v for _, v in ef]
    io = ffill_onto(cal, get(c, "IORB"))
    sp = [None if a is None or b is None else (b - a) * 100.0 for a, b in zip(efv, io)]
    col, cur = [], GRAY  # var color spreadColor = gray (trzyma poprzednia wartosc przy na)
    for v in sp:
        if v is not None:
            cur = LIME if v >= safe else RED if v < danger else ORANGE
        col.append(cur)
    return pack("effr_iorb_script", "EFFR vs IORB – Liquidity Monitor (simple)", cal,
                [{"name": "IORB - EFFR (bps)", "width": 2, "colors": col, "vals": sp}], bars,
                hlines=[{"y": safe, "label": "Próg bezpieczny", "color": rgba(LIME, 60)},
                        {"y": danger, "label": "Próg alarmowy", "color": rgba(RED, 60)},
                        {"y": 0, "label": "Zero", "color": rgba(GRAY, 70)}],
                info={"script": "EFFR vs IORB – Liquidity Monitor (simple) (lekcja 7)", "tf": "dzienny",
                      "data": "FRED EFFR, IORB",
                      "lesson": "Dokładnie wg skryptu: limonkowy ≥10 bp, czerwony <5 bp, pomarańczowy pomiędzy. W lekcji prowadzący mówi o skali 7/4/2/0 bp - to osobny panel „EFFR vs IORB”."},
                ytitle="bp")



# ---------------------------------------------------------------- Lekcja 9: Carry Trade & Unwind Monitor
def p_carry(c, bars, fast=20, slow=50, rl=14, vth=20):
    ud = _weekly(get(c, "Y:JPY=X"))
    keys = sorted(ud)
    cal = [ud[k][0] for k in keys]
    px = [ud[k][1] for k in keys]
    vw = _weekly(get(c, "Y:^VIX"))
    vix, last = [], None
    for k in keys:
        if k in vw:
            last = vw[k][1]
        vix.append(last)
    mf, ms, rc = sma(px, fast), sma(px, slow), _roc(px, rl)
    idx, col, bg = [], [], []
    for a, b, r_, v in zip(mf, ms, rc, vix):
        if a is None or b is None or r_ is None or v is None:
            idx.append(None); col.append(ORANGE); bg.append("rgba(0,0,0,0)"); continue
        ts = 40.0 if a > b else -40.0
        rs = max(min(r_ * 10.0, 40.0), -40.0)
        vs = 20.0 if v < 15.0 else (-20.0 if v > vth else 0.0)
        x = ts + rs + vs
        idx.append(x)
        col.append(GREEN if x > 20 else RED if x < -20 else ORANGE)
        bg.append(rgba(RED, 85) if x < -50 else rgba(GREEN, 90) if x > 50 else "rgba(0,0,0,0)")
    x = idx[-1]
    comp = "–"
    if mf[-1] is not None and ms[-1] is not None and rc[-1] is not None and vix[-1] is not None:
        t_ = 40 if mf[-1] > ms[-1] else -40
        r2 = max(min(rc[-1] * 10.0, 40.0), -40.0)
        v2 = 20 if vix[-1] < 15.0 else (-20 if vix[-1] > vth else 0)
        gr = "; różnica poniżej 0,5% — trend na granicy, znak łatwo się zmienia" if abs(mf[-1] - ms[-1]) < 0.005 * abs(ms[-1]) else ""
        comp = (f"trend {t_:+d} (tygodniowa SMA {fast} {mf[-1]:.1f} {'>' if t_ > 0 else '<'} SMA {slow} {ms[-1]:.1f}; "
                f"średnie opóźniają się za ceną{gr}), pęd {r2:+.1f}, VIX {v2:+d}".replace(".", ","))
    up = mf[-1] is not None and ms[-1] is not None and mf[-1] > ms[-1]
    st = "–" if x is None else ("CARRY TRADE AKTYWNY" if x > 30 else "UNWIND (WYCOFYWANIE)" if x < -30 else "NEUTRALNY / KONSOLIDACJA")
    stc = GRAY if x is None else (GREEN if x > 30 else RED if x < -30 else ORANGE)
    vl = vix[-1]
    BG = "rgba(0,0,0,0.8)"
    rows = [[["Stan Rynku:", BG, "#FFFFFF"], [st, BG, stc]],
            [["USDJPY Trend:", BG, "#FFFFFF"], ["Wzrostowy (Jen Słaby)" if up else "Spadkowy (Jen Silny)", BG, GREEN if up else RED]],
            [["VIX Volatility:", BG, "#FFFFFF"], ["–" if vl is None else f"{vl:.1f}", BG, RED if (vl or 0) > vth else GREEN]],
            [["Składniki indeksu:", BG, "#FFFFFF"], [comp, BG, "#FFFFFF"]]]
    return pack("carry", "Carry Trade & Unwind Monitor", cal,
                [{"name": "Carry Index", "width": 2, "colors": col, "vals": idx}], bars,
                hlines=[{"y": 50, "label": "Silny Carry Trade", "color": rgba(GREEN, 50)},
                        {"y": 30, "label": "30: status aktywny", "color": rgba(GREEN, 75)},
                        {"y": -30, "label": "-30: status unwind", "color": rgba(RED, 75)},
                        {"y": 0, "label": "Poziom Neutralny", "color": GRAY, "solid": True},
                        {"y": -50, "label": "Ryzyko Unwindu", "color": rgba(RED, 50)}],
                bg=bg, table={"rows": rows},
                info={"script": "Carry Trade & Unwind Monitor v6 (lekcja 9)", "tf": "tygodniowy",
                      "data": "Yahoo JPY=X (USDJPY), ^VIX",
                      "lesson": "Trend SMA 20/50 ±40, ROC 14×10 w ±40, VIX <15 +20 / >20 −20; zielony >20, czerwony <−20; tło poniżej −50 / powyżej 50. Wykres tygodniowy wg lekcji"}, ytitle="")

PANELS = [("scanner", "Płynność systemowa", p_scanner_v1), ("scanner_v2", "Płynność systemowa", p_scanner), ("effr_iorb", "Płynność systemowa", p_effr_iorb),
          ("sofr_effr", "Płynność systemowa", p_sofr), ("curve", "Sentyment", p_curve),
          ("macro_pro", "Sentyment", p_macro), ("move", "Sentyment", p_move), ("gt_macro", "Makro", p_gt),
          ("multiplier", "Inflacja", p_multiplier), ("hp_index", "Inflacja", p_hp),
          ("eurodollar", "Waluty i kredyt", p_eurodollar), ("credit_destr", "Waluty i kredyt", p_credit_destr),
          ("repo_regime", "Płynność systemowa", p_repo_regime),
          ("effr_iorb_script", "Płynność systemowa", p_effr_iorb_script),
          ("carry", "Waluty i kredyt", p_carry)]
