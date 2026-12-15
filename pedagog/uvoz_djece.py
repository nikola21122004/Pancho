"""Uvoz djece iz Excela (.xlsx): čitanje tablice, pregled s ispravcima i spremanje u odabranu skupinu.

Sprema se preko Store.uvezi_djecu, tj. istim putem kojim ide i ručno dodavanje djeteta."""

import os
import tkinter as tk
import unicodedata
from collections import namedtuple
from datetime import date, datetime
from tkinter import filedialog, messagebox, ttk

from .config import BG, CARD, TEXT
from .pomocne import fold

NASLOV = "Uvoz djece iz Excela"

# Nazivi stupaca u zaglavlju, uspoređuju se bez razmaka, kvačica i velikih slova (vidi _naziv_stupca).
STUPCI = {
    "imeiprezime": "ime_prezime",
    "datumrodenja": "datum",
    "datumrodjenja": "datum",
    "napomene": "napomene",
    "napomena": "napomene",
}

# Stanja retka u pregledu
U_REDU = "Za uvoz"
BEZ_DATUMA = "Za uvoz, bez datuma rođenja"
BEZ_IMENA = "Nedostaje ime ili prezime"
LOS_DATUM = "Neispravan datum"
DUPLIKAT = "Duplikat: već postoji u skupini"
DVAPUT = "Duplikat: ponavlja se u datoteci"

Popis = namedtuple("Popis", "djeca list nedostaje ostali_listovi")


# ----------------------------------------------------------------------
# Čitanje datoteke (bez Tkintera)
# ----------------------------------------------------------------------
def _tekst(v):
    """Sadržaj ćelije kao tekst. NFC: datoteke s Maca znaju imati č zapisan kao c + kvačica."""
    return "" if v is None else unicodedata.normalize("NFC", str(v))


def _naziv_stupca(v):
    return "".join(ch for ch in fold(_tekst(v)) if ch.isalnum())


