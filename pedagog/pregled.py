"""Tablični pregled cijele baze: odaberite tablicu, filtriraj (npr. po vrtiću i skupini), traži i sortiraj."""

import tkinter as tk
from datetime import datetime
from tkinter import ttk

from .baza import PREGLEDI, SKRBNISTVO, ULOGE_OSOBLJA, ULOGE_TIMA, VRSTE_SKUPINE
from .config import BG, TEXT
from .pomocne import fold

SVE = "(sve)"
OZNAKE_FILTERA = {
    "objekt": "Vrtić",
    "skupina": "Skupina",
    "rjesenje": "Rješenje",
    "rastavljeni": "Rastavljeni roditelji",
    "skrbnistvo": "Skrbništvo",
    "uloga": "Uloga",
    "vrsta": "Vrsta",
    "tip": "Tip",
    "status": "Status",
    "datum_od": "Od (GGGG-MM-DD)",
    "datum_do": "Do (GGGG-MM-DD)",
}
DATUMSKI_FILTERI = ("datum_od", "datum_do")
FILTERA_U_REDU = 4  # toliko filtera u jednom redu
ZEBRA = "#fdf1f5"  # svaki drugi red u tablici


def _obrnuto(rjecnik):
    """{ključ: naziv} -> opcije za padajući meni {naziv: ključ}."""
    return {naziv: kljuc for kljuc, naziv in rjecnik.items()}


def _kljuc_sortiranja(tekst):
    """Brojevi se sortiraju kao brojevi, ostalo po abecedi (bez obzira na kvačice)."""
    try:
        return 0, float(tekst), ""
    except ValueError:
        return 1, 0, fold(tekst)


