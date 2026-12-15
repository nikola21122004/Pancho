"""Prozor Vrtić: objekti, skupine, djeca, odgojitelji, asistenti i stručni tim."""

import sqlite3
import tkinter as tk
from tkinter import messagebox, ttk

from .baza import SKRBNISTVO, SRODSTVO, ULOGE_OSOBLJA, ULOGE_TIMA, VRSTE_SKUPINE, pripremi_dijete
from .config import BG, CARD, TEXT
from .uvoz_djece import UvozDjeceWindow


# Redoslijed rada: odaberite objekt -> vidite njegove skupine (koje sami upisujete) ->
# odaberite skupinu -> dolje upisujete djecu i odgojitelje / asistente.
# Stručni tim je zasebna kartica jer nije vezan ni za jedan objekt.
# Iz prikazanog teksta (npr. "Predškola") vraća ključ koji ide u bazu (npr. "predskola").
def _key_of(mapping, label, default=None):
    for k, v in mapping.items():
        if v == label:
            return k
    return default


# Razumljiva poruka umjesto tehničke greške baze.
def _db_error_text(exc):
    msg = str(exc)
    if "UNIQUE" in msg and "skupina" in msg:
        return "U ovom objektu već postoji skupina s tim nazivom."
    if "UNIQUE" in msg and "ux_zaposlenje" in msg:
        return "Ta je osoba već upisana u tu skupinu s tom ulogom."
    if "UNIQUE" in msg and "primarni" in msg:
        return "Dijete već ima primarnog skrbnika."
    return msg


