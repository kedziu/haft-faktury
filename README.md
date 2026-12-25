# Faktury — Haft

Aplikacja do fakturowania dla działalności „Haft” (haft komputerowy, nadruki na odzieży).
FastAPI + SQLite + szablony HTML, PDF przez WeasyPrint. Model danych przygotowany pod KSeF 2.0 / FA(3).

## Co umie (faza 1)

- **Faktury VAT**: szkic → wystawienie. Numer (`FV 67/2026`) nadawany dopiero przy wystawieniu,
  atomowo i bez dziur. Licznik roczny, ustawiany w Ustawieniach (kontynuacja numeracji z poprzedniego programu).
- **Pozycje** ze stawkami 23 / 8 / 5 / 0 / zw. VAT w podsumowaniu liczony od sumy netto w stawce.
- **Płatności**: wpłaty częściowe, „opłacona w całości”, statusy: nieopłacona / częściowo / opłacona / po terminie.
- **Kontrahenci** z walidacją NIP i domyślnym MPP. Faktura zapisuje migawkę danych nabywcy i sprzedawcy,
  więc późniejsza zmiana kontrahenta nie zmienia wystawionych faktur.
- **PDF** w układzie obecnych faktur (oryginał / kopia), kwota słownie, logo z `data/logo.png`.
- **XML FA(3)** do pobrania dla wystawionej faktury (wersja robocza do walidacji z XSD).
- Wystawionych faktur nie można edytować ani usuwać.
- **Dom › To-Do / To-Buy**: dodawanie (priorytet low/normal/high, pierwszy wolny wiersz, aktywny duplikat to błąd), „Zrobione ✓” i „Przywróć” — jak w aplikacji vault.
- **Status faktur w vault**: po wystawieniu, przyjęciu przez KSeF i „Opłacona” kontener wpisuje w zakładce Faktury (vault-firma) kolumny „KSeF”, „Termin płatności” i „Zapłacono” (`services/sheet_status.py`; brakujące nagłówki dopisuje na końcu tabeli). Zaległe: `python -m app.cli sheet-status`.
- **Dane dla Apps Script (vault/99-system)**: `kontrahenci.json` (po dodaniu, edycji i archiwizacji kontrahenta) i `gielda-wskazniki.json` (po każdym odświeżeniu wskaźników: surowe serie, panele ze „stanem wg progów”, uwagi o danych) — `services/vault_export.py`; plik podmieniany w miejscu. Ręcznie: `python -m app.cli vault-export`. Apps Script pokazuje je w Firma › Kontrahenci i Giełda › Wskaźniki (tylko odczyt).
- **Faktury zakupowe → vault**: „Zapisz w vault” na fakturze zakupowej (albo `python -m app.cli purchases-to-vault --year 2026 [--dry-run]`) dopisuje wiersz w zakładce Faktury kosztowe z kolumną „KSeF” (bez dubli; istniejący wiersz tylko uzupełnia). „Opłacona” aktualizuje „Opłacone”, gdy wiersz już jest.
- **Giełda**: ręczna zmiana wolnych środków na karcie konta (wpłata, wypłata, ustaw saldo; brakująca waluta tworzy wiersz w `alokacja`) i „Sprawdź” ticker w formularzu nowej pozycji (notowanie z otwartych / watchlisty).
- **＋ Dodaj** (`/dodaj`, `app/services/vault_write.py` — port `plan_`/`commitApi` z aplikacji vault): wpis z plikiem PDF/JPG/PNG
  w Dokumentach, Zdrowiu, Rachunkach, Umowach i polisach, Auto, CRS, Ubezpieczeniu, Podatkach i Fakturach kosztowych. Zakładki,
  nagłówki, foldery i nazwy plików jak `TABS` w `Code.gs` (zmiana tam = zmiana tu). Zapis: plan → zgoda → upload do folderu
  obszaru (podfoldery zakładane w locie) → wiersz (miejsce wg sortowania, format z sąsiada, link `HYPERLINK` z `,` albo `;`)
  → weryfikacja odczytem; przy błędzie wgrany plik idzie do kosza. Odnowienia dokumentów i uzupełnianie pustych komórek jak w vault.
- **＋ Dodaj → ✈ Lot** (`/dodaj/lot`, `app/services/flight_write.py` — port `flightPlan_`/`flightCommitApi`): lot na koniec
  LOGBOOK (pierwszy wiersz po ostatnim z datą; „No.” i „Model” zostają, data/godziny jako liczby), dla SP-AOX także JourneyBook
  (kolumny po nagłówkach w wierszu „Column 1”, „time” i „total Time” formułami). Listy z `Settings` (B4:H), wartości domyślne
  (SE, Day, dowódca; SP-AOX → Acro), duplikat = data + rejestracja + start. Weryfikacja odczytem, przy błędzie wpisane komórki
  są czyszczone. Lot z poczekalni: „Uzupełnij i zatwierdź →” na karcie otwiera ten formularz z wartościami od agenta.
