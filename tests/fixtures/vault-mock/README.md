# Wspólna atrapa vault (testy weryfikacyjne obu aplikacji)

Te same pliki leżą w dwóch repo i muszą być identyczne:

- `kedziu/google-vault` → `tests/fixtures/vault-mock/` (Apps Script: `tests/vmock.js`, `tests/verify.test.js`, w `npm test`)
- `kedziu/haft-faktury` → `tests/fixtures/vault-mock/` (kontener: `tests/vmock.py`, `tests/test_verify.py`, w `pytest`)

| Plik | Co zawiera |
|---|---|
| `vault.json` | Arkusze (vault-dom, vault-osobiste, vault-firma, vault-samolot, logbook, POT SP-AOX, Giełda › alokacja) i Dysk (`00-inbox` z zestawami wszystkich typów, `99-system` z `kontrahenci.json` i `gielda-wskazniki.json`). „Dziś” = `today`. Dane zmyślone. |
| `scenariusze.json` | Wejście i oczekiwany wynik, wspólne dla obu aplikacji: podatki do zapłaty, przeglądy, poczekalnia (lista i zatwierdzanie), Dodaj z plikiem (plan i zapis), loty, To-Do/To-Buy, wolne środki, status faktur, kontrahenci, wskaźniki, trening z poczekalni. Klucze `as` / `kontener` = różnica zamierzona. Sekcja `rozjazdy` opisuje znalezione różnice między aplikacjami. |

Format komórki: tekst | liczba | `{"date": "RRRR-MM-DD"}` | `{"time": "GG:MM"}` | `{"f": "=formuła", "d": "tekst wyświetlany"}`.
Arkusze udają polskie ustawienia: przecinek jako separator argumentów formuły daje `#ERROR!`. `formats` ustawia format
kolumny (`date`, `time`, `duration`) dla liczb wpisywanych przez aplikacje.

Atrapy podmieniają tylko warstwę Google (Apps Script: `SpreadsheetApp`/`DriveApp`/…; kontener: `app.services.google`),
więc testy przechodzą przez prawdziwy kod obu aplikacji i nic nie wychodzi do sieci.

**Zmiana danych lub scenariuszy = zmiana w obu repo naraz** (podnieś `wersja` w obu plikach), np. z katalogu nadrzędnego:

```
cp google-vault/tests/fixtures/vault-mock/*.json haft-faktury/tests/fixtures/vault-mock/
```