class VrticWindow(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Vrtić")
        self.geometry("1060x720")
        self.minsize(860, 580)
        self.configure(bg=BG)
        self.obj_id = None
        self.grp_id = None
        tk.Label(self, text="Vrtić", bg=BG, fg=TEXT, font=("Segoe UI", 18, "bold")).pack(pady=(12, 2))
        tabs = ttk.Notebook(self)
        tabs.pack(fill="both", expand=True, padx=12, pady=(6, 12))
        self.page_groups = tk.Frame(tabs, bg=BG)
        self.page_team = tk.Frame(tabs, bg=BG)
        tabs.add(self.page_groups, text="  Objekti i skupine  ")
        tabs.add(self.page_team, text="  Stručni tim  ")
        self._build_groups()
        self._build_team()
        self.refresh_objekti()
        self.refresh_team()
        self.bind("<Escape>", lambda e: self.destroy())

    # ---------------------------------------------------------------- pomoćno
    def _tree(self, parent, cols, heads, widths, height=6):
        frame = tk.Frame(parent, bg=BG)
        tree = ttk.Treeview(frame, columns=cols, show="headings", selectmode="browse", height=height)
        for c, h, w in zip(cols, heads, widths):
            tree.heading(c, anchor="w", text=h)
            tree.column(c, width=w, minwidth=50, anchor="w")
        sb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        return tree, frame

    def _dialog(self, title):
        d = tk.Toplevel(self)
        d.title(title)
        d.configure(bg=BG, padx=20, pady=16)
        d.transient(self)
        d.columnconfigure(1, weight=1)
        d.bind("<Escape>", lambda e: d.destroy())
        d.grab_set()
        return d

    def _field(self, d, row, label, var, width=34):
        tk.Label(d, text=label, bg=BG, fg=TEXT).grid(row=row, column=0, sticky="w", padx=(0, 12), pady=5)
        e = ttk.Entry(d, textvariable=var, width=width)
        e.grid(row=row, column=1, sticky="ew", pady=5)
        return e

    def _combo(self, d, row, label, var, values):
        tk.Label(d, text=label, bg=BG, fg=TEXT).grid(row=row, column=0, sticky="w", padx=(0, 12), pady=5)
        c = ttk.Combobox(d, textvariable=var, values=values, state="readonly", width=32)
        c.grid(row=row, column=1, sticky="ew", pady=5)
        return c

    @staticmethod
    def _sel(tree):
        s = tree.selection()
        return int(s[0]) if s else None

    def _commit(self, parent):
        """Sprema šifriranu bazu; vraća False ako čuvanje nije uspjelo."""
        try:
            self.app.save()
            return True
        except Exception as exc:
            messagebox.showerror("Vrtić", f"Čuvanje nije uspjelo.\n{exc}", parent=parent)
            return False

    # ---------------------------------------------------- kartica: objekti i skupine
    def _build_groups(self):
        p = self.page_groups
        p.columnconfigure(1, weight=1)
        p.rowconfigure(1, weight=1)

        left = tk.Frame(p, bg=BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(8, 8), pady=(8, 4))
        tk.Label(left, text="Objekti", bg=BG, fg=TEXT, font=("Segoe UI", 11, "bold")).pack(anchor="w")
        self.obj_tree, f = self._tree(left, ("naziv",), ("Objekt",), (190,), 5)
        f.pack(fill="x")
        gumbi = tk.Frame(left, bg=BG)
        gumbi.pack(anchor="w", pady=(4, 0))
        self.app.btn(gumbi, "Preimenuj", self.rename_objekt, "#ffe6bb")
        self.obj_tree.bind("<<TreeviewSelect>>", lambda e: self.on_objekt())

        right = tk.Frame(p, bg=BG)
        right.grid(row=0, column=1, sticky="nsew", padx=(0, 8), pady=(8, 4))
        self.grp_title = tk.Label(right, text="Skupine", bg=BG, fg=TEXT, font=("Segoe UI", 11, "bold"))
        self.grp_title.pack(anchor="w")
        self.grp_tree, f = self._tree(
            right, ("naziv", "vrsta", "broj"), ("Skupina", "Vrsta", "Djece"), (300, 140, 80), 5
        )
        f.pack(fill="x")
        bar = tk.Frame(right, bg=BG)
        bar.pack(anchor="w", pady=4)
        self.app.btn(bar, "+ Skupina", lambda: self.group_dialog(), "#cde9dc")
        self.app.btn(bar, "Uredi", self.edit_group)
        self.app.btn(bar, "Izbriši", self.delete_group, "#fcdce1")
        self.grp_tree.bind("<<TreeviewSelect>>", lambda e: self.on_group())
        self.grp_tree.bind("<Double-1>", lambda e: self.edit_group())

        bottom = ttk.Notebook(p)
        bottom.grid(row=1, column=0, columnspan=2, sticky="nsew", padx=8, pady=(4, 8))
        kids = tk.Frame(bottom, bg=BG)
        staff = tk.Frame(bottom, bg=BG)
        bottom.add(kids, text="  Djeca  ")
        bottom.add(staff, text="  Odgojitelji i asistenti  ")

        self.kid_hint = tk.Label(kids, text="Odaberite skupinu iznad.", bg=BG, fg="#806b79")
        self.kid_hint.pack(anchor="w", padx=8, pady=(6, 0))
        cols = ("ime", "rodjen", "rjesenje", "rastavljeni", "skrbnistvo", "skrbnik", "telefon")
        self.kid_tree, f = self._tree(
            kids,
            cols,
            ("Dijete", "Rođen/a", "Rješenje", "Rastavljeni", "Skrbništvo", "Primarni skrbnik", "Telefon"),
            (190, 95, 75, 90, 120, 180, 120),
            8,
        )
        bar = tk.Frame(kids, bg=BG)
        bar.pack(side="bottom", anchor="w", padx=8, pady=(0, 8))
        self.app.btn(bar, "+ Dijete", lambda: self.kid_dialog(), "#cde9dc")
        self.app.btn(bar, "Uredi", self.edit_kid)
        self.app.btn(bar, "Izbriši", self.delete_kid, "#fcdce1")
        self.app.btn(bar, "Uvezi djecu iz Excela", self.import_kids, "#c4dfe5")
        f.pack(fill="both", expand=True, padx=8, pady=6)
        self.kid_tree.bind("<Double-1>", lambda e: self.edit_kid())

        self.staff_hint = tk.Label(staff, text="Odaberite skupinu iznad.", bg=BG, fg="#806b79")
        self.staff_hint.pack(anchor="w", padx=8, pady=(6, 0))
        self.staff_tree, f = self._tree(
            staff, ("ime", "uloga", "dijete"), ("Ime i prezime", "Uloga", "Uz dijete"), (240, 180, 240), 8
        )
        bar = tk.Frame(staff, bg=BG)
        bar.pack(side="bottom", anchor="w", padx=8, pady=(0, 8))
        self.app.btn(bar, "+ Odgojitelj / asistent", lambda: self.staff_dialog(), "#cde9dc")
        self.app.btn(bar, "Ukloni", self.remove_staff, "#fcdce1")
        f.pack(fill="both", expand=True, padx=8, pady=6)

    def refresh_objekti(self):
        db = self.app.db
        self.obj_tree.delete(*self.obj_tree.get_children())
        for o in db.objekti():
            self.obj_tree.insert("", "end", iid=str(o["id"]), values=(o["naziv"],))
        if self.obj_id and self.obj_tree.exists(str(self.obj_id)):
            self.obj_tree.selection_set(str(self.obj_id))
        else:
            self.obj_id = None
        # uvijek: npr. nakon preimenovanja objekta naslov "Skupine – …" inače ostaje sa starim nazivom
        self.refresh_groups()

    def on_objekt(self):
        i = self._sel(self.obj_tree)
        if i is not None and i != self.obj_id:
            self.obj_id = i
            self.grp_id = None
            self.refresh_groups()

    def refresh_groups(self):
        db = self.app.db
        self.grp_tree.delete(*self.grp_tree.get_children())
        if self.obj_id is None:
            self.grp_title.config(text="Skupine (odaberite objekt)")
            self.grp_id = None
            self.refresh_details()
            return
        name = next((o["naziv"] for o in db.objekti() if o["id"] == self.obj_id), "")
        self.grp_title.config(text=f"Skupine – {name}")
        for g in db.skupine(self.obj_id):
            n = len(db.djeca(g["id"]))
            self.grp_tree.insert(
                "", "end", iid=str(g["id"]), values=(g["naziv"], VRSTE_SKUPINE.get(g["vrsta"], g["vrsta"]), n)
            )
        if self.grp_id and self.grp_tree.exists(str(self.grp_id)):
            self.grp_tree.selection_set(str(self.grp_id))
        else:
            self.grp_id = None
        self.refresh_details()  # uvijek osvježi djecu i osoblje (događaj izbora se ne javlja ako je skupina već odabrana)

    def on_group(self):
        i = self._sel(self.grp_tree)
        if i is not None and i != self.grp_id:
            self.grp_id = i
            self.refresh_details()

    def refresh_details(self):
        db = self.app.db
        self.kid_tree.delete(*self.kid_tree.get_children())
        self.staff_tree.delete(*self.staff_tree.get_children())
        if self.grp_id is None:
            self.kid_hint.config(text="Odaberite skupinu iznad.")
            self.staff_hint.config(text="Odaberite skupinu iznad.")
            return
        g = next((x for x in db.skupine(self.obj_id) if x["id"] == self.grp_id), None)
        label = g["naziv"] if g else ""
        self.kid_hint.config(text=f"Skupina: {label}")
        self.staff_hint.config(text=f"Skupina: {label}")
        for d in db.djeca(self.grp_id):
            sk = " ".join(x for x in (d.get("sk_ime"), d.get("sk_prezime")) if x)
            self.kid_tree.insert(
                "",
                "end",
                iid=str(d["id"]),
                values=(
                    f'{d["ime"]} {d["prezime"]}',
                    d["datum_rodjenja"] or "",
                    "Da" if d["ima_rjesenje"] else "–",
                    "Da" if d["roditelji_rastavljeni"] else "–",
                    SKRBNISTVO.get(d["skrbnistvo"], d["skrbnistvo"]),
                    sk,
                    d.get("sk_telefon") or "",
                ),
            )
        for w in db.osoblje(self.grp_id):
            kid = f'{w["dijete_ime"]} {w["dijete_prezime"]}' if w["dijete_id"] else ""
            self.staff_tree.insert(
                "",
                "end",
                iid=str(w["id"]),
                values=(f'{w["ime"]} {w["prezime"]}', ULOGE_OSOBLJA.get(w["uloga"], w["uloga"]), kid),
            )

    # ------------------------------------------------------------------ objekti
    def rename_objekt(self):
        if self.obj_id is None:
            return messagebox.showinfo("Vrtić", "Odaberite objekt.", parent=self)
        cur = next(o["naziv"] for o in self.app.db.objekti() if o["id"] == self.obj_id)
        d = self._dialog("Preimenuj objekt")
        var = tk.StringVar(value=cur)
        e = self._field(d, 0, "Naziv objekta", var)

        def ok():
            n = var.get().strip()
            if not n:
                return messagebox.showerror("Vrtić", "Upišite naziv.", parent=d)
            try:
                self.app.db.rename_objekt(self.obj_id, n)
            except sqlite3.Error as exc:
                return messagebox.showerror(
                    "Vrtić", "Objekt s tim nazivom već postoji." if "UNIQUE" in str(exc) else str(exc), parent=d
                )
            if self._commit(d):
                self.refresh_objekti()
                d.destroy()

        bf = tk.Frame(d, bg=BG)
        bf.grid(row=1, column=0, columnspan=2, sticky="e", pady=(10, 0))
        self.app.btn(bf, "Spremi", ok, "#cde9dc")
        d.bind("<Return>", lambda e: ok())
        e.focus_set()

    # ------------------------------------------------------------------ skupine
    def group_dialog(self, gid=None):
        if self.obj_id is None:
            return messagebox.showinfo("Vrtić", "Prvo odaberite objekt.", parent=self)
        cur = next((g for g in self.app.db.skupine(self.obj_id) if g["id"] == gid), {}) if gid else {}
        d = self._dialog("Uredi skupinu" if gid else "Nova skupina")
        name = tk.StringVar(value=cur.get("naziv", ""))
        kind = tk.StringVar(value=VRSTE_SKUPINE.get(cur.get("vrsta", "vrtic")))
        e = self._field(d, 0, "Naziv skupine (npr. Pčelice)", name)
        self._combo(d, 1, "Vrsta", kind, list(VRSTE_SKUPINE.values()))

        def ok():
            n = name.get().strip()
            if not n:
                return messagebox.showerror("Vrtić", "Upišite naziv skupine.", parent=d)
            try:
                self.grp_id = self.app.db.save_skupina(self.obj_id, n, _key_of(VRSTE_SKUPINE, kind.get(), "vrtic"), gid)
            except sqlite3.Error as exc:
                return messagebox.showerror("Vrtić", _db_error_text(exc), parent=d)
            if self._commit(d):
                self.refresh_groups()
                d.destroy()

        bf = tk.Frame(d, bg=BG)
        bf.grid(row=2, column=0, columnspan=2, sticky="e", pady=(10, 0))
        self.app.btn(bf, "Spremi", ok, "#cde9dc")
        d.bind("<Return>", lambda e: ok())
        e.focus_set()

    def edit_group(self):
        i = self._sel(self.grp_tree)
        if i is None:
            return messagebox.showinfo("Vrtić", "Odaberite skupinu.", parent=self)
        self.group_dialog(i)

    def delete_group(self):
        i = self._sel(self.grp_tree)
        if i is None:
            return messagebox.showinfo("Vrtić", "Odaberite skupinu.", parent=self)
        if self.app.db.djeca(i):
            return messagebox.showwarning(
                "Vrtić",
                "Skupina još ima djecu. Prvo prebaci djecu u drugu skupinu (Uredi dijete) " "ili ih obriši.",
                parent=self,
            )
        if messagebox.askyesno(
            "Izbriši skupinu",
            "Izbrisati skupinu? Odgojitelji i asistenti upisani u nju " "bit će uklonjeni.",
            parent=self,
        ):
            self.app.db.delete_skupina(i)
            self.grp_id = None
            if self._commit(self):
                self.refresh_groups()

    # --------------------------------------------------------------------- djeca
    def kid_dialog(self, did=None):
        if self.grp_id is None:
            return messagebox.showinfo("Vrtić", "Prvo odaberite skupinu.", parent=self)
        db = self.app.db
        cur = db.get_dijete(did) if did else {}
        sk = db.primarni_skrbnik(did) if did else {}
        groups = db.sve_skupine()
        labels = {g["id"]: f'{g["objekt"]} – {g["naziv"]}' for g in groups}
        d = self._dialog("Uredi dijete" if did else "Novo dijete")
        v = {
            "ime": tk.StringVar(value=cur.get("ime", "")),
            "prezime": tk.StringVar(value=cur.get("prezime", "")),
            "rodjen": tk.StringVar(value=cur.get("datum_rodjenja") or ""),
            "grupa": tk.StringVar(value=labels.get(cur.get("skupina_id") or self.grp_id, "")),
            "rjesenje": tk.BooleanVar(value=bool(cur.get("ima_rjesenje"))),
            "rastavljeni": tk.BooleanVar(value=bool(cur.get("roditelji_rastavljeni"))),
            "skrbnistvo": tk.StringVar(value=SKRBNISTVO.get(cur.get("skrbnistvo", "oba_roditelja"))),
            "s_ime": tk.StringVar(value=sk.get("ime", "")),
            "s_prezime": tk.StringVar(value=sk.get("prezime", "")),
            "s_srodstvo": tk.StringVar(value=SRODSTVO.get(sk.get("srodstvo", "majka"))),
            "s_tel": tk.StringVar(value=sk.get("telefon") or ""),
            "s_mail": tk.StringVar(value=sk.get("email") or ""),
        }
        first = self._field(d, 0, "Ime *", v["ime"])
        self._field(d, 1, "Prezime *", v["prezime"])
        self._field(d, 2, "Datum rođenja (GGGG-MM-DD)", v["rodjen"])
        self._combo(d, 3, "Skupina", v["grupa"], list(labels.values()))
        for r, (key, text) in enumerate(
            (("rjesenje", "Dijete ima rješenje"), ("rastavljeni", "Roditelji su rastavljeni")), start=4
        ):
            tk.Checkbutton(d, text=text, variable=v[key], bg=BG, fg=TEXT, activebackground=BG, selectcolor=CARD).grid(
                row=r, column=1, sticky="w"
            )
        self._combo(d, 6, "Skrbništvo", v["skrbnistvo"], list(SKRBNISTVO.values()))
        tk.Label(d, text="Primarni skrbnik", bg=BG, fg=TEXT, font=("Segoe UI", 10, "bold")).grid(
            row=7, column=0, columnspan=2, sticky="w", pady=(12, 2)
        )
        self._field(d, 8, "Ime", v["s_ime"])
        self._field(d, 9, "Prezime", v["s_prezime"])
        self._combo(d, 10, "Srodstvo", v["s_srodstvo"], list(SRODSTVO.values()))
        self._field(d, 11, "Telefon", v["s_tel"])
        self._field(d, 12, "E-mail", v["s_mail"])
        tk.Label(d, text="Napomene", bg=BG, fg=TEXT).grid(row=13, column=0, sticky="nw", padx=(0, 12), pady=(12, 5))
        napomene = tk.Text(d, width=34, height=3, wrap="word", relief="flat", bg=CARD, fg=TEXT, font=("Segoe UI", 10))
        napomene.insert("1.0", cur.get("napomene") or "")
        napomene.grid(row=13, column=1, sticky="ew", pady=(12, 5))

        def ok():
            try:
                osnovno = pripremi_dijete(
                    {"ime": v["ime"].get(), "prezime": v["prezime"].get(), "datum_rodjenja": v["rodjen"].get()}
                )
            except ValueError as exc:
                return messagebox.showerror("Vrtić", str(exc), parent=d)
            new_grp = next((g["id"] for g in groups if labels[g["id"]] == v["grupa"].get()), self.grp_id)
            if did and db.has_asistent(did):
                if new_grp != cur.get("skupina_id"):
                    pitanje = "Dijete ima asistenta uz sebe u staroj skupini. Prebacivanjem se ta dodjela uklanja."
                elif not v["rjesenje"].get():
                    pitanje = "Dijete ima asistenta uz sebe. Bez rješenja se ta dodjela uklanja."
                else:
                    pitanje = None
                if pitanje and not messagebox.askyesno("Asistent uz dijete", pitanje + " Nastaviti?", parent=d):
                    return
            try:
                # dijete i skrbnik spremaju se zajedno (jedna transakcija)
                db.save_dijete(
                    {
                        **osnovno,
                        "skupina_id": new_grp,
                        "ima_rjesenje": v["rjesenje"].get(),
                        "roditelji_rastavljeni": v["rastavljeni"].get(),
                        "skrbnistvo": _key_of(SKRBNISTVO, v["skrbnistvo"].get(), "oba_roditelja"),
                        "napomene": napomene.get("1.0", "end-1c"),
                    },
                    did,
                    skrbnik={
                        "ime": v["s_ime"].get().strip(),
                        "prezime": v["s_prezime"].get().strip(),
                        "telefon": v["s_tel"].get().strip(),
                        "email": v["s_mail"].get().strip(),
                        "srodstvo": _key_of(SRODSTVO, v["s_srodstvo"].get(), "majka"),
                    },
                )
            except sqlite3.Error as exc:
                return messagebox.showerror("Vrtić", _db_error_text(exc), parent=d)
            if self._commit(d):
                self.refresh_groups()
                d.destroy()

        bf = tk.Frame(d, bg=BG)
        bf.grid(row=14, column=0, columnspan=2, sticky="e", pady=(12, 0))
        self.app.btn(bf, "Spremi", ok, "#cde9dc")
        self.app.btn(bf, "Odustani", d.destroy, "#fcdce1")
        d.bind("<Control-Return>", lambda e: ok())
        # u polju za napomene: Ctrl+Enter sprema bez dodavanja novog retka, Tab ide dalje
        napomene.bind("<Control-Return>", lambda e: ok() or "break")
        napomene.bind("<Tab>", lambda e: e.widget.tk_focusNext().focus_set() or "break")
        first.focus_set()

    def import_kids(self):
        if not self.app.db.sve_skupine():
            return messagebox.showinfo("Vrtić", "Prvo dodajte barem jednu skupinu.", parent=self)
        UvozDjeceWindow(self)

    def show_group(self, objekt_id, skupina_id):
        """Prelazi na zadanu skupinu i osvježava prikaz."""
        self.obj_id, self.grp_id = objekt_id, skupina_id
        self.obj_tree.selection_set(str(objekt_id))
        self.refresh_groups()

    def edit_kid(self):
        i = self._sel(self.kid_tree)
        if i is None:
            return messagebox.showinfo("Vrtić", "Odaberite dijete.", parent=self)
        self.kid_dialog(i)

    def delete_kid(self):
        i = self._sel(self.kid_tree)
        if i is None:
            return messagebox.showinfo("Vrtić", "Odaberite dijete.", parent=self)
        c = self.app.db.get_dijete(i)
        if messagebox.askyesno(
            "Izbriši dijete",
            f'Izbrisati dijete {c.get("ime", "")} {c.get("prezime", "")}? '
            "Briše se i njegov primarni skrbnik iz baze.",
            parent=self,
        ):
            self.app.db.delete_dijete(i)
            if self._commit(self):
                self.refresh_groups()

    # ----------------------------------------------------- odgojitelji i asistenti
    def staff_dialog(self):
        """Dodavanje odgojitelja ili asistenta: bira se vrtić i skupina, a osoba može biti nova ili već
        upisana (tako se ista osoba povezuje s više skupina, i u različitim vrtićima)."""
        db = self.app.db
        objekti = {o["naziv"]: o["id"] for o in db.objekti()}
        sve = db.sve_skupine()
        if not sve:
            return messagebox.showinfo("Vrtić", "Prvo dodajte barem jednu skupinu.", parent=self)
        trenutna = next((g for g in sve if g["id"] == self.grp_id), None)
        pocetni_objekt = (
            trenutna["objekt"] if trenutna else next(o for o in objekti if any(g["objekt"] == o for g in sve))
        )
        osobe = {"(nova osoba)": None}
        for z in db.zaposlenici():
            oznaka = f'{z["prezime"]} {z["ime"]}'
            osobe[oznaka if oznaka not in osobe else f'{oznaka} (#{z["id"]})'] = z

        d = self._dialog("Odgojitelj / asistent")
        objekt, skupina, postojeca = (
            tk.StringVar(value=pocetni_objekt),
            tk.StringVar(),
            tk.StringVar(value="(nova osoba)"),
        )
        ime, prezime = tk.StringVar(), tk.StringVar()
        role, kid = tk.StringVar(value=ULOGE_OSOBLJA["odgojitelj"]), tk.StringVar()
        skupine_vrtica = {}  # naziv skupine -> id, za izabrani vrtić
        djeca_s_rjesenjem = {}  # "Prezime Ime" -> id, za izabranu skupinu

        objekt_cb = self._combo(d, 0, "Vrtić", objekt, list(objekti))
        grp_cb = self._combo(d, 1, "Skupina", skupina, [])
        osoba_cb = self._combo(d, 2, "Osoba", postojeca, list(osobe))
        ime_e = self._field(d, 3, "Ime *", ime)
        prezime_e = self._field(d, 4, "Prezime *", prezime)
        role_cb = self._combo(d, 5, "Uloga", role, list(ULOGE_OSOBLJA.values()))
        kid_lbl = tk.Label(d, text="Uz dijete (ima rješenje)", bg=BG, fg=TEXT)
        kid_lbl.grid(row=6, column=0, sticky="w", padx=(0, 12), pady=5)
        kid_cb = ttk.Combobox(d, textvariable=kid, values=[], state="readonly", width=32)
        kid_cb.grid(row=6, column=1, sticky="ew", pady=5)

        def osvjezi_djecu(_e=None):
            djeca_s_rjesenjem.clear()
            gid = skupine_vrtica.get(skupina.get())
            if gid:
                djeca_s_rjesenjem.update(
                    {f'{k["prezime"]} {k["ime"]}': k["id"] for k in db.djeca(gid) if k["ima_rjesenje"]}
                )
            kid.set("")
            kid_cb.configure(values=list(djeca_s_rjesenjem))

        def osvjezi_skupine(_e=None):
            skupine_vrtica.clear()
            skupine_vrtica.update({g["naziv"]: g["id"] for g in sve if g["objekt"] == objekt.get()})
            grp_cb.configure(values=list(skupine_vrtica))
            ostaje = trenutna["naziv"] if trenutna and trenutna["objekt"] == objekt.get() else None
            skupina.set(ostaje or (next(iter(skupine_vrtica), "")))
            osvjezi_djecu()

        def promijeni_osobu(_e=None):
            z = osobe.get(postojeca.get())
            stanje = "disabled" if z else "normal"
            ime.set(z["ime"] if z else "")
            prezime.set(z["prezime"] if z else "")
            ime_e.configure(state=stanje)
            prezime_e.configure(state=stanje)

        def promijeni_ulogu(_e=None):
            if _key_of(ULOGE_OSOBLJA, role.get()) == "asistent_uz_dijete":
                kid_lbl.grid()
                kid_cb.grid()
            else:
                kid_lbl.grid_remove()
                kid_cb.grid_remove()

        objekt_cb.bind("<<ComboboxSelected>>", osvjezi_skupine)
        grp_cb.bind("<<ComboboxSelected>>", osvjezi_djecu)
        osoba_cb.bind("<<ComboboxSelected>>", promijeni_osobu)
        role_cb.bind("<<ComboboxSelected>>", promijeni_ulogu)
        osvjezi_skupine()
        promijeni_ulogu()

        def ok():
            gid = skupine_vrtica.get(skupina.get())
            if gid is None:
                return messagebox.showerror("Vrtić", "Odaberite vrtić i skupinu.", parent=d)
            z = osobe.get(postojeca.get())
            a, b = ime.get().strip(), prezime.get().strip()
            if not z and (not a or not b):
                return messagebox.showerror("Vrtić", "Upišite ime i prezime.", parent=d)
            uloga = _key_of(ULOGE_OSOBLJA, role.get(), "odgojitelj")
            did = None
            if uloga == "asistent_uz_dijete":
                if not djeca_s_rjesenjem:
                    return messagebox.showerror(
                        "Vrtić",
                        "U toj skupini nema djeteta s rješenjem. "
                        "Prvo upišite dijete i označite „Dijete ima rješenje“.",
                        parent=d,
                    )
                did = djeca_s_rjesenjem.get(kid.get())
                if did is None:
                    return messagebox.showerror("Vrtić", "Odaberite dijete uz kojeg je asistent.", parent=d)
            try:
                db.add_osoblje(gid, a, b, uloga, did, z["id"] if z else None)
            except sqlite3.Error as exc:
                return messagebox.showerror("Vrtić", _db_error_text(exc), parent=d)
            if self._commit(d):
                # prozor prelazi na skupinu u koju je osoba dodana
                self.show_group(objekti[objekt.get()], gid)
                d.destroy()

        bf = tk.Frame(d, bg=BG)
        bf.grid(row=7, column=0, columnspan=2, sticky="e", pady=(12, 0))
        self.app.btn(bf, "Spremi", ok, "#cde9dc")
        self.app.btn(bf, "Odustani", d.destroy, "#fcdce1")
        d.bind("<Control-Return>", lambda e: ok())
        ime_e.focus_set()

    def remove_staff(self):
        i = self._sel(self.staff_tree)
        if i is None:
            return messagebox.showinfo("Vrtić", "Odaberite osobu.", parent=self)
        if messagebox.askyesno("Ukloni", "Ukloniti osobu iz ove skupine?", parent=self):
            self.app.db.remove_osoblje(i)
            if self._commit(self):
                self.refresh_details()

    # ---------------------------------------------------------- kartica: stručni tim
    def _build_team(self):
        p = self.page_team
        tk.Label(p, text="Stručni tim radi za sve objekte (nije vezan ni za jedan).", bg=BG, fg="#806b79").pack(
            anchor="w", padx=12, pady=(10, 0)
        )
        self.team_tree, f = self._tree(p, ("ime", "uloga"), ("Ime i prezime", "Uloga"), (320, 220), 12)
        f.pack(fill="both", expand=True, padx=12, pady=8)
        bar = tk.Frame(p, bg=BG)
        bar.pack(anchor="w", padx=12, pady=(0, 10))
        self.app.btn(bar, "+ Dodaj", lambda: self.team_dialog(), "#cde9dc")
        self.app.btn(bar, "Uredi", self.edit_team)
        self.app.btn(bar, "Izbriši", self.delete_team, "#fcdce1")
        self.team_tree.bind("<Double-1>", lambda e: self.edit_team())

    def refresh_team(self):
        self.team_tree.delete(*self.team_tree.get_children())
        for m in self.app.db.strucni_tim():
            self.team_tree.insert(
                "",
                "end",
                iid=str(m["id"]),
                values=(f'{m["ime"]} {m["prezime"]}', ULOGE_TIMA.get(m["uloga"], m["uloga"])),
            )

    def team_dialog(self, cid=None):
        cur = next((m for m in self.app.db.strucni_tim() if m["id"] == cid), {}) if cid else {}
        d = self._dialog("Član stručnog tima")
        ime, prezime = tk.StringVar(value=cur.get("ime", "")), tk.StringVar(value=cur.get("prezime", ""))
        role = tk.StringVar(value=ULOGE_TIMA.get(cur.get("uloga", "mentorica")))
        first = self._field(d, 0, "Ime *", ime)
        self._field(d, 1, "Prezime *", prezime)
        self._combo(d, 2, "Uloga", role, list(ULOGE_TIMA.values()))

        def ok():
            a, b = ime.get().strip(), prezime.get().strip()
            if not a or not b:
                return messagebox.showerror("Vrtić", "Upišite ime i prezime.", parent=d)
            try:
                self.app.db.save_clan_tima(a, b, _key_of(ULOGE_TIMA, role.get(), "mentorica"), cid)
            except sqlite3.Error as exc:
                return messagebox.showerror("Vrtić", _db_error_text(exc), parent=d)
            if self._commit(d):
                self.refresh_team()
                d.destroy()

        bf = tk.Frame(d, bg=BG)
        bf.grid(row=3, column=0, columnspan=2, sticky="e", pady=(12, 0))
        self.app.btn(bf, "Spremi", ok, "#cde9dc")
        d.bind("<Return>", lambda e: ok())
        first.focus_set()

    def edit_team(self):
        i = self._sel(self.team_tree)
        if i is None:
            return messagebox.showinfo("Vrtić", "Odaberite člana tima.", parent=self)
        self.team_dialog(i)

    def delete_team(self):
        i = self._sel(self.team_tree)
        if i is None:
            return messagebox.showinfo("Vrtić", "Odaberite člana tima.", parent=self)
        if messagebox.askyesno("Izbriši", "Izbrisati člana stručnog tima?", parent=self):
            self.app.db.delete_clan_tima(i)
            if self._commit(self):
                self.refresh_team()
