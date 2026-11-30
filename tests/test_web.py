def test_requires_login(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/login")


def test_bad_password(client):
    r = client.post("/login", data={"username": "admin", "password": "zle", "next": "/"})
    assert r.status_code == 401


def test_open_redirect_blocked(client):
    r = client.post("/login", data={"username": "admin", "password": "test-pass", "next": "//evil.com"},
                    follow_redirects=False)
    assert r.headers["location"] == "/"


def test_full_flow(logged_in, db):
    c = logged_in
    r = c.post("/contractors/new", data={"name": "West Frost sp. z o.o.", "nip": "622-269-73-35",
                                         "street": "Krotoszyńska 161", "postal_code": "63-400",
                                         "city": "Ostrów Wlkp", "split_payment": "on"}, follow_redirects=False)
    assert r.status_code == 303

    bad = c.post("/contractors/new", data={"name": "X", "nip": "1234567890"})
    assert bad.status_code == 422 and "niepoprawny" in bad.text

    from app.models import Contractor
    buyer = db.query(Contractor).one()
    assert buyer.nip == "6222697335"

    r = c.post("/invoices/new", data={
        "buyer_id": str(buyer.id), "issue_date": "2026-11-03", "sale_date": "2026-11-03",
        "place_of_issue": "Radłów", "payment_method": "przelew", "payment_due_date": "2026-11-10",
        "split_payment": "on", "notes": "BDO 000469334",
        "item_name": ["kpl nadruków i haftów", ""], "item_qty": ["1", "1"], "item_unit": ["szt.", "szt."],
        "item_price": ["761,00", ""], "item_vat": ["23", "23"],
    }, follow_redirects=False)
    assert r.status_code == 303, r.text
    url = r.headers["location"]

    assert "Szkic faktury" in c.get(url).text
    c.post(url + "/issue")
    page = c.get(url).text
    assert "FV 1/2026" in page and "936.03</span><span class=\"cur\">zł" in page

    pdf = c.get(url + "/pdf")
    assert pdf.headers["content-type"] == "application/pdf" and pdf.content[:4] == b"%PDF"

    xml = c.get(url + "/fa3.xml")
    assert xml.status_code == 200 and b"<P_15>936.03</P_15>" in xml.content

    c.post(url + "/mark-paid")
    assert "Opłacona" in c.get(url).text

    # wystawionej nie można usunąć
    c.post(url + "/delete")
    assert c.get(url).status_code == 200


def test_form_error_keeps_input(logged_in):
    r = logged_in.post("/invoices/new", data={
        "buyer_id": "", "issue_date": "2026-11-03", "sale_date": "2026-11-03", "place_of_issue": "",
        "payment_method": "przelew", "payment_due_date": "2026-11-01", "notes": "",
        "item_name": ["Haft logo"], "item_qty": ["2"], "item_unit": ["szt."], "item_price": ["10"], "item_vat": ["23"],
    })
    assert r.status_code == 422 and "Termin płatności" in r.text and "Haft logo" in r.text


def test_settings_numbering(logged_in):
    logged_in.post("/settings/numbering", data={"year": "2026", "last_seq": "66"})
    assert "FV 67/2026" in logged_in.get("/settings").text


def test_settings_title_clean(logged_in):
    html = logged_in.get("/settings").text
    title = html.split("<title>")[1].split("</title>")[0]
    assert title == "Ustawienia — Haft"
    assert "import-efakturka" not in html


def test_invoice_form_has_buyer_search(logged_in, buyer):
    html = logged_in.get("/invoices/new").text
    assert 'id="buyer-search"' in html and 'name="buyer_id"' in html
    assert '"nip": "6222697335"' in html and "West Frost" in html
    # wstępnie wybrany nabywca (np. z listy kontrahentów)
    html = logged_in.get(f"/invoices/new?buyer_id={buyer.id}").text
    assert f'id="buyer-id" value="{buyer.id}"' in html


def test_settings_account_currency_saved_and_shown(logged_in, db):
    from app.services.invoices import get_company, seller_snapshot
    r = logged_in.post("/settings", data={"name": "X", "bank_account": "PL40249000050000460000391683",
                                          "bank_currency": "EUR", "vat_bank_account": "PL04249000050000453000011844 [PLN]"},
                       follow_redirects=False)
    assert r.status_code in (302, 303)
    db.expire_all()
    c = get_company(db)
    assert (c.bank_account, c.bank_currency) == ("PL40249000050000460000391683", "EUR")
    assert (c.vat_bank_account, c.vat_bank_currency) == ("PL04249000050000453000011844", "PLN")
    assert seller_snapshot(c)["bank_account"].endswith("[EUR]")



from decimal import Decimal as D


def test_mpp_parts_payment(logged_in, db, company, buyer):
    from tests.test_invoices import make_draft
    inv = make_draft(db, buyer)
    inv.split_payment = True
    svc_issue = __import__("app.services.invoices", fromlist=["issue"]).issue
    svc_issue(db, inv)
    db.commit()
    inv.currency, inv.fx_rate = "EUR", D("4.25")
    db.commit()
    r = logged_in.get(f"/invoices/{inv.id}")
    assert "Część VAT" in r.text and "zł" in r.text
    logged_in.post(f"/invoices/{inv.id}/payments/mpp/net", follow_redirects=False)
    logged_in.post(f"/invoices/{inv.id}/payments/mpp/vat", follow_redirects=False)
    db.expire_all()
    assert inv.amount_due == 0
    assert sorted(p.note for p in inv.payments) == ["MPP – VAT", "MPP – netto"]
