"""Odabir datuma iz malog kalendara (bez dodatnih paketa, pa radi i u .exe verziji)."""

import calendar
import tkinter as tk
from datetime import date
from tkinter import ttk

from .config import BG, CARD, SEL, TEXT
from .pomocne import fmt_date
from .stil import FONT_ODJELJAK, SVIJETLO, dijalog

MJESECI = (
    "Siječanj", "Veljača", "Ožujak", "Travanj", "Svibanj", "Lipanj",
    "Srpanj", "Kolovoz", "Rujan", "Listopad", "Studeni", "Prosinac",
)  # fmt: skip


def hr_kratko(iso):
    """2026-12-04 -> 04.12.2026. (prazno ostaje prazno)"""
    return fmt_date(iso) + "." if iso else ""


class Kalendar:
    """Kalendar uz zadano mjesto. `gotovo` se poziva s datumom GGGG-MM-DD, ili s "" za uklanjanje datuma.
    `mjesto` je (x, gornji rub, donji rub) polja na zaslonu."""

    def __init__(self, app, roditelj, iso, gotovo, mjesto, moze_prazno=True):
        self.gotovo = gotovo
        prethodni = roditelj.grab_current()  # dijalog iz kojeg je otvoren
        self.w = w = dijalog(roditelj.winfo_toplevel(), "Odabir datuma")
        w.withdraw()
        w.resizable(False, False)
        try:
            self.odabran = date.fromisoformat(iso or "")
        except ValueError:
            self.odabran = None
        d = self.odabran or date.today()
        self.godina, self.mjesec = d.year, d.month

        vrh = tk.Frame(w, bg=BG)
        vrh.pack(fill="x")
        app.btn(vrh, "◀", lambda: self.pomakni(-1), "#fcdce1")
        app.btn(vrh, "▶", lambda: self.pomakni(1), "#fcdce1", side="right")
        self.naslov = tk.Label(vrh, bg=BG, fg=TEXT, font=FONT_ODJELJAK)
        self.naslov.pack(fill="x", expand=True)
        self.mreza = tk.Frame(w, bg=BG)
        self.mreza.pack(pady=8)
        dno = tk.Frame(w, bg=BG)
        dno.pack(fill="x")
        app.btn(dno, "Danas", lambda: self.odaberi(date.today().isoformat()), "#ffe6bb")
        if moze_prazno:
            app.btn(dno, "Ukloni datum", lambda: self.odaberi(""), "#fcdce1", side="right")
        self.crtaj()

        w.bind("<Escape>", lambda e: w.destroy() or "break")
        w.bind("<Left>", lambda e: self.pomakni(-1))
        w.bind("<Right>", lambda e: self.pomakni(1))
        if prethodni is not None:
            w.bind("<Destroy>", lambda e: e.widget is w and prethodni.winfo_exists() and prethodni.grab_set())
        w.update_idletasks()
        x, gore, dolje = mjesto
        x = min(x, w.winfo_screenwidth() - w.winfo_reqwidth() - 10)
        y = dolje + 2
        if y + w.winfo_reqheight() > w.winfo_screenheight() - 70:  # nema mjesta ispod: iznad polja
            y = gore - w.winfo_reqheight() - 34
        w.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        w.deiconify()
        w.focus_set()

    def crtaj(self):
        self.naslov.config(text=f"{MJESECI[self.mjesec - 1]} {self.godina}.")
        for x in self.mreza.winfo_children():
            x.destroy()
        for c, dan in enumerate(("Po", "Ut", "Sr", "Če", "Pe", "Su", "Ne")):
            tk.Label(self.mreza, text=dan, bg=BG, fg=SVIJETLO, width=4).grid(row=0, column=c)
        for r, tjedan in enumerate(calendar.Calendar().monthdatescalendar(self.godina, self.mjesec), start=1):
            for c, d in enumerate(tjedan):
                bg = SEL if d == self.odabran else "#c4dfe5" if d == date.today() else CARD
                fg = TEXT if d.month == self.mjesec else SVIJETLO
                dan = tk.Label(self.mreza, text=d.day, width=4, pady=4, bg=bg, fg=fg, cursor="hand2")
                dan.grid(row=r, column=c, padx=1, pady=1)
                dan.bind("<Button-1>", lambda e, d=d: self.odaberi(d.isoformat()))

    def pomakni(self, n):
        g, m = divmod(self.godina * 12 + self.mjesec - 1 + n, 12)
        if 1900 <= g <= 2200:
            self.godina, self.mjesec = g, m + 1
            self.crtaj()

    def odaberi(self, iso):
        self.w.destroy()
        self.gotovo(iso)


class DatumPolje(tk.Frame):
    """Polje s datumom i gumb koji otvara kalendar. Vrijednost (`iso`) je GGGG-MM-DD ili ""."""

    def __init__(self, app, parent, iso="", moze_prazno=True):
        super().__init__(parent, bg=BG)
        self.app, self.moze_prazno = app, moze_prazno
        self.prikaz = tk.StringVar(self)
        self.e = ttk.Entry(self, textvariable=self.prikaz, width=14, state="readonly")
        self.e.pack(side="left")
        self.e.bind("<Button-1>", lambda e: self.otvori())
        app.btn(self, "Odaberi", self.otvori, "#e9ecce")
        self.postavi(iso)

    def postavi(self, iso):
        self.iso = iso or ""
        self.prikaz.set(hr_kratko(self.iso))

    def otvori(self):
        y = self.e.winfo_rooty()
        mjesto = (self.e.winfo_rootx(), y, y + self.e.winfo_height())
        self.kalendar = Kalendar(self.app, self, self.iso, self.postavi, mjesto, self.moze_prazno)
