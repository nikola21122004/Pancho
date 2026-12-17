"""Prozor „Plan i program stažiranja“: statistika, četiri faze sa zadacima i stručne obveze.

Stranica se gradi kad se prvi put otvori, a zatim se ponovno koristi (StaziranjeWindow.stranice)."""

import re
import sys
import tkinter as tk
from datetime import date, datetime
from tkinter import filedialog, messagebox, ttk

from . import stil
from .baza import TRI_POLJA, VRSTE_RADA
from .config import BG, CARD, TEXT, TRASH_DAYS
from .esej import VELICINA, VELICINE, OblikovanoPolje, izgled, u_pdf, u_word
from .kalendar import DatumPolje, Kalendar, hr_kratko
from .pomocne import fold, open_file

NASLOV = "Plan i program stažiranja"
AUTOSPREMANJE_MS = 30_000
NAZIVI_POLJA = {"planiranje": "Planiranje", "provedba": "Provedba", "vrednovanje": "Vrednovanje"}


def postotak(gotovih, ukupno):
    """Zaokruženo naniže: 100 % piše tek kad je zaista sve gotovo."""
    return 100 * gotovih // ukupno if ukupno else 0


def x_od_y(gotovih, ukupno):
    return f"{gotovih} od {ukupno} zadataka gotovo"


def broj_rijeci(tekst):
    return len(tekst.split())


def hr_vrijeme(zapis):
    """2026-12-15 14:05 -> 15.12.2026. 14:05"""
    return f"{hr_kratko(zapis[:10])} {zapis[11:16]}" if zapis else "–"


def stanje_plana(provedbi, vrednovanja):
    """Npr. "2 provedbe, 1 vrednovanje"."""

    def oblik(n, jedan, dva, pet):
        if n % 10 == 1 and n % 100 != 11:
            return f"{n} {jedan}"
        return f"{n} {dva if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else pet}"

    p = oblik(provedbi, "provedba", "provedbe", "provedbi")
    return f'{p}, {oblik(vrednovanja, "vrednovanje", "vrednovanja", "vrednovanja")}'


def natpis(parent, tekst="", **kw):
    return tk.Label(parent, **{"text": tekst, "bg": BG, "fg": TEXT, "anchor": "w", **kw})


class Stranica(tk.Frame):
    """Sadržaj desno od bočne trake. `spremi` se poziva i pri odlasku sa stranice i pri zatvaranju prozora."""

    def __init__(self, prozor):
        super().__init__(prozor.sadrzaj, bg=BG)
        self.prozor, self.app, self.db = prozor, prozor.app, prozor.app.db

    def spremi(self):
        pass

    def autospremi(self):
        pass

    def na_prikaz(self):
        """Poziva se svaki put kad se stranica otvori."""

    def osvjezi(self):
        """Podaci su promijenjeni izvan stranice (vraćanje iz koša)."""


# ----------------------------------------------------------------------
# Statistika
# ----------------------------------------------------------------------
class StatistikaStranica(Stranica):
    def __init__(self, prozor):
        super().__init__(prozor)
        stil.odjeljak(self, "Statistika").pack(anchor="w")
        mreza = tk.Frame(self, bg=BG)
        mreza.pack(fill="x", pady=(4, 10))
        mreza.columnconfigure(1, weight=1)
        self.redci = {}  # id faze (None = ukupno) -> (traka, postotak, tekst)
        for r, (fid, ime) in enumerate([(None, "Ukupno"), *((i, f["oznaka"]) for i, f in prozor.faze.items())]):
            natpis(mreza, ime).grid(row=r, column=0, sticky="w", padx=(0, 12), pady=4)
            traka = ttk.Progressbar(mreza, maximum=100)
            traka.grid(row=r, column=1, sticky="ew", pady=4)
            p = natpis(mreza, font=("Segoe UI", 10, "bold"), width=6, anchor="e")
            p.grid(row=r, column=2, padx=8)
            t = natpis(mreza, width=24)
            t.grid(row=r, column=3)
            self.redci[fid] = (traka, p, t)
            self.osvjezi_redak(fid)
        self.naslovi, self.popisi = [], []
        for _ in range(2):
            n = stil.odjeljak(self)
            n.pack(anchor="w", pady=(6, 4))
            tree, okvir = stil.tablica(self, ("tekst", "faza", "rok"), ("Zadatak", "Faza", "Rok"), (640, 90, 110), 5)
            for c in ("faza", "rok"):
                tree.column(c, stretch=False)
            okvir.pack(fill="both", expand=True)
            tree.bind("<<TreeviewSelect>>", self.otvori_zadatak)
            self.naslovi.append(n)
            self.popisi.append(tree)
        self.popisi[0].tag_configure("isteklo", background="#ffe6bb")

    def osvjezi_redak(self, fid):
        g, u = self.prozor.zbroj(fid)
        for w, opcije in zip(
            self.redci[fid], ({"value": postotak(g, u)}, {"text": f"{postotak(g, u)} %"}, {"text": x_od_y(g, u)})
        ):
            w.config(**opcije)

    def na_prikaz(self):
        """Popisi rokova čitaju se ponovno samo ako se nešto promijenilo ili je počeo novi dan."""
        if self.prozor.rokovi_vrijede == date.today():
            return
        self.prozor.rokovi_vrijede = date.today()
        for tree, n, ime, zadaci in zip(
            self.popisi, self.naslovi, ("Prošao rok", "Uskoro (sljedećih 14 dana)"), self.db.rokovi(date.today())
        ):
            n.config(text=f"{ime}: {len(zadaci)}")
            tree.delete(*tree.get_children())
            for z in zadaci:
                tree.insert(
                    "",
                    "end",
                    iid=f'{z["faza_id"]}:{z["id"]}',
                    values=(" ".join(z["tekst"].split()), z["oznaka"], hr_kratko(z["rok"])),
                    tags=("isteklo",),
                )

    def otvori_zadatak(self, e):
        sel = e.widget.selection()
        if sel:
            e.widget.selection_remove(*sel)  # da isti zadatak reagira i na sljedeći klik
            faza, zadatak = sel[0].split(":")
            self.prozor.otvori(f"faza{faza}")
            self.prozor.stranica.odaberi(zadatak)


