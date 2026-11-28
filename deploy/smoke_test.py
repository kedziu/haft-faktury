"""Test dymny działającej instancji: logowanie, strony, PDF szkicu. Nie wystawia faktur.

  .venv/bin/python deploy/smoke_test.py http://127.0.0.1:8000 /root/invoice-admin.pw
"""
import http.cookiejar
import sys
import urllib.parse
import urllib.request

base, pw_file = sys.argv[1].rstrip("/"), sys.argv[2]
password = open(pw_file, encoding="utf-8").read().strip()
jar = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def get(path):
    with opener.open(base + path) as r:
        return r.status, r.headers.get("content-type", ""), r.read()


def post(path, data):
    body = urllib.parse.urlencode(data, doseq=True).encode()
    with opener.open(base + path, data=body) as r:
        return r.status, r.geturl(), r.read()


assert get("/health")[0] == 200
_, url, _ = post("/login", {"username": "admin", "password": password, "next": "/"})
assert not url.endswith("/login"), "logowanie nieudane"
print("login OK")
for path in ("/", "/contractors", "/settings"):
    status, _, body = get(path)
    assert status == 200 and b"Wyloguj" in body, path
print("strony OK")
settings_html = get("/settings")[2].decode()
assert "6221473941" in settings_html, "brak danych firmy"
print("dane firmy OK, następny numer:", settings_html.split("Następna faktura: <b>")[1].split("<")[0])

_, url, _ = post("/invoices/new", {
    "buyer_id": "", "issue_date": "2026-11-28", "sale_date": "2026-11-28", "place_of_issue": "Radłów",
    "payment_method": "przelew", "payment_due_date": "2026-12-05", "notes": "TEST",
    "item_name": ["test dymny"], "item_qty": ["1"], "item_unit": ["szt."], "item_price": ["761"], "item_vat": ["23"],
})
inv_path = urllib.parse.urlparse(url).path
status, ctype, pdf = get(inv_path + "/pdf")
assert ctype == "application/pdf" and pdf[:4] == b"%PDF"
print(f"PDF OK ({len(pdf)} B)")
post(inv_path + "/delete", {})
print("szkic usunięty — test zakończony")