- **Osobiste › Zdrowie: BIO i Wyniki** (podsekcje obok Badań i Treningu) (`/osobiste?tab=bio`, `/osobiste?tab=wyniki`, `app/services/trening.py` — port `src/Trening.gs`, rysuje `app/static/zdrowie.js`):
  BIO = sen z fazami i liczbą wybudzeń, kroki, aktywne kalorie, czas treningów i masa ciała, Wyniki = ostatnie treningi dzień po dniu i lista ćwiczeń według partii z postępem i wykresem wybranego ćwiczenia; dane z zakładek BIO i Treningi
  w vault-osobiste (tylko odczyt). Zmiana liczenia albo wyglądu = w obu repo naraz (scenariusz `bio_treningi` w atrapie).
- **Plan treningu z minutnikiem** (Osobiste › Zdrowie › Trening, `/osobiste?tab=trening`, `app/services/plan_treningu.py` — port `src/Plan.gs`, widok `app/static/plan.js`):
  trener wgrywa do `00-inbox` JSON typu `plan-treningu` (instrukcja: google-vault `docs/grok-poczekalnia.md` 3.16), strona pokazuje plan, odhacza serie
  i odlicza przerwy, a „Zapisz w historii” dopisuje wykonane serie do zakładki Treningi (`trening_write`, `live=True`) i przenosi plan do `przetworzone`.
  Trwający trening jest w localStorage przeglądarki (przetrwa brak zasięgu). Blok `<plan>` jest ten sam co w `Index.html`; scenariusz `plan_treningu` w atrapie.
- **Zegarek → BIO i Treningi** (`app/services/health_sync.py`): codziennie o 7:00 i 21:00 (i po starcie, gdy przebieg przepadł)
  czyta pliki CSV z folderu „Health Sync” na Dysku. BIO: wiersz szukany po dacie, 3 ostatnie dni są poprawiane, w starszych
  uzupełniane tylko puste komórki (z aktywnymi kaloriami i wybudzeniami, gdy kolumny są w arkuszu); „Masa ciała (kg)” i własne uwagi zostają. Treningi: tylko bieżnia i rower („Kardio: …”), siłę
  dopisuje zadanie Claude z dziennika. Po udanym zapisie pliki starsze niż 5 dni i zastąpione pliki zbiorcze przechodzą do
  `Health Sync/archiwum/RRRR-MM` (nic nie jest kasowane). Ręcznie i podgląd: `python -m app.cli health-sync --dry-run`.
  Stan ostatniego przebiegu: `data/health_sync.json`, błąd widać na stronach BIO i Treningi.
- **Przeglądy** (`/dom/przeglad`, `/firma/przeglad`, `/osobiste/przeglad`, `app/services/overview.py` — port `domApi`,
  `firmaOverviewApi`, `osobisteApi`): kafelki i listy jak „📊 Przegląd” w aplikacji vault. **Uprawnienia** (`/samolot/uprawnienia`,
  `/firma/uprawnienia`): Dokumenty z obszarem samolot / firma. **Pulpit › Karty**: ukrywanie kart (w tej przeglądarce);
  ukryta karta „Do zatwierdzenia”, gdy coś czeka, daje pasek z „Pokaż kartę”.
- **Pulpit › Do zatwierdzenia** (`app/services/poczekalnia.py`): zestawy JSON od agentów (Grok, Gemini) z `vault/00-inbox`,
  ta sama skrzynka co w aplikacji vault (Apps Script). Zatwierdzane tutaj: To-Do i To-Buy (jak `todoAddApi`), typy z plikiem
  (rachunek, umowa, auto, faktura-firmowa, zdrowie, dokument, crs, ubezpieczenie — przez silnik „＋ Dodaj”, notatka
  `<baza>.md` kopiowana obok zapisanego PDF), podatki (same kwoty), **przelew** (PDF potwierdzenia przelewu ZUS / PIT / VAT →
  `02-firma/rozliczenia/RRRR/RRRR-MM_przelew_{zus|pit|vat}.pdf` i link w kolumnie „Plik ZUS/PIT/VAT” zakładki Podatki,
  `vault_write.tax_proof_commit`; gdy każda kwota okresu ma PDF, status = „zapłacone”; od 2026 brak PDF przy zapłaconym okresie
  to ostrzeżenie: spinacz przy kwotach (zielony = PDF jest, szary = brak) w /taxes i lista „Brak potwierdzeń przelewu” w Firma › Przegląd),
  licznik (`liczniki.add`), **trening** (`app/services/trening_write.py`, port `trn…` z `src/Trening.gs`: zakładka Treningi, tylko puste
  komórki; dla nowego ćwiczenia kolumnę wybiera się na karcie, scenariusz `trening_poczekalnia` w atrapie), lot (formularz „✈ Lot” z uzupełnianiem braków). Walidacja i dawne typy (`sp-aox`,
  `certyfikat`…) jak `pczValidate_`/`pczLegacy_`. Faktury wystawione zatwierdza się w Apps Script. Po zapisie zestaw idzie do
  `00-inbox/przetworzone`, „Odrzuć” → `00-inbox/odrzucone`.