# ----------------------------------------------------------------------
# Faza
# ----------------------------------------------------------------------
class FazaStranica(Stranica):
    """Popis zadataka. Lijeva tablica (kvačica i tekst) i desna (datumi) imaju iste retke i pomiču se zajedno:
    Tk boji i precrtava samo cijele retke, a precrtati treba samo tekst i istaknuti samo rok."""

    def __init__(self, prozor, faza_id):
        super().__init__(prozor)
        self.faza_id = faza_id
        self.naziv = stil.odjeljak(self)
        self.naziv.pack(anchor="w")
        self.razdoblje = natpis(self)
        self.razdoblje.pack(anchor="w", pady=(2, 4))
        napredak = tk.Frame(self, bg=BG)
        napredak.pack(fill="x")
        self.gotovo_tekst = natpis(napredak, font=("Segoe UI", 10, "bold"))
        self.gotovo_tekst.pack(side="right", padx=(12, 0))
        self.traka = ttk.Progressbar(napredak, maximum=100)
        self.traka.pack(side="left", fill="x", expand=True)

        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x", pady=8)
        self.app.btn(bar, "Dodaj zadatak", self.zadatak_dijalog, "#cde9dc")
        self.app.btn(bar, "Uredi", self.uredi)
        self.app.btn(bar, "Izbriši", self.obrisi, "#fcdce1")
        self.app.btn(bar, "Uredi fazu", self.faza_dijalog, "#ffe6bb", side="right")

        self.opis = natpis(self, fg=stil.SVIJETLO, justify="left")
        self.opis.pack(side="bottom", fill="x", pady=(6, 0))
        self.bind("<Configure>", lambda e: self.opis.config(wraplength=max(e.width - 10, 200)))
        okvir = tk.Frame(self, bg=BG)
        okvir.pack(fill="both", expand=True)
        self.desno, d = stil.tablica(okvir, ("rok", "zavrseno"), ("Rok", "Završeno"), (120, 120))
        d.pack(side="right", fill="y")
        self.tree = ttk.Treeview(okvir, columns=("tekst",), selectmode="browse", height=6)
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.heading("#0", text="Gotovo", anchor="w")
        self.tree.column("#0", width=76, minwidth=76, stretch=False)
        self.tree.heading("tekst", text="Zadatak", anchor="w")
        self.tree.column("tekst", width=500, anchor="w")
        klizac = next(w for w in d.winfo_children() if isinstance(w, ttk.Scrollbar))
        self.tree.configure(yscrollcommand=lambda a, b: self.desno.yview_moveto(a))
        self.desno.configure(yscrollcommand=lambda a, b: (klizac.set(a, b), self.tree.yview_moveto(a)))
        for t in (self.tree, self.desno):
            t.tag_configure("grupa", background="#f0d9ef", font=("Segoe UI", 10, "bold"))
            t.bind("<<TreeviewSelect>>", self.na_odabir)
            t.bind("<Double-1>", self.na_dvoklik)
            t.bind("<space>", lambda e: self.prebaci() or "break")
            t.bind("<Return>", lambda e: self.uredi())
            t.bind("<Delete>", lambda e: self.obrisi())
        self.tree.tag_configure("gotovo", foreground=stil.GOTOVO, font=("Segoe UI", 10, "overstrike"))
        self.desno.tag_configure("gotovo", foreground=stil.GOTOVO)
        self.desno.tag_configure("isteklo", background="#ffe6bb")
        self.tree.bind("<Button-1>", self.na_klik)
        self.desno.bind("<ButtonRelease-1>", self.na_datum)
        self.zadnji_dan = None

    # ------------------------------------------------------------------ prikaz
    def na_prikaz(self):
        if self.zadnji_dan != date.today():  # prvi put, ili je u međuvremenu nekom zadatku prošao rok
            self.popuni()

    def popuni(self, odaberi=None):
        self.zadnji_dan = date.today()
        pomak = self.tree.yview()[0]
        odaberi = odaberi or self.odabrano()
        self.zadaci = {str(z["id"]): z for z in self.db.zadaci(self.faza_id)}
        grupe = {}
        for zid, z in self.zadaci.items():
            grupe.setdefault(z["grupa"], []).append(zid)
        self.grupe = list(grupe)
        for t in (self.tree, self.desno):
            t.delete(*t.get_children())
        for n, (grupa, ids) in enumerate(grupe.items()):
            self.tree.insert("", "end", iid=f"g{n}", values=(grupa,), tags=("grupa",))
            self.desno.insert("", "end", iid=f"g{n}", tags=("grupa",))
            for zid in ids:
                self.tree.insert("", "end", iid=zid)
                self.desno.insert("", "end", iid=zid)
                self.osvjezi_zadatak(zid)
        self.tree.yview_moveto(pomak)
        if odaberi and str(odaberi) in self.zadaci:
            self.odaberi(str(odaberi))
        else:
            self.na_odabir()
        self.osvjezi_napredak()

    def osvjezi_zadatak(self, zid):
        z = self.zadaci[zid]
        gotovo = bool(z["gotovo"])
        isteklo = z["rok"] and not gotovo and z["rok"] < date.today().isoformat()
        oznake = ("gotovo",) if gotovo else ("isteklo",) if isteklo else ()
        self.tree.item(zid, image=self.prozor.kvacice[gotovo], values=(" ".join(z["tekst"].split()),), tags=oznake)
        self.desno.item(zid, values=(hr_kratko(z["rok"]) or "Odaberi…", hr_kratko(z["zavrseno"])), tags=oznake)

    def osvjezi_napredak(self):
        f = self.prozor.faze[self.faza_id]
        self.naziv.config(text=f'{f["oznaka"]} – {f["naziv"]}')
        self.razdoblje.config(text=f'Razdoblje: {hr_kratko(f["datum_od"])} – {hr_kratko(f["datum_do"])}')
        self.traka.config(value=postotak(f["gotovih"], f["ukupno"]))
        self.gotovo_tekst.config(text=x_od_y(f["gotovih"], f["ukupno"]))

    def odabrano(self):
        """Id odabranog zadatka kao tekst, ili None (ništa ili podnaslov grupe)."""
        sel = self.tree.selection()
        return sel[0] if sel and sel[0] in self.zadaci else None

    def odaberi(self, zid):
        if zid in self.zadaci:
            self.tree.selection_set(zid)
            self.tree.see(zid)
            self.na_odabir()

    def na_odabir(self, e=None):
        izvor = e.widget if e else self.tree
        drugi = self.desno if izvor is self.tree else self.tree
        if izvor.selection() != drugi.selection():
            drugi.selection_set(izvor.selection())
        zid = self.odabrano()
        self.opis.config(
            text=self.zadaci[zid]["tekst"]
            if zid
            else "Kliknite kućicu kad je zadatak gotov. Klikom na rok ili datum završetka otvara se kalendar."
        )

    # ------------------------------------------------------------------ miš
    def na_klik(self, e):
        zid = self.tree.identify_row(e.y)
        if zid in self.zadaci and self.tree.identify_column(e.x) == "#0" and self.tree.identify_region(e.x, e.y) != "heading":
            self.tree.selection_set(zid)
            self.prebaci()
            return "break"

    def na_dvoklik(self, e):
        if e.widget is self.tree and self.tree.identify_column(e.x) != "#0" and self.tree.identify_row(e.y) in self.zadaci:
            self.uredi()
        return "break"

    def na_datum(self, e):
        zid, stupac = self.desno.identify_row(e.y), self.desno.identify_column(e.x)
        if zid not in self.zadaci or self.desno.identify_region(e.x, e.y) != "cell":
            return
        kljuc = "rok" if stupac == "#1" else "zavrseno"
        z = self.zadaci[zid]
        if kljuc == "zavrseno" and not z["gotovo"]:
            return  # datum završetka ima samo gotov zadatak
        x, y, _w, h = self.desno.bbox(zid, kljuc)
        x, y = x + self.desno.winfo_rootx(), y + self.desno.winfo_rooty()

        def gotovo(iso):
            (self.db.set_rok if kljuc == "rok" else self.db.set_zavrseno)(int(zid), iso)
            z[kljuc] = iso or None
            self.osvjezi_zadatak(zid)
            self.prozor.promjena(self.faza_id)

        self.kalendar = Kalendar(self.app, self, z[kljuc], gotovo, (x, y, y + h))

    # ------------------------------------------------------------------ radnje
    def prebaci(self):
        zid = self.odabrano()
        if zid:
            z = self.zadaci[zid]
            z["gotovo"] = 0 if z["gotovo"] else 1
            z["zavrseno"] = self.db.oznaci_zadatak(int(zid), z["gotovo"])
            self.osvjezi_zadatak(zid)
            self.prozor.promjena(self.faza_id, gotovih=1 if z["gotovo"] else -1)

    def _trazi_odabir(self):
        zid = self.odabrano()
        if zid is None:
            messagebox.showinfo(NASLOV, "Odaberite zadatak.", parent=self.prozor)
        return zid

    def uredi(self):
        zid = self._trazi_odabir()
        if zid:
            self.zadatak_dijalog(zid)

    def obrisi(self):
        zid = self._trazi_odabir()
        if zid and messagebox.askyesno(
            "Izbriši zadatak", f'Izbrisati zadatak?\n\n{self.zadaci[zid]["tekst"]}', parent=self.prozor
        ):
            self.db.delete_zadatak(int(zid))
            self.prozor.promjena(self.faza_id, gotovih=-self.zadaci[zid]["gotovo"], ukupno=-1)
            self.popuni()

    def zadatak_dijalog(self, zid=None):
        z = self.zadaci[zid] if zid else {}
        d = stil.dijalog(self.prozor, "Uredi zadatak" if zid else "Novi zadatak")
        grupa = tk.StringVar(value=z.get("grupa") or "Pripravnica")
        stil.izbornik(d, 0, "Grupa", grupa, self.grupe).config(state="normal")  # može se upisati i nova grupa
        stil.oznaka(d, 1, "Zadatak *", "nw")
        tekst, okvir = stil.tekst_polje(d, width=60, height=5)
        tekst.insert("1.0", z.get("tekst", ""))
        okvir.grid(row=1, column=1, sticky="nsew", pady=5)
        stil.oznaka(d, 2, "Rok")
        rok = DatumPolje(self.app, d, z.get("rok"))
        rok.grid(row=2, column=1, sticky="w", pady=5)

        def ok():
            t, g = " ".join(tekst.get("1.0", "end").split()), grupa.get().strip()
            if not t or not g:
                return messagebox.showerror(NASLOV, "Upišite grupu i tekst zadatka.", parent=d)
            novi = self.db.save_zadatak(self.faza_id, g, t, rok.iso, int(zid) if zid else None)
            d.destroy()
            self.prozor.promjena(self.faza_id, ukupno=0 if zid else 1)
            self.popuni(novi)

        self.prozor.gumbi_dijaloga(d, 3, ok)
        tekst.focus_set()

    def faza_dijalog(self):
        f = self.prozor.faze[self.faza_id]
        d = stil.dijalog(self.prozor, f'Uredi fazu – {f["oznaka"]}')
        naziv = tk.StringVar(value=f["naziv"])
        prvo = stil.polje(d, 0, "Naziv *", naziv, 70)
        datumi = []
        for r, (tekst, kljuc) in enumerate((("Početak", "datum_od"), ("Završetak", "datum_do")), start=1):
            stil.oznaka(d, r, tekst)
            datumi.append(DatumPolje(self.app, d, f[kljuc], moze_prazno=False))
            datumi[-1].grid(row=r, column=1, sticky="w", pady=5)

        def ok():
            n, (od, do) = naziv.get().strip(), (x.iso for x in datumi)
            if not n:
                return messagebox.showerror(NASLOV, "Upišite naziv faze.", parent=d)
            if od > do:
                return messagebox.showerror(NASLOV, "Početak faze mora biti prije završetka.", parent=d)
            self.db.save_faza(self.faza_id, n, od, do)
            f.update(naziv=n, datum_od=od, datum_do=do)
            d.destroy()
            self.prozor.promjena(self.faza_id)

        self.prozor.gumbi_dijaloga(d, 3, ok)
        prvo.focus_set()


