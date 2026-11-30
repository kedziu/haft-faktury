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
    """Numer rachunku w grupach jak na fakturze: PL 09 1140 2004 ... [EUR] — prefiks kraju i dopisek zostają."""
    m = re.match(r"^\s*([A-Za-z]{2})?\s*([\d\s]+)(\S.*)?$", raw or "")
    d = re.sub(r"\D", "", m.group(2)) if m else ""
    if not m or len(d) != 26:
        return raw or ""
    out = d[:2] + " " + " ".join(d[i:i + 4] for i in range(2, 26, 4))
    if m.group(1):
        out = m.group(1).upper() + " " + out
    if m.group(3):
        out += " " + m.group(3)
    return out