class PregledWindow(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Baza podataka – tablični pregled")
        self.geometry("1200x700")
        self.minsize(900, 520)
        self.configure(bg=BG)
        self.izbor = {}  # zadnji odabrani filteri: ključ -> prikazani tekst
        self.polja = {}  # ključ filtera -> (StringVar, mapa opcija ili None za datum)
        self.sortiranje = None  # (indeks kolone, opadajuće)

        tk.Label(self, text="Baza podataka – tablični pregled", bg=BG, fg=TEXT, font=("Segoe UI", 18, "bold")).pack(
            pady=(12, 4)
        )
        gore = tk.Frame(self, bg=BG)
        gore.pack(fill="x", padx=14, pady=(4, 2))
        tk.Label(gore, text="Tablica:", bg=BG, fg=TEXT).pack(side="left")
        self.pregled = tk.StringVar(value=next(iter(PREGLEDI)))
        izbor = ttk.Combobox(gore, textvariable=self.pregled, values=list(PREGLEDI), state="readonly", width=26)
        izbor.pack(side="left", padx=8)
        izbor.bind("<<ComboboxSelected>>", lambda e: self.promijeni_pregled())
        tk.Label(gore, text="Traži:", bg=BG, fg=TEXT).pack(side="left", padx=(18, 4))
        self.trazi = tk.StringVar()
        self.trazi.trace_add("write", lambda *a: self.prikazi())
        tk.Entry(gore, textvariable=self.trazi, width=26, relief="flat").pack(side="left")
        app.btn(gore, "Poništi filtere", self.ponisti, "#fcdce1", side="left")

        self.filteri = tk.Frame(self, bg=BG)
        self.filteri.pack(fill="x", padx=14, pady=(4, 6))

        okvir = tk.Frame(self, bg=BG)
        okvir.pack(fill="both", expand=True, padx=14, pady=(2, 4))
        self.tree = ttk.Treeview(okvir, show="headings", selectmode="browse")
        sy = ttk.Scrollbar(okvir, orient="vertical", command=self.tree.yview)
        sx = ttk.Scrollbar(okvir, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        sy.grid(row=0, column=1, sticky="ns")
        sx.grid(row=1, column=0, sticky="ew")
        okvir.rowconfigure(0, weight=1)
        okvir.columnconfigure(0, weight=1)
        self.tree.tag_configure("zebra", background=ZEBRA)

        self.status = tk.Label(self, bg=BG, fg=TEXT, font=("Segoe UI", 10, "bold"))
        self.status.pack(pady=(0, 10))
        self.bind("<Escape>", lambda e: self.destroy())
        self.promijeni_pregled()

    # ------------------------------------------------------------------ filteri
    def _opcije(self, kljuc):
        """Opcije padajućeg menija za filter: {prikazani tekst: vrijednost u bazi}."""
        db, pregled = self.app.db, self.pregled.get()
        opcije = {SVE: ""}
        if kljuc == "objekt":
            opcije.update({o["naziv"]: o["id"] for o in db.objekti()})
        elif kljuc == "skupina":
            objekt = self.vrijednost("objekt")
            for s in db.sve_skupine():
                if objekt in ("", None) or s["objekt_id"] == objekt:
                    opcije[s["naziv"] if objekt not in ("", None) else f'{s["objekt"]} – {s["naziv"]}'] = s["id"]
        elif kljuc in ("rjesenje", "rastavljeni"):
            opcije.update({"Da": 1, "Ne": 0})
        elif kljuc == "skrbnistvo":
            opcije.update(_obrnuto(SKRBNISTVO))
        elif kljuc == "vrsta":
            opcije.update(_obrnuto(VRSTE_SKUPINE))
        elif kljuc == "uloga":
            if pregled == "Stručni tim":
                opcije.update(_obrnuto(ULOGE_TIMA))
            elif pregled == "Kontakti":
                opcije.update({k["role"]: k["role"] for k in db.contacts() if k["role"]})
            else:
                opcije.update(_obrnuto(ULOGE_OSOBLJA))
        elif kljuc == "tip":
            opcije.update({t: t for t in db.types()})
        elif kljuc == "status":
            opcije.update({s: s for s in db.statuses()})
        return opcije

    def vrijednost(self, kljuc):
        """Izabrana vrijednost filtera (ono što ide u upit) ili None ako filter nije prikazan."""
        if kljuc not in self.polja:
            return None
        var, opcije = self.polja[kljuc]
        if opcije is None:  # datum: slobodan tekst, mora biti ispravan
            tekst = var.get().strip()
            try:
                datetime.strptime(tekst, "%Y-%m-%d")
                return tekst
            except ValueError:
                return ""
        return opcije.get(var.get(), "")

    def gradi_filtere(self):
        """Pravi polja za filtere koje odabrani pregled podržava (i vraća ranije izbore ako su još moguće).
        Svaki filter je naslov iznad polja; filteri se slažu u redove da se ništa ne odreže."""
        for w in self.filteri.winfo_children():
            w.destroy()
        self.polja = {}
        for n, kljuc in enumerate(PREGLEDI[self.pregled.get()]["filteri"]):
            okvir = tk.Frame(self.filteri, bg=BG)
            okvir.grid(row=n // FILTERA_U_REDU, column=n % FILTERA_U_REDU, sticky="w", padx=(0, 18), pady=2)
            tk.Label(okvir, text=OZNAKE_FILTERA[kljuc], bg=BG, fg=TEXT).pack(anchor="w")
            var = tk.StringVar(value=self.izbor.get(kljuc, SVE if kljuc not in DATUMSKI_FILTERI else ""))
            if kljuc in DATUMSKI_FILTERI:
                self.polja[kljuc] = (var, None)
                var.trace_add("write", lambda *a: self.prikazi())
                tk.Entry(okvir, textvariable=var, width=18, relief="flat").pack(anchor="w", ipady=2)
                continue
            self.polja[kljuc] = (var, self._opcije(kljuc))
            if var.get() not in self.polja[kljuc][1]:
                var.set(SVE)
            box = ttk.Combobox(okvir, textvariable=var, values=list(self.polja[kljuc][1]), state="readonly", width=22)
            box.pack(anchor="w")
            box.bind("<<ComboboxSelected>>", lambda e, k=kljuc: self.na_promjenu_filtera(k))

    def na_promjenu_filtera(self, kljuc):
        self.izbor[kljuc] = self.polja[kljuc][0].get()
        if kljuc == "objekt" and "skupina" in self.polja:  # skupine zavise od odabranog vrtića
            self.izbor["skupina"] = SVE
            self.gradi_filtere()
        self.prikazi()

    def ponisti(self):
        self.izbor = {}
        self.trazi.set("")
        self.gradi_filtere()
        self.prikazi()

    # ------------------------------------------------------------------ tablica
    def promijeni_pregled(self):
        self.sortiranje = None
        self.izbor = {k: v for k, v in self.izbor.items() if k in PREGLEDI[self.pregled.get()]["filteri"]}
        kolone = PREGLEDI[self.pregled.get()]["kolone"]
        ids = tuple(f"c{i}" for i in range(len(kolone)))
        self.tree.configure(columns=ids)
        for i, (naslov, _o) in enumerate(kolone):
            self.tree.heading(ids[i], anchor="w", text=naslov, command=lambda i=i: self.sortiraj(i))
            sirina = 105
            if naslov in ("Bilješke", "Što sam radila"):
                sirina = 300
            elif naslov in ("Osobe", "Primarni skrbnik", "Dijete", "Osoba", "Uz dijete"):
                sirina = 200
            self.tree.column(ids[i], width=sirina, minwidth=60, anchor="w")
        self.gradi_filtere()
        self.prikazi()

    def osvjezi(self):
        """Poziva se kad se prozor ponovno otvori: podaci su se u međuvremenu mogli promijeniti."""
        self.gradi_filtere()
        self.prikazi()

    def sortiraj(self, indeks):
        opadajuce = bool(self.sortiranje and self.sortiranje[0] == indeks and not self.sortiranje[1])
        self.sortiranje = (indeks, opadajuce)
        self.prikazi()

    def prikazi(self):
        filteri = {k: self.vrijednost(k) for k in self.polja}
        redovi, ukupno = self.app.db.tabela(self.pregled.get(), filteri, self.trazi.get())
        if self.sortiranje:
            i, opadajuce = self.sortiranje
            redovi.sort(key=lambda r: _kljuc_sortiranja(r[i]), reverse=opadajuce)
        self.tree.delete(*self.tree.get_children())
        for n, red in enumerate(redovi):
            self.tree.insert("", "end", values=red, tags=("zebra",) if n % 2 else ())
        self.status.config(text=f"Prikazano {len(redovi)} od {ukupno} redova")