# ----------------------------------------------------------------------
# Istraživački rad: plan -> provedbe -> vrednovanje
# ----------------------------------------------------------------------
class IstrazivackiStranica(Stranica):
    UVLAKE = {"plan": 0, "provedba": 40, "vrednovanje": 80}
    BOJE = {"plan": "#cde9dc", "provedba": "#ffe6bb", "vrednovanje": "#c4dfe5"}

    def __init__(self, prozor):
        super().__init__(prozor)
        d = self.db.istrazivacki_rad()
        self.pid = None
        self.naslov = stil.odjeljak(self)
        self.naslov.pack(anchor="w")
        vrh = tk.Frame(self, bg=BG)
        vrh.pack(fill="x", pady=(4, 8))
        vrh.columnconfigure(1, weight=1)
        stil.oznaka(vrh, 0, "Vrsta rada")
        self.vrsta = tk.StringVar(self, value=d["vrsta"])
        red = tk.Frame(vrh, bg=BG)
        red.grid(row=0, column=1, sticky="w")
        for kljuc, tekst in VRSTE_RADA.items():
            tk.Radiobutton(
                red, text=tekst, value=kljuc, variable=self.vrsta, command=self.spremi,
                bg=BG, fg=TEXT, activebackground=BG, selectcolor=CARD, highlightthickness=0,
            ).pack(side="left", padx=(0, 18))  # fmt: skip
        self.tema = tk.StringVar(self, value=d["tema"])
        e = stil.polje(vrh, 1, "Tema", self.tema)
        for dogadjaj in ("<FocusOut>", "<Return>"):
            e.bind(dogadjaj, lambda ev: self.spremi())

        tijelo = tk.Frame(self, bg=BG)
        tijelo.pack(fill="both", expand=True)
        lijevo = tk.Frame(tijelo, bg=BG)
        lijevo.pack(side="left", fill="y", padx=(0, 10))
        stil.odjeljak(lijevo, "Planovi").pack(anchor="w")
        bar = tk.Frame(lijevo, bg=BG)
        bar.pack(side="bottom", anchor="w", pady=(6, 0))
        self.app.btn(bar, "Dodaj plan", self.plan_dijalog, "#cde9dc")
        self.tree, okvir = stil.tablica(lijevo, ("naslov", "stanje"), ("Plan", "Stanje"), (180, 190))
        okvir.pack(fill="both", expand=True, pady=(4, 0))
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.na_odabir())
        self.tree.bind("<Double-1>", lambda e: self.tree.identify_row(e.y) and self.uredi_plan())

        self.pregled, okvir = stil.tekst_polje(tijelo, width=40, state="disabled", cursor="arrow")
        okvir.pack(side="left", fill="both", expand=True)
        for vrsta, uvlaka in self.UVLAKE.items():
            zajednicko = {"lmargin1": uvlaka + 8, "lmargin2": uvlaka + 8, "rmargin": 8}
            self.pregled.tag_configure(
                vrsta, **zajednicko, background=self.BOJE[vrsta], lmargincolor=CARD, font=stil.FONT_ODJELJAK,
                spacing1=4, spacing3=4,
            )  # fmt: skip
            self.pregled.tag_configure(vrsta + "_info", **zajednicko, foreground=stil.SVIJETLO, font=("Segoe UI", 10), spacing1=4)
            self.pregled.tag_configure(vrsta + "_tekst", **zajednicko, spacing1=2)
            self.pregled.tag_configure(vrsta + "_gumbi", **zajednicko, spacing1=6, spacing3=12)
        self._naslov()
        self.spremljeno = self.vrijednosti()
        self.osvjezi()

    # ------------------------------------------------------------------ vrsta i tema
    def _naslov(self):
        self.naslov.config(text=VRSTE_RADA[self.vrsta.get()])

    def vrijednosti(self):
        return self.vrsta.get(), self.tema.get().strip()

    def spremi(self):
        v = self.vrijednosti()
        if v != self.spremljeno:
            self.db.save_istrazivacki_rad(*v)
            self.spremljeno = v
            self._naslov()
            self.prozor.spremi_na_disk()

    # ------------------------------------------------------------------ prikaz
    def osvjezi(self, odaberi=None):
        planovi = self.db.planovi()
        ids = [p["id"] for p in planovi]
        self.tree.delete(*self.tree.get_children())
        for p in planovi:
            self.tree.insert(
                "", "end", iid=str(p["id"]), values=(p["naslov"], stanje_plana(p["provedbi"], p["vrednovanja"]))
            )
        ostaje = self.pid in ids and odaberi in (None, self.pid)
        self.pid = odaberi or (self.pid if ostaje else ids[0] if ids else None)
        if self.pid:
            self.tree.selection_set(str(self.pid))
            self.tree.see(str(self.pid))
        self.crtaj(zadrzi_mjesto=ostaje)

    def na_odabir(self):
        sel = self.tree.selection()
        if sel and int(sel[0]) != self.pid:
            self.pid = int(sel[0])
            self.crtaj()

    def crtaj(self, zadrzi_mjesto=False):
        """Odabrani plan, ispod njega uvučene provedbe, a ispod svake još dublje njezino vrednovanje."""
        t = self.pregled
        pomak = t.yview()[0] if zadrzi_mjesto else 0
        t.config(state="normal")
        t.delete("1.0", "end")
        if self.pid is None:
            t.insert("end", "Još nema planova. Kliknite „Dodaj plan“.", "plan_info")
        else:
            p = self.db.get_plan(self.pid)
            self._dio(
                "plan", f'Plan: {p["naslov"]}', f'Uneseno: {hr_vrijeme(p["uneseno"])}', p["tekst"],
                ("Dodaj provedbu", lambda: self.provedba_dijalog(p["id"]), "#cde9dc"),
                ("Uredi", self.uredi_plan, "#f0d9ef"),
                ("Izbriši", lambda: self.obrisi_plan(p), "#fcdce1"),
            )  # fmt: skip
            for n, r in enumerate(p["provedbe"], start=1):
                v = r["vrednovanje"]
                gumbi = [
                    ("Uredi", lambda r=r: self.provedba_dijalog(p["id"], r), "#f0d9ef"),
                    ("Izbriši", lambda r=r: self.obrisi_provedbu(r), "#fcdce1"),
                ]
                if v is None:
                    gumbi.insert(0, ("Dodaj vrednovanje", lambda r=r: self.vrednovanje_dijalog(r["id"]), "#cde9dc"))
                datum = f'Datum provedbe: {hr_kratko(r["datum"]) or "nije upisan"}  ·  '
                self._dio("provedba", f"Provedba {n}", datum + f'Uneseno: {hr_vrijeme(r["uneseno"])}', r["tekst"], *gumbi)
                if v:
                    self._dio(
                        "vrednovanje", f"Vrednovanje provedbe {n}", f'Uneseno: {hr_vrijeme(v["uneseno"])}', v["tekst"],
                        ("Uredi", lambda r=r, v=v: self.vrednovanje_dijalog(r["id"], v), "#f0d9ef"),
                        ("Izbriši", lambda v=v: self.obrisi_vrednovanje(v), "#fcdce1"),
                    )  # fmt: skip
        t.config(state="disabled")
        t.yview_moveto(pomak)

    def _dio(self, vrsta, naslov, info, tekst, *gumbi):
        t = self.pregled
        t.insert("end", naslov + "\n", vrsta, info + "\n", vrsta + "_info")
        if tekst:
            t.insert("end", tekst + "\n", vrsta + "_tekst")
        bar = tk.Frame(t, bg=CARD)
        for naziv, radnja, boja in gumbi:
            self.app.btn(bar, naziv, radnja, boja)
        pocetak = t.index("end-1c")
        t.window_create("end", window=bar)
        t.insert("end", "\n")
        t.tag_add(vrsta + "_gumbi", pocetak, "end-1c")

    # ------------------------------------------------------------------ unos i izmjena
    def _dijalog(self, naziv, tekst, spremi, naslov=None, datum=None, obvezan_tekst=True):
        """Prozor za plan (naslov), provedbu (datum) ili vrednovanje (samo tekst). `spremi` prima rječnik."""
        d = stil.dijalog(self.prozor, naziv)
        d.geometry("780x560")
        d.minsize(520, 400)
        d.rowconfigure(1, weight=1)
        naslov_var, datum_polje = tk.StringVar(value=naslov or ""), None
        if naslov is not None:
            prvo = stil.polje(d, 0, "Naslov *", naslov_var)
        if datum is not None:
            stil.oznaka(d, 0, "Datum provedbe")
            datum_polje = DatumPolje(self.app, d, datum)
            datum_polje.grid(row=0, column=1, sticky="w", pady=5)
        stil.oznaka(d, 1, "Tekst *" if obvezan_tekst else "Tekst", "nw")
        polje, okvir = stil.tekst_polje(d, width=40, height=8, undo=True)
        polje.insert("1.0", tekst)
        polje.edit_reset()
        okvir.grid(row=1, column=1, sticky="nsew", pady=5)

        def vrijednosti():
            return {
                "naslov": naslov_var.get().strip(),
                "datum": datum_polje.iso if datum_polje else "",
                "tekst": polje.get("1.0", "end-1c"),
            }

        pocetno = vrijednosti()

        def zatvori():
            self.prozor.nedovrseno = None
            d.destroy()

        def odustani():
            if vrijednosti() == pocetno or messagebox.askyesno(
                naziv, "Upisane promjene nisu spremljene. Odbaciti ih?", parent=d
            ):
                zatvori()

        def ok():
            v = vrijednosti()
            if naslov is not None and not v["naslov"]:
                return messagebox.showerror(naziv, "Upišite naslov.", parent=d)
            if obvezan_tekst and not v["tekst"].strip():
                return messagebox.showerror(naziv, "Upišite tekst.", parent=d)
            zatvori()
            spremi(v)
            self.prozor.spremi_na_disk()

        def prije_zakljucavanja():
            """Aplikacija se zaključava dok je prozor otvoren: upisano se sprema umjesto da se izgubi."""
            v = vrijednosti()
            if v != pocetno:
                spremi(dict(v, naslov=v["naslov"] or "(bez naslova)"))
                self.prozor.spremi_na_disk()

        self.prozor.nedovrseno = prije_zakljucavanja
        self.prozor.gumbi_dijaloga(d, 2, ok, odustani)
        d.protocol("WM_DELETE_WINDOW", odustani)
        d.bind("<Escape>", lambda e: odustani())
        for tipka in ("<Control-Return>", "<Command-Return>") if sys.platform == "darwin" else ("<Control-Return>",):
            d.bind(tipka, lambda e: ok())
            polje.bind(tipka, lambda e: ok() or "break")
        (prvo if naslov == "" else polje).focus_set()

    def plan_dijalog(self, p=None):
        def spremi(v):
            self.osvjezi(self.db.save_plan(v["naslov"], v["tekst"], p["id"] if p else None))

        self._dijalog(
            "Uredi plan" if p else "Novi plan", p["tekst"] if p else "", spremi, naslov=p["naslov"] if p else "",
            obvezan_tekst=False,
        )  # fmt: skip

    def uredi_plan(self):
        self.plan_dijalog(self.db.get_plan(self.pid))

    def provedba_dijalog(self, plan_id, r=None):
        def spremi(v):
            self.db.save_provedba(plan_id, v["tekst"], v["datum"], r["id"] if r else None)
            self.osvjezi()

        datum = (r["datum"] or "") if r else date.today().isoformat()
        self._dijalog("Uredi provedbu" if r else "Nova provedba", r["tekst"] if r else "", spremi, datum=datum)

    def vrednovanje_dijalog(self, provedba_id, v=None):
        def spremi(x):
            self.db.save_vrednovanje(provedba_id, x["tekst"], v["id"] if v else None)
            self.osvjezi()

        self._dijalog("Uredi vrednovanje" if v else "Novo vrednovanje", v["tekst"] if v else "", spremi)

    # ------------------------------------------------------------------ brisanje
    def obrisi_plan(self, p):
        vrednovanja = sum(1 for r in p["provedbe"] if r["vrednovanje"])
        if messagebox.askyesno(
            "Izbriši plan",
            f'Premjestiti plan „{p["naslov"]}“ u koš za smeće?\n\nS njim se brišu i vezani unosi: '
            f'{stanje_plana(len(p["provedbe"]), vrednovanja)}. Sve možete vratiti u roku od {TRASH_DAYS} dana.',
            parent=self.prozor,
        ):
            self.db.delete_plan(p["id"])
            self.osvjezi()
            self.prozor.spremi_na_disk()
            self.app.refresh_trash_window()

    def obrisi_provedbu(self, r):
        dodatak = " Briše se i njezino vrednovanje." if r["vrednovanje"] else ""
        if messagebox.askyesno(
            "Izbriši provedbu", f"Izbrisati provedbu?{dodatak} Ovo se ne može poništiti.", parent=self.prozor
        ):
            self.db.delete_provedba(r["id"])
            self.osvjezi()
            self.prozor.spremi_na_disk()

    def obrisi_vrednovanje(self, v):
        if messagebox.askyesno(
            "Izbriši vrednovanje", "Izbrisati vrednovanje? Ovo se ne može poništiti.", parent=self.prozor
        ):
            self.db.delete_vrednovanje(v["id"])
            self.osvjezi()
            self.prozor.spremi_na_disk()