## Wygląd (wspólny z aplikacją vault)

`app/static/style.css` ma te same zmienne kolorów, krój (systemowy) i wielkości co `src/Index.html` w google-vault; zasady są w jego `CLAUDE.md`, sekcja „Wygląd”. Zmiana wyglądu = w obu repo naraz. Strona nadpisuje w szablonie bloki `h1`, `sub` i `content`; pasek sekcji pod menu rysuje `base.html`, wspólne elementy (`search`, `refresh`, `days`, `tag`, `files`) są w `_macros.html`. Szeroka tabela zawsze w `<div class="tablewrap">` (pilnuje tego `tests/test_style.py`). Kwoty na stronach mają przecinek (filtry `pln`, `amt`), PDF faktury zostaje przy kropce (`money`).

## Testy weryfikacyjne (wspólne z aplikacją vault)

`tests/test_verify.py` sprawdza kontener na wspólnej atrapie vault `tests/fixtures/vault-mock/` (arkusze i Dysk w `vault.json`,
oczekiwane wyniki w `scenariusze.json`; `tests/vmock.py` podmienia `app.services.google`). Te same pliki i scenariusze
sprawdza Apps Script w repo google-vault (`tests/verify.test.js`), więc rozjazd między aplikacjami wychodzi w testach.
Zmiana atrapy = zmiana w obu repo naraz. Znane różnice: sekcja `rozjazdy` w `scenariusze.json`.

## Faza 2 — KSeF

1. Pobrać oficjalny XSD FA(3) → `app/ksef/schema/FA3.xsd`; test `test_fa3_xml_validates_against_xsd` zacznie działać.
2. Zaimplementować `app/ksef/client.py` (uwierzytelnienie tokenem, sesja online, szyfrowanie AES/RSA, status, UPO).
3. Testy na środowisku testowym KSeF, potem produkcja. Token tylko w `.env`.
4. Na PDF pojawi się numer KSeF i kod QR (`app/ksef/qr.py` już generuje link).

## Struktura

```
app/
  main.py            aplikacja, logowanie
  models.py          model danych (pola opisane nazwami FA(3))
  services/          kwoty, numeracja, słownie, NIP, PDF
  routers/           faktury, kontrahenci, ustawienia
  ksef/              FA(3) XML, QR, klient API (szkielet)
  templates/         widoki HTML + pdf/invoice.html
alembic/             migracje bazy
deploy/              systemd + skrypt instalacji
tests/               pytest
```

## Uruchomienie lokalnie

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
python -m app.cli hash-password      # wynik wklej do INVOICE_ADMIN_PASSWORD_HASH
alembic upgrade head
uvicorn app.main:app --reload
pytest
```

Wszystkie trzy aplikacje naraz (Apps Script, kontener, telefon) aktualizuje komenda `vault-update` (`deploy/update-all.sh`,
instalowana przez `install.sh`). Błąd jednej nie zatrzymuje pozostałych, na końcu jest podsumowanie. Aplikacja na telefon ma
osobne repo kedziu/vault-android: komenda pobiera z niego gotowy, podpisany APK do `/opt/vault-android`, kontener podaje go pod
`/android/vault.apk`, a telefon po otwarciu aplikacji sam proponuje instalację. Przy pierwszym uruchomieniu komenda tworzy klucz
do tego repo i pokazuje, gdzie go dodać.

## Serwer (LXC 102 „invoice”, 192.168.123.102)

Kod w `/opt/invoice`, usługa `invoice` (systemd), port 8000. Dane w `/opt/invoice/data` (baza, logo).

```bash
bash deploy/install.sh               # instalacja / aktualizacja
systemctl status invoice
journalctl -u invoice -f
.venv/bin/python -m app.cli set-series 2026 66   # następna faktura FV 67/2026
```

Migracje uruchamiają się automatycznie przy starcie usługi.

## Do zrobienia

- Backup: harmonogram vzdump dla LXC 102 + kopia `data/invoice.db` poza serwer
- Dostęp dla rodziców: Tailscale (zalecane) albo reverse proxy z HTTPS (`INVOICE_SESSION_HTTPS_ONLY=true`)
- Korekty faktur (RodzajFaktury KOR), wysyłka PDF mailem, pobieranie danych z GUS po NIP
