import re

NIP_WEIGHTS = (6, 5, 7, 2, 3, 4, 5, 6, 7)


def normalize_nip(raw: str | None) -> str | None:
    if not raw:
        return None
    digits = re.sub(r"\D", "", raw.upper().removeprefix("PL"))
    return digits or None


def is_valid_nip(nip: str | None) -> bool:
    if not nip or not re.fullmatch(r"\d{10}", nip):
        return False
    checksum = sum(int(d) * w for d, w in zip(nip[:9], NIP_WEIGHTS)) % 11
    return checksum != 10 and checksum == int(nip[9])


def format_nrb(raw: str) -> str:
    """Numer rachunku w grupach jak na fakturze: 09 1140 2004 ..."""
    d = re.sub(r"\D", "", raw or "")
    if len(d) != 26:
        return raw or ""
    return d[:2] + " " + " ".join(d[i:i + 4] for i in range(2, 26, 4))