def procitaj_datum(v):
    """Datum iz Excela ili iz pregleda -> GGGG-MM-DD ("" ako je prazan). Neispravan diže ValueError."""
    if isinstance(v, (date, datetime)):
        return v.strftime("%Y-%m-%d")
    tekst = "".join(_tekst(v).split())
    if not tekst:
        return ""
    for oblik in ("%d.%m.%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(tekst.removesuffix("."), oblik).strftime("%Y-%m-%d")
        except ValueError:
            pass
    raise ValueError(LOS_DATUM)


def prikazi_datum(v):
    """Datum kako ga korisnica vidi i ispravlja (01.03.2024.). Neispravan ostaje kako je upisan."""
    try:
        iso = procitaj_datum(v)
    except ValueError:
        return _tekst(v).strip()
    return datetime.strptime(iso, "%Y-%m-%d").strftime("%d.%m.%Y.") if iso else ""


def _zaglavlje(ws):
    """(broj retka, {polje: indeks stupca}) za prvi redak u kojem je IME I PREZIME, inače None."""
    for broj, redak in enumerate(ws.iter_rows(values_only=True), start=1):
        stupci = {}
        for i, v in enumerate(redak):
            polje = STUPCI.get(_naziv_stupca(v))
            if polje:
                stupci.setdefault(polje, i)
        if "ime_prezime" in stupci:
            return broj, stupci
    return None


def procitaj_excel(putanja):
    """Čita popis djece iz prvog lista koji ima zaglavlje. Poruke u ValueError su za korisnicu."""
    import openpyxl  # tek ovdje: bez paketa ostatak aplikacije i dalje radi

    try:
        wb = openpyxl.load_workbook(putanja, data_only=True)
    except PermissionError:
        raise ValueError("Datoteku nije moguće otvoriti. Ako je otvorena u Excelu, zatvorite je i pokušajte ponovno.")
    except Exception as exc:
        raise ValueError(
            "Datoteku nije moguće pročitati. Provjerite je li spremljena kao Excel radna knjiga (.xlsx) "
            f"i da nije zaštićena lozinkom.\n\n{exc}"
        )
    nadeno = [(ws, z) for ws in wb.worksheets if (z := _zaglavlje(ws))]
    if not nadeno:
        raise ValueError("U datoteci nije pronađeno zaglavlje „IME I PREZIME“.")
    ws, (redak_zaglavlja, stupci) = nadeno[0]

    djeca = []
    for broj, redak in enumerate(
        ws.iter_rows(min_row=redak_zaglavlja + 1, values_only=True), start=redak_zaglavlja + 1
    ):
        v = {polje: redak[i] for polje, i in stupci.items()}
        if not any(_tekst(x).strip() for x in v.values()):
            continue  # prazan redak (RB se ne gleda)
        rijeci = _tekst(v["ime_prezime"]).split()
        napomene = v.get("napomene")
        djeca.append(
            {
                "redak": broj,
                "prezime": rijeci[0] if rijeci else "",
                "ime": " ".join(rijeci[1:]),
                "datum": prikazi_datum(v.get("datum")),
                "napomene": "" if napomene is None else str(napomene),  # točno kako piše
                "izbor": None,  # None = zadano prema stanju, inače što je korisnica odabrala kvačicom
            }
        )
    nazivi = {"datum": "DATUM ROĐENJA", "napomene": "NAPOMENE"}
    return Popis(
        djeca, ws.title, [n for k, n in nazivi.items() if k not in stupci], [w.title for w, _z in nadeno[1:]]
    )


# ----------------------------------------------------------------------
# Stanje redaka
# ----------------------------------------------------------------------
def _otisak(prezime, ime, iso):
    """Po ovome se prepoznaje isto dijete (bez obzira na velika i mala slova i višak razmaka).
    Prezime i ime gledaju se zajedno: ako je dvostruko prezime pri prvom uvozu ispravljeno
    („Horvat | Kovač Nika“ -> „Horvat Kovač | Nika“), ponovni uvoz iste datoteke i dalje je duplikat."""
    return " ".join(_tekst(f"{prezime} {ime}").split()).casefold(), iso or ""


def ocijeni(djeca, postojeca):
    """Svakom retku upisuje `stanje`. `postojeca` su djeca iz odabrane skupine (Store.djeca)."""
    u_skupini = set()
    for p in postojeca:
        try:
            iso = procitaj_datum(p["datum_rodjenja"])
        except ValueError:
            iso = p["datum_rodjenja"]
        u_skupini.add(_otisak(p["prezime"], p["ime"], iso))
    videno = set()
    for d in djeca:
        staro = d.get("stanje")
        try:
            iso = procitaj_datum(d["datum"])
        except ValueError:
            iso = None
        otisak = _otisak(d["prezime"], d["ime"], iso)
        if not d["ime"].strip() or not d["prezime"].strip():
            d["stanje"] = BEZ_IMENA
        elif iso is None:
            d["stanje"] = LOS_DATUM
        elif otisak in u_skupini:
            d["stanje"] = DUPLIKAT
        elif otisak in videno:
            d["stanje"] = DVAPUT
        else:
            d["stanje"] = U_REDU if iso else BEZ_DATUMA
            videno.add(otisak)
        if d["stanje"] != staro and d["izbor"]:
            d["izbor"] = None  # kvačica stavljena za drugo stanje više ne vrijedi (npr. sad je duplikat)


def ukljuceno(d):
    if d["stanje"] == BEZ_IMENA:
        return False  # bez imena i prezimena dijete se ne može spremiti
    return d["izbor"] if d["izbor"] is not None else d["stanje"] not in (DUPLIKAT, DVAPUT)


def za_bazu(d, skupina_id):
    """Redak pregleda -> podaci za bazu. Polja kojih nema u Excelu dobivaju iste zadane vrijednosti
    kao pri ručnom unosu (određuje ih Store)."""
    return {
        "ime": d["ime"],
        "prezime": d["prezime"],
        "datum_rodjenja": procitaj_datum(d["datum"]),
        "skupina_id": skupina_id,
        "napomene": d["napomene"],
    }


def razlog_preskakanja(d):
    if d["stanje"] in (U_REDU, BEZ_DATUMA):
        return "Isključeno u pregledu"
    return d["stanje"] + (" (isključeno u pregledu)" if d["stanje"] == LOS_DATUM else "")


# ----------------------------------------------------------------------
# Prozor
# ----------------------------------------------------------------------
class UvozDjeceWindow(tk.Toplevel):
    POLJA = ("prezime", "ime", "datum", "napomene")  # stupci koji se mogu ispraviti

    def __init__(self, vrtic):
        super().__init__(vrtic)
        self.vrtic, self.app = vrtic, vrtic.app
        self.djeca = []
        self.polje = None  # otvoreno polje za ispravak u tablici
        self.title(NASLOV)
        self.geometry("1100x660")
        self.minsize(820, 500)
        self.configure(bg=BG, padx=20, pady=16)
        self.transient(vrtic)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(5, weight=1)

        tk.Label(self, text=NASLOV, bg=BG, fg=TEXT, font=("Segoe UI", 16, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8)
        )
        db = self.app.db
        self.objekti = {o["naziv"]: o["id"] for o in db.objekti()}
        self.skupine = {}  # naziv -> id, za odabrani vrtić
        naziv = {i: n for n, i in self.objekti.items()}
        self.objekt, self.skupina = tk.StringVar(value=naziv.get(vrtic.obj_id, "")), tk.StringVar()
        self.objekt_cb = self._izbornik(1, "1. Vrtić", self.objekt, list(self.objekti))
        self.skupina_cb = self._izbornik(2, "2. Skupina", self.skupina, [])
        self.objekt_cb.bind("<<ComboboxSelected>>", lambda e: self.na_vrtic())
        self.skupina_cb.bind("<<ComboboxSelected>>", lambda e: self.na_skupinu())

        tk.Label(self, text="3. Excel datoteka", bg=BG, fg=TEXT).grid(row=3, column=0, sticky="w", padx=(0, 12), pady=5)
        red = tk.Frame(self, bg=BG)
        red.grid(row=3, column=1, sticky="w", pady=5)
        self.gumb_datoteka = self.app.btn(red, "Odaberi datoteku", self.odaberi, "#ffe6bb", side=None)
        self.gumb_datoteka.pack(side="left")
        self.datoteka = tk.Label(red, text="Datoteka nije odabrana.", bg=BG, fg="#806b79")
        self.datoteka.pack(side="left", padx=10)

        self.uputa = tk.Label(self, bg=BG, fg="#806b79", justify="left", anchor="w")
        self.uputa.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(8, 2))
        self._gradi_tablicu()

        dno = tk.Frame(self, bg=BG)
        dno.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        self.zbroj = tk.Label(dno, bg=BG, fg=TEXT, font=("Segoe UI", 10, "bold"))
        self.zbroj.pack(side="left")
        self.app.btn(dno, "Odustani", self.destroy, "#fcdce1", side="right")
        self.gumb_uvezi = self.app.btn(dno, "Uvezi", self.uvezi, "#cde9dc", side="right")

        self.bind("<Escape>", lambda e: self.destroy())
        self.na_vrtic()
        if vrtic.grp_id in self.skupine.values():
            self.skupina.set(next(n for n, i in self.skupine.items() if i == vrtic.grp_id))
            self.na_skupinu()
        self.grab_set()
        self.objekt_cb.focus_set()

    # ------------------------------------------------------------------ izgled
    def _izbornik(self, row, label, var, values):
        tk.Label(self, text=label, bg=BG, fg=TEXT).grid(row=row, column=0, sticky="w", padx=(0, 12), pady=5)
        c = ttk.Combobox(self, textvariable=var, values=values, state="readonly", width=34)
        c.grid(row=row, column=1, sticky="w", pady=5)
        return c

    @staticmethod
    def _slika_kvacice(ukljuceno):
        """Kućica 16x16 nacrtana u kodu: isti izgled na svakom sustavu, bez dodatnih datoteka."""
        slika = tk.PhotoImage(width=16, height=16)
        slika.put(TEXT, to=(0, 0, 16, 16))
        slika.put(CARD, to=(1, 1, 15, 15))
        if ukljuceno:
            for x, y in ((3, 7), (4, 8), (5, 9), (6, 10), (7, 9), (8, 8), (9, 7), (10, 6), (11, 5), (12, 4)):
                slika.put(TEXT, to=(x, y, x + 1, y + 3))
        return slika

    def _gradi_tablicu(self):
        okvir = tk.Frame(self, bg=BG)
        okvir.grid(row=5, column=0, columnspan=2, sticky="nsew")
        self.tree = ttk.Treeview(okvir, columns=(*self.POLJA, "stanje"), selectmode="browse", height=10)
        self.kvacice = {x: self._slika_kvacice(x) for x in (True, False)}
        self.tree.heading("#0", text="Uvoz", anchor="w")
        self.tree.column("#0", width=64, minwidth=64, stretch=False, anchor="w")
        for c, naslov, sirina in (
            ("prezime", "Prezime", 150),
            ("ime", "Ime", 130),
            ("datum", "Datum rođenja", 120),
            ("napomene", "Napomene", 270),
            ("stanje", "Stanje", 220),
        ):
            self.tree.heading(c, text=naslov, anchor="w")
            self.tree.column(c, width=sirina, minwidth=70, anchor="w", stretch=c == "napomene")
        sb = ttk.Scrollbar(okvir, orient="vertical", command=self._pomakni)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.tag_configure("iskljuceno", foreground="#a58a9c")
        self.tree.tag_configure("duplikat", background="#ffe6bb")
        self.tree.tag_configure("bez_imena", background="#f0d9ef")
        self.tree.tag_configure("los_datum", background="#fcdce1", foreground="#b3142b")
        self.tree.bind("<Button-1>", self.na_klik)
        self.tree.bind("<Double-1>", self.na_dvoklik)
        self.tree.bind("<space>", lambda e: self.prebaci(self.tree.focus()))
        for dogadjaj in ("<MouseWheel>", "<Button-4>", "<Button-5>", "<Configure>"):
            self.tree.bind(dogadjaj, lambda e: self.zatvori_polje(), add="+")

    def _pomakni(self, *a):
        self.zatvori_polje()
        self.tree.yview(*a)

    # ------------------------------------------------------------------ izbor vrtića, skupine i datoteke
    @property
    def skupina_id(self):
        return self.skupine.get(self.skupina.get())

    def na_vrtic(self):
        objekt_id = self.objekti.get(self.objekt.get())
        self.skupine = {g["naziv"]: g["id"] for g in self.app.db.skupine(objekt_id)} if objekt_id else {}
        self.skupina.set("")
        self.skupina_cb.configure(values=list(self.skupine), state="readonly" if self.skupine else "disabled")
        self.na_skupinu()

    def na_skupinu(self):
        self.zatvori_polje()
        self.gumb_datoteka.configure(state="normal" if self.skupina_id else "disabled")
        self.osvjezi()

    def odaberi(self):
        self.zatvori_polje()
        putanja = filedialog.askopenfilename(
            parent=self, title="Odaberite Excel datoteku", filetypes=[("Excel datoteka", "*.xlsx")]
        )
        if putanja:
            self.ucitaj(putanja)

    def ucitaj(self, putanja):
        try:
            popis = procitaj_excel(putanja)
        except ImportError:
            return messagebox.showerror(
                "Nedostaje paket", "Jednom pokrenite u terminalu:\n\npip install openpyxl", parent=self
            )
        except ValueError as exc:
            return messagebox.showerror(NASLOV, str(exc), parent=self)
        self.djeca = popis.djeca
        self.datoteka.config(text=f"{os.path.basename(putanja)}  (list: {popis.list})", fg=TEXT)
        self.osvjezi()
        upozorenja = []
        if not popis.djeca:
            upozorenja.append("Ispod zaglavlja nema nijednog popunjenog retka.")
        if popis.nedostaje:
            upozorenja.append("U zaglavlju nije pronađen stupac: " + ", ".join(popis.nedostaje) + ".")
        if popis.ostali_listovi:
            upozorenja.append(
                f"Učitan je samo list „{popis.list}“. Popis djece imaju i listovi: "
                + ", ".join(popis.ostali_listovi)
                + "."
            )
        if upozorenja:
            messagebox.showwarning(NASLOV, "\n\n".join(upozorenja), parent=self)

    # ------------------------------------------------------------------ pregled
    def osvjezi(self):
        """Ponovno ocjenjuje retke za odabranu skupinu i prikazuje ih."""
        ocijeni(self.djeca, self.app.db.djeca(self.skupina_id) if self.skupina_id else [])
        oznake = {LOS_DATUM: "los_datum", BEZ_IMENA: "bez_imena", DUPLIKAT: "duplikat", DVAPUT: "duplikat"}
        postoji = set(self.tree.get_children())
        for i, d in enumerate(self.djeca):
            da = ukljuceno(d)
            oznaka = oznake.get(d["stanje"]) or ("" if da else "iskljuceno")
            opcije = {
                "image": self.kvacice[da],
                "values": [" ".join(d[p].split()) for p in self.POLJA] + [d["stanje"]],
                "tags": (oznaka,) if oznaka else (),
            }
            if str(i) in postoji:
                self.tree.item(str(i), **opcije)
            else:
                self.tree.insert("", "end", iid=str(i), **opcije)
        self.tree.delete(*(x for x in postoji if int(x) >= len(self.djeca)))

        broj = sum(map(ukljuceno, self.djeca))
        if not self.objekt.get():
            uputa = "Odaberite vrtić."
        elif not self.skupine:
            uputa = "Odabrani vrtić još nema skupina. Prvo dodajte skupinu u prozoru Vrtić."
        elif not self.skupina_id:
            uputa = "Odaberite skupinu."
        elif not self.djeca:
            uputa = "Odaberite Excel datoteku sa stupcima IME I PREZIME, DATUM ROĐENJA i NAPOMENE."
        else:
            uputa = (
                "Klikom na kućicu redak se uključuje ili isključuje. Dvoklikom na podatak možete ga ispraviti.\n"
                "Crveno: neispravan datum (upišite DD.MM.GGGG. ili isključite redak). Žuto: duplikat. "
                "Ljubičasto: nedostaje ime ili prezime."
            )
        self.uputa.config(text=uputa)
        self.zbroj.config(text=f"Za uvoz: {broj} od {len(self.djeca)}" if self.djeca else "")
        self.gumb_uvezi.configure(state="normal" if broj and self.skupina_id else "disabled")

    def na_klik(self, e):
        self.zatvori_polje()
        redak = self.tree.identify_row(e.y)
        if redak and self.tree.identify_column(e.x) == "#0":
            self.prebaci(redak)

    def na_dvoklik(self, e):
        redak, stupac = self.tree.identify_row(e.y), int(self.tree.identify_column(e.x)[1:] or 0)
        if redak and 1 <= stupac <= len(self.POLJA):
            self.ispravi(redak, self.POLJA[stupac - 1])
        return "break"

    def prebaci(self, redak):
        if not redak:
            return
        d = self.djeca[int(redak)]
        if d["stanje"] == BEZ_IMENA:
            return messagebox.showinfo(
                NASLOV, "Redak nema ime ili prezime. Upišite ga dvoklikom na prazno polje.", parent=self
            )
        d["izbor"] = not ukljuceno(d)
        self.osvjezi()

    def ispravi(self, redak, polje):
        """Otvara polje za upis preko ćelije. Enter ili klik drugdje prihvaća, Escape odustaje."""
        self.zatvori_polje()
        self.tree.see(redak)
        okvir = self.tree.bbox(redak, polje)
        if not okvir:
            return
        d = self.djeca[int(redak)]
        x, y, w, h = okvir
        e = tk.Entry(self.tree, bg=CARD, fg=TEXT, font=("Segoe UI", 10), relief="flat")
        e.insert(0, d[polje])
        e.select_range(0, "end")
        e.place(x=x, y=y, width=w, height=h)
        e.focus_set()
        self.polje = (e, d, polje, e.get())
        e.bind("<Return>", lambda ev: self.zatvori_polje())
        e.bind("<FocusOut>", lambda ev: self.zatvori_polje())
        e.bind("<Escape>", lambda ev: self.zatvori_polje(prihvati=False) or "break")

    def zatvori_polje(self, prihvati=True):
        if self.polje is None:
            return
        (e, d, polje, prije), self.polje = self.polje, None
        novo = e.get()
        e.destroy()
        # Bez izmjene se ne dira ništa (npr. napomena s prijelomom retka ostaje točno kakva je u Excelu).
        if prihvati and novo != prije:
            if polje == "datum":
                novo = prikazi_datum(novo)
            elif polje != "napomene":
                novo = " ".join(novo.split())
            d[polje] = novo
            self.osvjezi()

    # ------------------------------------------------------------------ uvoz
    def uvezi(self):
        self.zatvori_polje()
        db, skupina_id = self.app.db, self.skupina_id
        odabrana = [d for d in self.djeca if ukljuceno(d)]
        if not skupina_id or not odabrana:
            return
        losi = [f'{d["prezime"]} {d["ime"]} ({d["datum"]})' for d in odabrana if d["stanje"] == LOS_DATUM]
        if losi:
            return messagebox.showerror(
                NASLOV,
                "Ispravite datum rođenja ili isključite ove retke:\n\n" + "\n".join(losi[:15])
                + (f"\n… i još {len(losi) - 15}" if len(losi) > 15 else ""),
                parent=self,
            )
        try:
            ids = db.uvezi_djecu([za_bazu(d, skupina_id) for d in odabrana])
        except Exception as exc:  # transakcija je poništena, u bazi nema ničega od ovog uvoza
            return messagebox.showerror(NASLOV, f"Uvoz nije uspio i ništa nije spremljeno.\n\n{exc}", parent=self)
        try:
            self.app.save()
        except Exception as exc:
            db.ponisti_uvoz(ids)
            return messagebox.showerror(
                NASLOV, f"Datoteku s podacima nije moguće spremiti, pa je uvoz poništen.\n\n{exc}", parent=self
            )
        self.app.log_activity("Uvoz djece iz Excela")
        preskocena = [d for d in self.djeca if not ukljuceno(d)]
        vrtic, mjesto = self.vrtic, f"{self.objekt.get()} – {self.skupina.get()}"
        vrtic.show_group(self.objekti[self.objekt.get()], skupina_id)
        self.destroy()
        prikazi_sazetak(vrtic, mjesto, len(ids), preskocena)


