"""Male pomoćne funkcije za tekst, datume i otvaranje datoteka (bez veze s Tkinterom)."""

import os
import re
import subprocess
import sys
import unicodedata
from datetime import datetime


def fold(s):
    """Mala slova bez kvačica (č→c, š→s, đ→d), razmaci → razmak. Dužina teksta ostaje ista,
    pa se točno zna na kojem je mjestu nešto pronađeno."""
    out = []
    for ch in s:
        if ch in "đĐ":
            out.append("d")
        elif ch.isspace():
            out.append(" ")
        else:
            out.append(unicodedata.normalize("NFD", ch)[0].lower()[:1])
    return "".join(out)


def parse_terms(query):
    """Riječi se traže odvojeno; ono što je pod navodnicima traži se kao cijela fraza."""
    terms = [fold(a or b).strip() for a, b in re.findall(r'"([^"]+)"|(\S+)', query)]
    return [t for t in terms if t]


def find_hits(folded, terms, span=300):
    """Pozicije u tekstu gdje se sve tražene riječi nalaze unutar `span` slova jedna od druge."""
    pos = [[m.start() for m in re.finditer(re.escape(t), folded)] for t in terms]
    if not terms or not all(pos):
        return []
    hits = []
    for p in pos[0]:
        if all(any(abs(q - p) <= span for q in lst) for lst in pos[1:]):
            if not hits or p - hits[-1] > span:
                hits.append(p)
    return hits


def split_people(text):
    """ "Marko Marković, Ana Marković" -> ["Marko Marković", "Ana Marković"] (zarez ili točka-zarez)."""
    return [n.strip() for n in re.split(r"[,;]", text or "") if n.strip()]


def fmt_date(iso):
    """2026-10-06 -> 06.10.2026. Neispravan datum (npr. iz starih podataka) vraća se nepromijenjen,
    umjesto da sruši prozor koji ga prikazuje."""
    try:
        return datetime.strptime(iso, "%Y-%m-%d").strftime("%d.%m.%Y")
    except (TypeError, ValueError):
        return iso or ""


def open_file(path):
    """Otvara datoteka u programu koji je na računalu podrazumijevan (npr. PDF u pregledaču)."""
    if sys.platform.startswith("win"):
        os.startfile(path)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path])  # ne čeka (ne blokira prozor)


DANI = ("ponedjeljak", "utorak", "srijeda", "četvrtak", "petak", "subota", "nedjelja")
MJESECI = (
    "siječnja",
    "veljače",
    "ožujka",
    "travnja",
    "svibnja",
    "lipnja",
    "srpnja",
    "kolovoza",
    "rujna",
    "listopada",
    "studenoga",
    "prosinca",
)


def hr_datum(d):
    """Datum riječima na hrvatskom, npr. "petak, 11. prosinca 2026."."""
    return f"{DANI[d.weekday()]}, {d.day}. {MJESECI[d.month - 1]} {d.year}."


def broj_unosa(n):
    """1 unos, 2 unosa, 5 unosa, 21 unos ..."""
    return f"{n} unos" if n % 10 == 1 and n % 100 != 11 else f"{n} unosa"