# ----------------------------------------------------------------------
# Stručni aktivi
# ----------------------------------------------------------------------
class AktiviStranica(Stranica):
    def __init__(self, prozor):
        super().__init__(prozor)
        self.aid, self.spremljeno = None, None
        stil.odjeljak(self, "Stručni aktiv").pack(anchor="w")
        self.tree, okvir = stil.tablica(
            self, ("tema", "datum"), ("Naziv / tema", "Datum održavanja"), (600, 150), 4
        )
        self.tree.column("datum", stretch=False)
        okvir.pack(fill="x", pady=(4, 0))
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.na_odabir())
        bar = tk.Frame(self, bg=BG)
        bar.pack(anchor="w", pady=(6, 0))
        self.app.btn(bar, "Dodaj aktiv", self.dodaj, "#cde9dc")
        self.app.btn(bar, "Izbriši", self.obrisi, "#fcdce1")

        self.obrazac = tk.Frame(self, bg=BG)
        vrh = tk.Frame(self.obrazac, bg=BG)
        vrh.pack(fill="x", pady=(8, 4))
        vrh.columnconfigure(1, weight=1)
        self.tema = tk.StringVar(self)
        self.tema_polje = stil.polje(vrh, 0, "Naziv / tema", self.tema)
        stil.oznaka(vrh, 1, "Datum održavanja")
        self.datum = DatumPolje(self.app, vrh)
        self.datum.grid(row=1, column=1, sticky="w", pady=5)
        dno = tk.Frame(self.obrazac, bg=BG)
        dno.pack(side="bottom", fill="x", pady=(8, 0))
        self.app.btn(dno, "Spremi", self.spremi_gumb, "#cde9dc")
        self.stanje = natpis(dno, fg=stil.SVIJETLO)
        self.stanje.pack(side="left", padx=10)
        mreza = tk.Frame(self.obrazac, bg=BG)
        mreza.pack(fill="both", expand=True)
        mreza.rowconfigure(1, weight=1)
        self.polja, self.vremena = {}, {}
        for c, p in enumerate(TRI_POLJA):
            razmak = (0, 0 if c == 2 else 10)
            mreza.columnconfigure(c, weight=1, uniform="polja")
            stil.odjeljak(mreza, NAZIVI_POLJA[p]).grid(row=0, column=c, sticky="w")
            self.polja[p], okvir = stil.tekst_polje(mreza, width=20, height=5, undo=True)
            okvir.grid(row=1, column=c, sticky="nsew", padx=razmak, pady=4)
            self.vremena[p] = natpis(mreza, fg=stil.SVIJETLO)
            self.vremena[p].grid(row=2, column=c, sticky="w")
        self.osvjezi()

    def osvjezi(self, odaberi=None):
        """Ponovno puni popis. Otvoreni aktiv ostaje odabran (bez diranja teksta koji se upravo piše)."""
        aktivi = self.db.aktivi()
        self.tree.delete(*self.tree.get_children())
        for a in aktivi:
            self.tree.insert("", "end", iid=str(a["id"]), values=(a["tema"] or "(bez teme)", hr_kratko(a["datum"])))
        ids = [a["id"] for a in aktivi]
        cilj = odaberi if odaberi in ids else self.aid if self.aid in ids else (ids[0] if ids else None)
        if cilj is None:
            self.aid = None
            self.obrazac.pack_forget()
            return
        self.obrazac.pack(fill="both", expand=True)
        self.tree.selection_set(str(cilj))
        self.tree.see(str(cilj))
        if cilj != self.aid:
            self._ucitaj(next(a for a in aktivi if a["id"] == cilj))

    def _ucitaj(self, a):
        self.aid = a["id"]
        self.tema.set(a["tema"])
        self.datum.postavi(a["datum"])
        for p, polje in self.polja.items():
            polje.delete("1.0", "end")
            polje.insert("1.0", a[p])
            polje.edit_reset()
        self._vremena(a)
        self.stanje.config(text="")
        self.spremljeno = self.vrijednosti()

    def _vremena(self, a):
        for p, n in self.vremena.items():
            n.config(text="Zadnja izmjena: " + hr_vrijeme(a[p + "_izmjena"]))

    def na_odabir(self):
        sel = self.tree.selection()
        if sel and int(sel[0]) != self.aid:
            novi = int(sel[0])
            self.spremi()  # tekst prethodnog aktiva se ne gubi
            self.osvjezi(novi)

    def vrijednosti(self):
        return {
            "tema": self.tema.get().strip(),
            "datum": self.datum.iso or None,
            **{p: polje.get("1.0", "end-1c") for p, polje in self.polja.items()},
        }

    def spremi(self):
        if self.aid is None or (v := self.vrijednosti()) == self.spremljeno:
            return
        self.db.save_aktiv(self.aid, v)
        self.spremljeno = v
        self._vremena(next(a for a in self.db.aktivi() if a["id"] == self.aid))
        self.prozor.spremi_na_disk()

    def spremi_gumb(self):
        if self.aid is not None:
            self.spremi()
            self.prozor.ponovi_neuspjelo()
            self.osvjezi()
            self.stanje.config(text=self.prozor.stanje_spremanja())

    def dodaj(self):
        self.spremi()
        self.osvjezi(self.db.add_aktiv())
        self.prozor.spremi_na_disk()
        self.tema_polje.focus_set()

    def obrisi(self):
        if self.aid is None:
            return messagebox.showinfo(NASLOV, "Odaberite aktiv.", parent=self.prozor)
        if messagebox.askyesno(
            "Izbriši aktiv",
            f"Premjestiti aktiv „{self.tema.get().strip() or '(bez teme)'}“ u koš za smeće?\n"
            f"Možete ga vratiti u roku od {TRASH_DAYS} dana.",
            parent=self.prozor,
        ):
            self.spremi()
            self.db.delete_aktiv(self.aid)
            self.aid = None
            self.osvjezi()
            self.prozor.spremi_na_disk()
            self.app.refresh_trash_window()