def prikazi_sazetak(vrtic, mjesto, uvezeno, preskocena):
    """Završni prozor: koliko je djece uvezeno, koliko preskočeno i zašto."""
    d = vrtic._dialog("Sažetak uvoza")
    d.columnconfigure(0, weight=1)
    d.rowconfigure(3, weight=1)
    tk.Label(d, text=mjesto, bg=BG, fg=TEXT, font=("Segoe UI", 12, "bold")).grid(row=0, column=0, sticky="w")
    tk.Label(d, text=f"Uvezeno: {uvezeno}", bg=BG, fg=TEXT).grid(row=1, column=0, sticky="w", pady=(8, 0))
    tk.Label(d, text=f"Preskočeno: {len(preskocena)}", bg=BG, fg=TEXT).grid(row=2, column=0, sticky="w", pady=(0, 8))
    if preskocena:
        tree, okvir = vrtic._tree(
            d, ("redak", "dijete", "razlog"), ("Redak", "Dijete", "Razlog"), (70, 200, 300), min(len(preskocena), 10)
        )
        for p in preskocena:
            ime = f'{p["prezime"]} {p["ime"]}'.strip() or "(bez imena)"
            tree.insert("", "end", values=(p["redak"], ime, razlog_preskakanja(p)))
        okvir.grid(row=3, column=0, sticky="nsew")
    gumbi = tk.Frame(d, bg=BG)
    gumbi.grid(row=4, column=0, sticky="e", pady=(12, 0))
    vrtic.app.btn(gumbi, "Zatvori", d.destroy, "#cde9dc")
    d.bind("<Return>", lambda e: d.destroy())
