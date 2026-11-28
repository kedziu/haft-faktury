from app.models import Contractor
from app.services.importer import import_contractors, parse_tsv

SAMPLE = (
    "\nLp.\tNazwa skrócona\tNazwa pełna\tAdres\tKod\n"
    "pocztowy\tMiejscowość\tNIP/PESEL\t\n"
    "1.\tRAWO\tHHD RAWO\tBatorego 20\t63-400\tOstrów Wlkp\t622 010 37 97\n"
    "2.\tAntonin\tNadleśnictwo Antonin\tWrocławska 11\t63-421\tPrzygodzice\t608-644-883\n"
    "3.\tCalDrew\tCalDrew sp. z o.o.\tKońcowa 22\t63-400\tOstrów Wlkp\t5140335105\n"
    "4.\tCaldrew\tCalDrew Sp. z o.o.\tKońcowa 22\t63-400\tOstrów Wlkp\t5140335105\n"
    "5.\tKępno\tProjekt Kępno\tSportowa 9\t\tKępno\t6191920601\n"
    "6.\tWest\tWest Frost sp. z o.o.\tKrotoszyńska 161\t63-400\tOstrów Wlkp\t6222697335\n"
)


def test_parse_skips_header():
    rows = parse_tsv(SAMPLE)
    assert [r["lp"] for r in rows] == ["1", "2", "3", "4", "5", "6"]
    assert rows[0]["short_name"] == "RAWO" and rows[0]["name"] == "HHD RAWO"


def test_import_rules(db, buyer):  # buyer = West Frost już w bazie
    report = import_contractors(db, parse_tsv(SAMPLE))
    db.commit()
    assert len(report.added) == 4
    assert report.skipped_duplicate == ["4. CalDrew Sp. z o.o. (NIP 5140335105)"]
    assert report.skipped_existing == ["6. West Frost sp. z o.o."]
    assert len(report.invalid_nip) == 1 and len(report.incomplete_address) == 1
    antonin = db.query(Contractor).filter_by(name="Nadleśnictwo Antonin").one()
    assert antonin.nip is None and "608-644-883" in antonin.notes
    assert db.query(Contractor).filter_by(short_name="RAWO").one().nip == "6220103797"
    # ponowny import nic nie dubluje
    again = import_contractors(db, parse_tsv(SAMPLE))
    assert again.added == []