# ----------------------------------------------------------------------
# Ogledni esej
# ----------------------------------------------------------------------
class EsejStranica(Stranica):
    OBLICI = (("b", "Podebljano"), ("i", "Kurziv"), ("u", "Podcrtano"), ("h", "Podnaslov"))

    def __init__(self, prozor):
        super().__init__(prozor)
        self.eid, self.spremljeno = None, None
        stil.odjeljak(self, "Ogledni esej").pack(anchor="w")
        self.tree, okvir = stil.tablica(
            self, ("tema", "rijeci", "izmjena"), ("Tema", "Broj riječi", "Zadnja izmjena"), (550, 100, 150), 3
        )
        for c in ("rijeci", "izmjena"):
            self.tree.column(c, stretch=False)
        okvir.pack(fill="x", pady=(4, 0))
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.na_odabir())
        bar = tk.Frame(self, bg=BG)
        bar.pack(anchor="w", pady=(6, 0))
        self.app.btn(bar, "Dodaj esej", self.dodaj, "#cde9dc")
        self.app.btn(bar, "Izbriši", self.obrisi, "#fcdce1")

        self.obrazac = tk.Frame(self, bg=BG)
        vrh = tk.Frame(self.obrazac, bg=BG)
        vrh.pack(fill="x", pady=4)
        vrh.columnconfigure(1, weight=1)
        self.tema = tk.StringVar(self)
        self.tema_polje = stil.polje(vrh, 0, "Tema", self.tema)
        alati = tk.Frame(self.obrazac, bg=BG)
        alati.pack(fill="x", pady=(0, 4))
        dno = tk.Frame(self.obrazac, bg=BG)
        dno.pack(side="bottom", fill="x", pady=(6, 0))
        self.app.btn(dno, "Spremi", self.spremi_gumb, "#cde9dc")
        self.app.btn(dno, "Spremi kao PDF", lambda: self.izvezi("pdf"), "#ffe6bb")
        self.app.btn(dno, "Spremi kao Word", lambda: self.izvezi("docx"), "#c4dfe5")
        self.rijeci = natpis(dno, font=("Segoe UI", 10, "bold"))
        self.rijeci.pack(side="left", padx=10)
        self.stanje = natpis(dno, fg=stil.SVIJETLO)
        self.stanje.pack(side="right")
        self.tekst, okvir = stil.tekst_polje(
            self.obrazac, klasa=OblikovanoPolje, width=40, height=8, font=(stil.FONT_TEKST[0], VELICINA)
        )
        okvir.pack(fill="both", expand=True)
        self._gradi_alate(alati)
        self.tekst.bind("<<Modified>>", self._broji)
        self.osvjezi()

    def _gradi_alate(self, alati):
        self.ukljuceno = {}
        for slovo, naziv in self.OBLICI:
            self.ukljuceno[slovo] = tk.BooleanVar(self)
            tk.Checkbutton(
                alati, text=naziv, variable=self.ukljuceno[slovo], command=lambda s=slovo: self._oblikuj(s),
                bg=BG, fg=TEXT, activebackground=BG, selectcolor=CARD, takefocus=False,
            ).pack(side="left", padx=(0, 10))  # fmt: skip
        natpis(alati, "Veličina slova").pack(side="left", padx=(6, 6))
        self.velicina = tk.StringVar(self)
        izbor = ttk.Combobox(alati, textvariable=self.velicina, values=VELICINE, state="readonly", width=4)
        izbor.pack(side="left")
        izbor.bind("<<ComboboxSelected>>", self._na_velicinu)
        self.app.btn(alati, "Ukloni oblikovanje", self._ocisti, side=None).pack(side="left", padx=(14, 0))
        mod = "Command" if sys.platform == "darwin" else "Control"
        for slovo in "biu":
            for x in (slovo, slovo.upper()):  # i uz uključen Caps Lock
                self.tekst.bind(f"<{mod}-{x}>", lambda e, s=slovo: self._oblikuj(s))
        for dogadjaj in ("<<Stil>>", "<<Selection>>"):
            self.tekst.bind(dogadjaj, self._stanje_alata)

    def _stanje_alata(self, _e=None):
        for slovo, var in self.ukljuceno.items():
            var.set(self.tekst.ima(slovo))
        self.velicina.set(izgled(self.tekst.stil)[3])

    def _oblikuj(self, slovo):
        self.tekst.prebaci(slovo)
        self._stanje_alata()
        self.tekst.focus_set()
        return "break"

    def _na_velicinu(self, _e):
        self.tekst.velicina(int(self.velicina.get()))
        self.tekst.focus_set()

    def _ocisti(self):
        self.tekst.ocisti()
        self._stanje_alata()
        self.tekst.focus_set()

    def _broji(self, _e=None):
        self.rijeci.config(text=f'Broj riječi: {broj_rijeci(self.tekst.get("1.0", "end-1c"))}')
        self.tekst.edit_modified(False)  # da se događaj javi i pri sljedećoj promjeni

    # ------------------------------------------------------------------ popis
    @staticmethod
    def _redak(e):
        return e["tema"] or "(bez teme)", broj_rijeci(e["tekst"]), hr_vrijeme(e["izmjena"])

    def osvjezi(self, odaberi=None):
        """Ponovno puni popis. Otvoreni esej ostaje odabran (bez diranja teksta koji se upravo piše)."""
        eseji = {e["id"]: e for e in self.db.eseji()}
        self.tree.delete(*self.tree.get_children())
        for i, e in eseji.items():
            self.tree.insert("", "end", iid=str(i), values=self._redak(e))
        cilj = next((i for i in (odaberi, self.eid, *eseji) if i in eseji), None)
        if cilj is None:
            self.eid = None
            self.obrazac.pack_forget()
            return
        self.obrazac.pack(fill="both", expand=True)
        self.tree.selection_set(str(cilj))
        self.tree.see(str(cilj))
        if cilj != self.eid:
            e = eseji[cilj]
            self.eid = cilj
            self.tema.set(e["tema"])
            self.tekst.postavi(e["tekst"], e["oblik"])
            self._broji()
            self.stanje.config(text="")
            self.spremljeno = self.vrijednosti()

    def na_odabir(self):
        sel = self.tree.selection()
        if sel and int(sel[0]) != self.eid:
            novi = int(sel[0])
            self.spremi()  # tekst prethodnog eseja se ne gubi
            self.osvjezi(novi)

    def vrijednosti(self):
        return self.tema.get().strip(), *self.tekst.uzmi()

    def dodaj(self):
        self.spremi()
        self.osvjezi(self.db.add_esej())
        self.prozor.spremi_na_disk()
        self.tema_polje.focus_set()

    def obrisi(self):
        if self.eid is None:
            return messagebox.showinfo(NASLOV, "Odaberite esej.", parent=self.prozor)
        if messagebox.askyesno(
            "Izbriši esej",
            f"Premjestiti esej „{self.tema.get().strip() or '(bez teme)'}“ u koš za smeće?\n"
            f"Možete ga vratiti u roku od {TRASH_DAYS} dana.",
            parent=self.prozor,
        ):
            self.spremi()
            self.db.delete_esej(self.eid)
            self.eid = None
            self.osvjezi()
            self.prozor.spremi_na_disk()
            self.app.refresh_trash_window()

    # ------------------------------------------------------------------ spremanje i izvoz
    def spremi(self):
        if self.eid is None or (v := self.vrijednosti()) == self.spremljeno:
            return
        self.db.save_esej(self.eid, *v)
        self.spremljeno = v
        self.tree.item(str(self.eid), values=self._redak(next(e for e in self.db.eseji() if e["id"] == self.eid)))
        self.prozor.spremi_na_disk()
        self.stanje.config(text=self.prozor.stanje_spremanja())

    autospremi = spremi

    def spremi_gumb(self):  # i Ctrl+S
        if self.eid is not None:
            self.spremi()
            self.prozor.ponovi_neuspjelo()
            self.stanje.config(text=self.prozor.stanje_spremanja())

    def izvezi(self, vrsta):
        self.spremi()
        tema, tekst, oblik = self.vrijednosti()
        if not tekst.strip():
            return messagebox.showinfo(NASLOV, "Esej je prazan.", parent=self.prozor)
        naziv = {"pdf": "PDF", "docx": "Word"}[vrsta]
        putanja = filedialog.asksaveasfilename(
            parent=self.prozor,
            title=f"Spremi esej kao {naziv}",
            defaultextension="." + vrsta,
            filetypes=[(naziv, "*." + vrsta)],
            initialfile=(re.sub(r"[^\w\-]+", "_", tema).strip("_")[:80] or "Ogledni_esej") + "." + vrsta,
        )
        if not putanja:
            return
        try:
            (u_pdf if vrsta == "pdf" else u_word)(putanja, tema, tekst, oblik)
        except ImportError:
            return messagebox.showerror(
                "Nedostaje paket", "Jednom pokrenite u terminalu:\n\npip install reportlab", parent=self.prozor
            )
        except Exception as exc:  # npr. datoteka je otvorena u Wordu
            return messagebox.showerror(NASLOV, f"Spremanje nije uspjelo.\n\n{exc}", parent=self.prozor)
        open_file(putanja)


