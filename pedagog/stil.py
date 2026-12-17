"""Zajednički izgled prozora: fontovi, naslovi, polja, tablice i dijalozi.

Boje su u config.py, a gumbi (`App.btn`) i stil tablica (`App.style_setup`) u aplikacija.py."""

import tkinter as tk
from tkinter import ttk

from .config import BG, CARD, TEXT

FONT_NASLOV = ("Segoe UI", 18, "bold")  # naslov prozora
FONT_ODJELJAK = ("Segoe UI", 11, "bold")  # naslov dijela prozora
FONT_TEKST = ("Segoe UI", 11)  # velika polja za pisanje i čitanje
SVIJETLO = "#806b79"  # pomoćni tekst
KURSOR = "#000000"  # treptajuća linija u poljima za pisanje
GOTOVO = "#b8a3af"  # gotove stavke u tablicama


def polja_za_unos(root):
    """Boje polja i treptajuće linije (kursora). Bez toga ih određuje sustav: uz tamni izgled na Macu linija je
    bijela, pa se na bijelom polju ne vidi. Poziva se prije prvog prozora, jer vrijedi samo za nova polja."""
    for vrsta in ("Entry", "Text"):
        for opcija, vrijednost in (
            ("background", CARD), ("foreground", TEXT), ("insertBackground", KURSOR), ("insertWidth", 2)
        ):  # fmt: skip
            root.option_add(f"*{vrsta}.{opcija}", vrijednost)
    root.option_add("*Entry.readonlyBackground", CARD)
    root.option_add("*Entry.disabledBackground", BG)
    for vrsta in ("TEntry", "TCombobox"):
        ttk.Style(root).configure(vrsta, insertcolor=KURSOR, insertwidth=2)


def naslov_prozora(parent, tekst):
    tk.Label(parent, text=tekst, bg=BG, fg=TEXT, font=FONT_NASLOV).pack(pady=(12, 2))


def odjeljak(parent, tekst=""):
    return tk.Label(parent, text=tekst, bg=BG, fg=TEXT, font=FONT_ODJELJAK)


def tablica(parent, cols, heads, widths, height=6, **kw):
    """Tablica s klizačem; vraća (tablica, okvir koji treba postaviti)."""
    frame = tk.Frame(parent, bg=BG)
    tree = ttk.Treeview(frame, **{"columns": cols, "show": "headings", "selectmode": "browse", "height": height, **kw})
    for c, h, w in zip(cols, heads, widths):
        tree.heading(c, anchor="w", text=h)
        tree.column(c, width=w, minwidth=50, anchor="w")
    sb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=sb.set)
    tree.pack(side="left", fill="both", expand=True)
    sb.pack(side="right", fill="y")
    return tree, frame


def dijalog(parent, title):
    d = tk.Toplevel(parent)
    d.title(title)
    d.configure(bg=BG, padx=20, pady=16)
    d.transient(parent)
    d.columnconfigure(1, weight=1)
    d.bind("<Escape>", lambda e: d.destroy())
    d.grab_set()
    return d


def oznaka(d, row, label, sticky="w"):
    tk.Label(d, text=label, bg=BG, fg=TEXT).grid(row=row, column=0, sticky=sticky, padx=(0, 12), pady=5)


def polje(d, row, label, var, width=34):
    oznaka(d, row, label)
    e = ttk.Entry(d, textvariable=var, width=width)
    e.grid(row=row, column=1, sticky="ew", pady=5)
    return e


def izbornik(d, row, label, var, values):
    oznaka(d, row, label)
    c = ttk.Combobox(d, textvariable=var, values=values, state="readonly", width=32)
    c.grid(row=row, column=1, sticky="ew", pady=5)
    return c


def tekst_polje(parent, klasa=tk.Text, **kw):
    """Veliko polje za tekst s klizačem; vraća (polje, okvir koji treba postaviti)."""
    frame = tk.Frame(parent, bg=BG)
    sb = tk.Scrollbar(frame)
    sb.pack(side="right", fill="y")
    t = klasa(
        frame,
        **{"wrap": "word", "relief": "flat", "bg": CARD, "fg": TEXT, "font": FONT_TEKST, "padx": 8, "pady": 6, **kw},
        yscrollcommand=sb.set,
    )
    t.pack(side="left", fill="both", expand=True)
    sb.config(command=t.yview)
    return t, frame


def slika_kvacice(ukljuceno):
    """Kućica 16x16 nacrtana u kodu: isti izgled na svakom sustavu, bez dodatnih datoteka."""
    slika = tk.PhotoImage(width=16, height=16)
    slika.put(TEXT, to=(0, 0, 16, 16))
    slika.put(CARD, to=(1, 1, 15, 15))
    if ukljuceno:
        for x, y in ((3, 7), (4, 8), (5, 9), (6, 10), (7, 9), (8, 8), (9, 7), (10, 6), (11, 5), (12, 4)):
            slika.put(TEXT, to=(x, y, x + 1, y + 3))
    return slika
