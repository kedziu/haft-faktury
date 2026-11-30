"""Kurs średni NBP (tabela A) z ostatniego dnia roboczego poprzedzającego datę sprzedaży.

API: https://api.nbp.pl/api/exchangerates/rates/a/{waluta}/{od}/{do}/?format=json
Zakres obejmuje 10 dni wstecz, żeby przeskoczyć weekendy i święta; bierzemy ostatni wpis przed datą sprzedaży.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

API = "https://api.nbp.pl/api/exchangerates/rates/a/{code}/{start}/{end}/?format=json"


class NbpError(Exception):
    pass


@dataclass
class NbpRate:
    rate: Decimal
    table_no: str
    effective: date

    @property
    def note(self) -> str:
        return f"Kurs NBP {self.table_no} z {self.effective.strftime('%d.%m.%Y')}"


def pick_rate(payload: dict, sale_date: date) -> NbpRate:
    """Ostatni kurs z datą obowiązywania wcześniejszą niż data sprzedaży."""
    rates = [r for r in payload.get("rates", []) if date.fromisoformat(r["effectiveDate"]) < sale_date]
    if not rates:
        raise NbpError("NBP nie zwrócił kursu sprzed tej daty.")
    r = max(rates, key=lambda x: x["effectiveDate"])
    return NbpRate(Decimal(str(r["mid"])), r["no"], date.fromisoformat(r["effectiveDate"]))


def fetch_rate(currency: str, sale_date: date, timeout: float = 8.0) -> NbpRate:
    code = currency.lower()
    if code == "pln":
        raise NbpError("Dla PLN nie ma kursu.")
    url = API.format(code=code, start=(sale_date - timedelta(days=10)).isoformat(),
                     end=(sale_date - timedelta(days=1)).isoformat())
    last: Exception | None = None
    for attempt in range(3):  # chwilowe problemy z DNS/siecią zdarzają się w LXC — ponów
        try:
            with urllib.request.urlopen(url, timeout=timeout) as resp:
                payload = json.load(resp)
            return pick_rate(payload, sale_date)
        except urllib.error.HTTPError as e:
            raise NbpError(f"NBP: brak kursu {currency.upper()} w tym okresie (HTTP {e.code}).") from e
        except (urllib.error.URLError, TimeoutError, ValueError, OSError) as e:
            last = e
            time.sleep(1.0 * (attempt + 1))
    raise NbpError(f"Nie udało się połączyć z NBP: {last}")