# ----------------------------------------------------------------------
# Stručna literatura
# ----------------------------------------------------------------------
class LiteraturaStranica(Stranica):
    STUPCI = {"naslov": "Naslov", "autor": "Autor", "godina": "Godina"}

    def __init__(self, prozor):
        super().__init__(prozor)
        self.sortiranje = ("naslov", False)  # (stupac, silazno)
        stil.odjeljak(self, "Stručna literatura").pack(anchor="w")
        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x", pady=8)
        self.app.btn(bar, "Dodaj", self.dijalog, "#cde9dc")
        self.app.btn(bar, "Uredi", self.uredi)
        self.app.btn(bar, "Obriši", self.obrisi, "#fcdce1")
        self.trazi = tk.StringVar(self)
        self.trazi.trace_add("write", lambda *a: self.osvjezi())
        ttk.Entry(bar, textvariable=self.trazi, width=26).pack(side="right")
        natpis(bar, "Pretraga:").pack(side="right", padx=8)
        self.broj = natpis(self, font=("Segoe UI", 10, "bold"))
        self.broj.pack(side="bottom", pady=(6, 0))
        self.tree, okvir = stil.tablica(self, tuple(self.STUPCI), self.STUPCI.values(), (560, 300, 100))
        okvir.pack(fill="both", expand=True)
        for c in self.STUPCI:
            self.tree.heading(c, command=lambda c=c: self.sortiraj(c))
        self.tree.bind("<Double-1>", lambda e: self.uredi() if self.tree.identify_row(e.y) else None)
        self.tree.bind("<Return>", lambda e: self.uredi())
        self.tree.bind("<Delete>", lambda e: self.obrisi())
        self.osvjezi()

    def osvjezi(self, odaberi=None):
        stupac, silazno = self.sortiranje
        sve = self.db.literatura()
        pojmovi = fold(self.trazi.get()).split()
        redovi = [x for x in sve if all(p in fold(f'{x["naslov"]} {x["autor"]} {x["godina"]}') for p in pojmovi)]
        redovi.sort(key=lambda x: fold(x[stupac]), reverse=silazno)
        self.tree.delete(*self.tree.get_children())
        for x in redovi:
            self.tree.insert("", "end", iid=str(x["id"]), values=(x["naslov"], x["autor"], x["godina"]))
        if odaberi and self.tree.exists(str(odaberi)):
            self.tree.selection_set(str(odaberi))
            self.tree.see(str(odaberi))
        self.broj.config(text=f"Prikazano {len(redovi)} od {len(sve)} redova")

    def sortiraj(self, stupac):
        self.sortiranje = (stupac, self.sortiranje == (stupac, False))
        self.osvjezi()

    def odabrano(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo(NASLOV, "Prvo odaberite naslov na popisu.", parent=self.prozor)
            return None
        return next(x for x in self.db.literatura() if x["id"] == int(sel[0]))

    def uredi(self):
        x = self.odabrano()
        if x:
            self.dijalog(x)

    def obrisi(self):
        x = self.odabrano()
        if x and messagebox.askyesno("Obriši literaturu", f'Obrisati „{x["naslov"]}“?', parent=self.prozor):
            self.db.delete_literatura(x["id"])
            self.osvjezi()
            self.prozor.spremi_na_disk()

    def dijalog(self, x=None):
        d = stil.dijalog(self.prozor, "Uredi literaturu" if x else "Nova literatura")
        v = {k: tk.StringVar(value=x[k] if x else "") for k in self.STUPCI}
        prvo = stil.polje(d, 0, "Naslov *", v["naslov"], 60)
        stil.polje(d, 1, "Autor", v["autor"])
        stil.polje(d, 2, "Godina *", v["godina"])

        def ok():
            naslov, autor, godina = (v[k].get().strip() for k in ("naslov", "autor", "godina"))
            if not naslov:
                return messagebox.showerror(NASLOV, "Upišite naslov.", parent=d)
            if not re.fullmatch("[0-9]{4}", godina):
                return messagebox.showerror(NASLOV, "Godinu upišite s četiri znamenke, npr. 2024.", parent=d)
            lid = self.db.save_literatura(naslov, autor, godina, x["id"] if x else None)
            d.destroy()
            self.osvjezi(lid)
            self.prozor.spremi_na_disk()

        self.prozor.gumbi_dijaloga(d, 3, ok)
        d.bind("<Return>", lambda e: ok())
        prvo.focus_set()


# ----------------------------------------------------------------------
# Prozor s bočnom trakom
# ----------------------------------------------------------------------
class StaziranjeWindow(tk.Toplevel):
    OBVEZE = {
        "istrazivacki": ("Istraživački rad", IstrazivackiStranica),
        "aktivi": ("Stručni aktiv", AktiviStranica),
        "esej": ("Ogledni esej", EsejStranica),
        "literatura": ("Stručna literatura", LiteraturaStranica),
    }

    def __init__(self, app):
        super().__init__(app)
        self.withdraw()  # prikazuje se tek kad je sve složeno i u konačnoj veličini
        self.app, self.db = app, app.db
        self.kljuc = self.stranica = self.zadnje_spremanje = self.tajmer = None
        self.stranice = {}  # ključ -> već izgrađena stranica
        self.neuspjelo = False  # zadnji upis na disk nije uspio; podaci su zasad samo u memoriji
        self.nedovrseno = None  # sprema tekst iz otvorenog dijaloga ako se aplikacija zaključa
        self.kvacice = {x: stil.slika_kvacice(x) for x in (True, False)}
        self._ucitaj_faze()
        self.title(NASLOV)
        self.configure(bg=BG)
        self.minsize(960, 600)
        stil.naslov_prozora(self, NASLOV)
        tijelo = tk.Frame(self, bg=BG)
        tijelo.pack(fill="both", expand=True, padx=14, pady=(6, 14))
        self.traka, okvir = stil.tablica(tijelo, ("naziv", "gotovo"), ("Sadržaj", "Gotovo"), (170, 70))
        okvir.pack(side="left", fill="y")
        self.sadrzaj = tk.Frame(tijelo, bg=BG)
        self.sadrzaj.pack(side="left", fill="both", expand=True, padx=(14, 0))
        self.traka.tag_configure("grupa", background="#f0d9ef", font=("Segoe UI", 10, "bold"))
        self.traka.insert("", "end", iid="statistika", values=("Statistika",))
        self.traka.insert("", "end", iid="g1", values=("Faze",), tags=("grupa",))
        for fid, f in self.faze.items():
            self.traka.insert("", "end", iid=f"faza{fid}", values=(f["oznaka"],))
        self.traka.insert("", "end", iid="g2", values=("Stručne obveze",), tags=("grupa",))
        for kljuc, (naziv, _klasa) in self.OBVEZE.items():
            self.traka.insert("", "end", iid=kljuc, values=(naziv,))
        self._postoci(*self.faze)
        self.traka.bind("<<TreeviewSelect>>", self._na_traku)

        self.bind("<FocusIn>", lambda e: self.baza_zamijenjena())
        # U ovom prozoru Ctrl/Cmd+S sprema tekst (u glavnom prozoru izrađuje PDF izvješće).
        mod = "Command" if sys.platform == "darwin" else "Control"
        for slovo in "sS":
            self.bind(f"<{mod}-{slovo}>", self._precac_spremi)
        self.otvori("statistika")
        self.tajmer = self.after(AUTOSPREMANJE_MS, self._otkucaj)
        self._prikazi_maksimiziran()
        self.focus_set()

    def _prikazi_maksimiziran(self):
        """Prozor se odmah pojavljuje preko cijelog zaslona. macOS animira svako povećavanje prikazanog prozora
        (oko 0,3 s), pa tamo veličinu treba postaviti prije prikaza; tada se nema što animirati."""
        if sys.platform == "darwin":
            self.geometry(f"{self.winfo_screenwidth()}x{self.winfo_screenheight()}+0+0")
            self.deiconify()
            self.update_idletasks()
            self.state("zoomed")
            return
        self.geometry("1200x720")  # veličina ako korisnica kasnije smanji prozor
        try:
            self.state("zoomed")  # Windows: skriveni prozor odmah se prikazuje maksimiziran
        except tk.TclError:
            self.attributes("-zoomed", True)  # Linux
            self.deiconify()

    # ------------------------------------------------------------------ napredak
    def _ucitaj_faze(self):
        """Faze i brojevi zadataka čitaju se jednom; poslije se mijenjaju samo za razliku (vidi promjena)."""
        self.faze = {f["id"]: f for f in self.db.faze()}
        self.rokovi_vrijede = None  # dan za koji su popisi rokova u statistici točni

    def zbroj(self, fid=None):
        """(gotovih, ukupno) za fazu, ili za sve faze zajedno."""
        faze = [self.faze[fid]] if fid else self.faze.values()
        return sum(f["gotovih"] for f in faze), sum(f["ukupno"] for f in faze)

    def _postoci(self, *faze):
        for kljuc, fid in (("statistika", None), *((f"faza{i}", i) for i in faze)):
            self.traka.set(kljuc, "gotovo", f"{postotak(*self.zbroj(fid))} %")

    def promjena(self, fid, gotovih=0, ukupno=0):
        """Zadatak ili faza su izmijenjeni: osvježava samo tu fazu i ukupni napredak, zatim sprema."""
        self.faze[fid]["gotovih"] += gotovih
        self.faze[fid]["ukupno"] += ukupno
        self.rokovi_vrijede = None
        self._postoci(fid)
        self.stranice[f"faza{fid}"].osvjezi_napredak()
        statistika = self.stranice["statistika"]
        for x in (None, fid):
            statistika.osvjezi_redak(x)
        self.spremi_na_disk()

    # ------------------------------------------------------------------ stranice
    def _na_traku(self, _e):
        sel = self.traka.selection()
        if sel and sel[0] in ("g1", "g2"):  # podnaslov nije stranica
            self.traka.selection_set(self.kljuc)
        elif sel:
            self.otvori(sel[0])

    def otvori(self, kljuc):
        if self.baza_zamijenjena() or kljuc == self.kljuc:
            if kljuc == self.kljuc:
                return
        elif self.stranica is not None:
            self.stranica.spremi()
        self._prikazi(kljuc)

    def _prikazi(self, kljuc):
        if self.stranica is not None:
            self.stranica.pack_forget()
        self.kljuc = kljuc
        if kljuc not in self.stranice:
            if kljuc == "statistika":
                self.stranice[kljuc] = StatistikaStranica(self)
            elif kljuc in self.OBVEZE:
                self.stranice[kljuc] = self.OBVEZE[kljuc][1](self)
            else:
                self.stranice[kljuc] = FazaStranica(self, int(kljuc.removeprefix("faza")))
        self.stranica = self.stranice[kljuc]
        self.stranica.na_prikaz()
        self.stranica.pack(fill="both", expand=True)
        if self.traka.selection() != (kljuc,):
            self.traka.selection_set(kljuc)

    def osvjezi(self):
        if not self.baza_zamijenjena():
            for s in self.stranice.values():
                s.osvjezi()

    def baza_zamijenjena(self):
        """Ako je u međuvremenu vraćena kopija ili uvezen dnevnik, prikazuje novo stanje. Tekst iz prozora se
        tada NE sprema, jer pripada staroj bazi i pregazio bi vraćene podatke."""
        if self.app.db is None or self.app.db is self.db:
            return False
        self.db = self.app.db
        for s in self.stranice.values():
            s.destroy()
        self.stranice, self.stranica = {}, None
        self._ucitaj_faze()
        self._postoci(*self.faze)
        self._prikazi("statistika")
        return True

    # ------------------------------------------------------------------ spremanje
    def spremi_na_disk(self):
        """Šifrirani upis na disk. Greška se prikazuje, a podaci ostaju u memoriji do sljedećeg spremanja."""
        try:
            self.app.save()
            self.zadnje_spremanje, self.neuspjelo = datetime.now(), False
        except Exception as exc:
            self.neuspjelo = True
            self.app.log_activity("Greška: spremanje plana stažiranja")
            if not self.app.locked:  # pri zaključavanju poruka ne smije zadržati podatke na zaslonu
                messagebox.showerror(NASLOV, f"Spremanje nije uspjelo.\n\n{exc}", parent=self)

    def ponovi_neuspjelo(self):
        if self.neuspjelo:
            self.spremi_na_disk()

    def stanje_spremanja(self):
        if self.neuspjelo:
            return "Spremanje nije uspjelo."
        if self.zadnje_spremanje is None:
            return "Nema promjena za spremanje."
        return f"Spremljeno {self.zadnje_spremanje:%H:%M}"

    def _precac_spremi(self, _e):
        getattr(self.stranica, "spremi_gumb", self.stranica.spremi)()
        return "break"

    def _otkucaj(self):
        self.tajmer = self.after(AUTOSPREMANJE_MS, self._otkucaj)
        if not self.baza_zamijenjena():
            self.stranica.autospremi()

    def destroy(self):
        """Zatvaranje prozora, izlazak iz aplikacije i automatsko zaključavanje: prvo se sprema upisani tekst."""
        if self.tajmer is not None:
            self.after_cancel(self.tajmer)
            self.tajmer = None
            if self.app.db is self.db:
                try:
                    if self.app.locked and self.nedovrseno:
                        self.nedovrseno()
                    self.stranica.spremi()
                    self.ponovi_neuspjelo()
                except Exception as exc:  # prozor se mora zatvoriti (npr. zaključavanje)
                    self.app.log_activity(f"Greška: {type(exc).__name__}")
        super().destroy()

    def gumbi_dijaloga(self, d, redak, ok, odustani=None):
        bf = tk.Frame(d, bg=BG)
        bf.grid(row=redak, column=0, columnspan=2, sticky="e", pady=(12, 0))
        self.app.btn(bf, "Spremi", ok, "#cde9dc")
        self.app.btn(bf, "Odustani", odustani or d.destroy, "#fcdce1")
