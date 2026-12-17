"""Unosi u dnevnik: dijalozi za unos, tip i status, te autokompletiranje imena."""

import tkinter as tk
from datetime import date, datetime
from tkinter import colorchooser, messagebox, ttk

from . import stil
from .config import BG, CARD, PALETTE, SEL, TEXT, TRASH_DAYS
from .pomocne import fold, split_people


# Imena svih osoba: iz ranijih unosa + iz baze vrtića (djeca, skrbnici, odgojitelji, asistenti, stručni tim).
def people_names(db):
    return sorted({n for e in db.entries() for n in split_people(e["person"])} | set(db.known_names()), key=str.lower)


def _kljuc_imena(ime):
    """Isto za "Ana Čačić", "Čačić Ana" i "ana cacic"."""
    return " ".join(sorted(fold(ime).split()))


def vrtic_i_skupina(osobe, skupine_djece):
    """Vrtić i skupina djece spomenute u polju Osobe -> (vrtić, skupina, poruka). Više djece iz različitih
    skupina daje "Pčelice, Leptirići". Ako dvoje djece ima isto ime, a nisu u istoj skupini, ne pogađa se."""
    nadjeno, poruka = [], ""
    for ime in split_people(osobe):
        moguce = {(v, s) for n, v, s in skupine_djece if _kljuc_imena(n) == _kljuc_imena(ime)}
        if len(moguce) > 1:
            poruka = f"Više djece ima ime {ime}. Upišite vrtić i skupinu sami."
        nadjeno += moguce if len(moguce) == 1 else ()
    vrtici, skupine = (", ".join(dict.fromkeys(x[i] for x in nadjeno)) for i in (0, 1))
    if not nadjeno and not poruka and split_people(osobe):
        poruka = "Dijete s tim imenom nije ni u jednoj skupini (prozor Vrtić)."
    return vrtici, skupine, poruka


# Autokompletiranje imena u polju "People": dok kucaš (bez obzira na kvačice: "cu" nađe "Ćuk"),
# ispod polja se pojavi lista imena. Klik, ili strelica dolje + Enter, dodaje ime u polje.
def attach_name_autocomplete(dialog, entry, var, names, max_rows=6):
    box = tk.Listbox(
        dialog,
        height=1,
        activestyle="none",
        relief="solid",
        bd=1,
        bg=CARD,
        fg=TEXT,
        selectbackground=SEL,
        selectforeground=TEXT,
        exportselection=False,
        font=("Segoe UI", 10),
    )
    shown = []

    def hide(_e=None):
        box.place_forget()

    def current_token():
        head, _sep, tail = var.get().rpartition(",")
        return head, tail.strip()

    def show(_e=None):
        head, tail = current_token()
        if not tail:
            return hide()
        f = fold(tail)
        already = {n.lower() for n in split_people(var.get())}
        shown[:] = [n for n in names if f in fold(n) and n.lower() not in already][:max_rows]
        if not shown:
            return hide()
        box.delete(0, "end")
        for n in shown:
            box.insert("end", n)
        box.configure(height=len(shown))
        x = entry.winfo_rootx() - dialog.winfo_rootx()
        y = entry.winfo_rooty() - dialog.winfo_rooty() + entry.winfo_height()
        box.place(x=x, y=y, width=max(entry.winfo_width(), 240))
        box.lift()

    def accept(_e=None):
        sel = box.curselection()
        if not sel:
            return "break"
        head, _tail = current_token()
        var.set(", ".join(split_people(head) + [shown[sel[0]]]) + ", ")
        hide()
        entry.focus_set()
        entry.icursor("end")
        return "break"

    def on_key(ev):
        if ev.keysym in ("Up", "Down", "Return", "Tab", "Escape", "Shift_L", "Shift_R", "Control_L", "Control_R"):
            return
        show()

    def on_down(_e):
        if box.winfo_ismapped():
            box.focus_set()
            box.selection_clear(0, "end")
            box.selection_set(0)
            box.activate(0)
            return "break"

    def on_escape(_e):
        if box.winfo_ismapped():
            hide()
            return "break"

    def lost_focus(_e):
        dialog.after(250, lambda: hide() if dialog.focus_get() is not box else None)

    entry.bind("<KeyRelease>", on_key, add="+")
    entry.bind("<Down>", on_down, add="+")
    entry.bind("<Escape>", on_escape, add="+")
    entry.bind("<FocusOut>", lost_focus, add="+")
    box.bind("<Return>", accept)
    box.bind("<ButtonRelease-1>", accept)
    box.bind("<Escape>", lambda e: (hide(), entry.focus_set(), "break")[-1])


class UnosMixin:
    """Metode glavnog prozora za unose: dodavanje, izmjena, brisanje, statusi i tipovi."""

    # Briše označeni unos: pita za potvrdu, a unos se ne briše trajno nego ide u koš (gumb "Trash").
    def delete(self):
        i = self.selected()
        if i is not None and messagebox.askyesno(
            "Brisanje", f"Premjestiti ovaj unos u koš? Možete ga vratiti u roku od {TRASH_DAYS} dana."
        ):
            self.db.delete_entry(i)  # unos ostaje u bazi, ali je označen kao izbrisan (koš)
            self.save()
            self.refresh()
            self.refresh_trash_window()

    # Dvoklik ili tipka Enter na unosu otvara prozor za izmjenu.
    def edit_selected(self):
        i = self.selected()
        if i is not None:
            self.entry_dialog(i)

    # Desni klik na unos: ako je u unosu student (status za djecu), nudi meni sa izmjenom unosa
    # i izvješće po osobi (Person report) za svaku osobu iz unosa. Ostali unosi nemaju meni.
    def on_right_click(self, ev):
        row = self.tree.identify_row(ev.y)
        if not row:
            return
        self.tree.selection_set(row)
        i = int(row)
        e = self.db.get_entry(i)
        people = split_people(e.get("person", ""))
        if not people or not self.db.statuses().get(e.get("status")):
            return
        menu = tk.Menu(
            self, tearoff=0, bg=CARD, fg=TEXT, activebackground=SEL, activeforeground=TEXT, font=("Segoe UI", 10)
        )
        menu.add_command(label="Uredi unos", command=lambda: self.entry_dialog(i))
        menu.add_separator()
        for name in people:
            menu.add_command(label=f"Izvješće o osobi – {name}", command=lambda n=name: self.open_person(n))
        try:
            menu.tk_popup(ev.x_root, ev.y_root)
        finally:
            menu.grab_release()

    # Prozor za dodavanje novog unosa ili izmjenu postojećeg (kad je zadan idx).
    def entry_dialog(self, idx=None):
        # e = unos koji se mijenja (prazno ako dodajemo novi)
        e = self.db.get_entry(idx) if idx is not None else {}
        w = self.popup("Uređivanje unosa" if e else "Novi unos")
        now = datetime.now().strftime("%H:%M") if self.cur == date.today() else "08:00"
        # v = vrijednosti polja u prozoru (naziv, datum, vrijeme, osoba, status, vrtić, skupina, razred, odjeljenje, tip)
        v = {
            "title": tk.StringVar(value=e.get("title", "")),
            "date": tk.StringVar(value=e.get("date", self.cur.isoformat())),
            "time": tk.StringVar(value=e.get("time", now)),
            "person": tk.StringVar(value=e.get("person", "")),
            "status": tk.StringVar(value=e.get("status") or "(nema)"),
            "kindergarten": tk.StringVar(value=e.get("kindergarten", "")),
            "group": tk.StringVar(value=e.get("group", "")),
            "grade": tk.StringVar(value=e.get("grade", "")),
            "section": tk.StringVar(value=e.get("section", "")),
            "type": tk.StringVar(value=e.get("type", (list(self.db.types()) or [""])[0])),
        }
        # Prozor je velik i može se razvlačiti; polje za bilješke zauzima sav slobodan prostor
        w.geometry("780x790")
        w.minsize(560, 560)
        w.columnconfigure(1, weight=1)
        w.rowconfigure(8, weight=1)
        # Već upisana imena osoba za padajući meni "+ dodaj s popisa"
        known = people_names(self.db)  # imena iz unosa + iz baze vrtića
        # (naziv, ključ, red u prozoru) – redovi 2 i 3 su status i skupina, a 7 i 8 tip i bilješke
        fields = [
            ("Što sam radila", "title", 0),
            ("Osobe (odvojite zarezom)", "person", 1),
            ("Datum (GGGG-MM-DD)", "date", 4),
            ("Vrijeme (HH:MM)", "time", 5),
        ]
        for label, key, r in fields:
            tk.Label(w, text=label, bg=BG, fg=TEXT).grid(row=r, column=0, sticky="w", pady=4, padx=(0, 10))
            if key == "person":
                # Polje za imena (može ih biti više, npr. oba roditelja) + izbor već upisanih imena
                pf = tk.Frame(w, bg=BG)
                pf.grid(row=r, column=1, sticky="ew", pady=4)
                pe = tk.Entry(pf, textvariable=v[key], relief="flat")
                pe.pack(side="left", fill="x", expand=True)
                attach_name_autocomplete(w, pe, v[key], known)  # lista prijedloga dok kucaš
                pick = tk.StringVar(value="+ dodaj s popisa")
                pc = ttk.Combobox(pf, textvariable=pick, values=known, state="readonly", width=16)
                pc.pack(side="left", padx=(6, 0))

                # Izabrano ime se dodaje na kraj polja (ako već nije upisano)
                def add_person(ev=None, pick=pick):
                    cur = split_people(v["person"].get())
                    if pick.get() in known and pick.get() not in cur:
                        v["person"].set(", ".join(cur + [pick.get()]))
                    pick.set("+ dodaj s popisa")

                pc.bind("<<ComboboxSelected>>", add_person)
            else:
                tk.Entry(w, textvariable=v[key], relief="flat").grid(row=r, column=1, sticky="ew", pady=4)

        # Status osobe: izbor iz liste + gumb za dodavanje novog statusa (Parent, Student, Teacher...)
        tk.Label(w, text="Status osobe", bg=BG, fg=TEXT).grid(row=2, column=0, sticky="w", pady=4, padx=(0, 10))
        sf = tk.Frame(w, bg=BG)
        sf.grid(row=2, column=1, sticky="ew", pady=4)
        sc = ttk.Combobox(sf, textvariable=v["status"], values=["(nema)"] + list(self.db.statuses()), state="readonly")
        sc.pack(side="left", fill="x", expand=True)

        # Vrtić i skupina: vide se samo za djecu, a popunjavaju se sami prema imenu djeteta
        cl = tk.Label(w, text="Vrtić i skupina", bg=BG, fg=TEXT)
        cl.grid(row=3, column=0, sticky="nw", pady=4, padx=(0, 10))
        cf = tk.Frame(w, bg=BG)
        cf.grid(row=3, column=1, sticky="w", pady=4)
        tk.Label(cf, text="Vrtić", bg=BG, fg=TEXT).grid(row=0, column=0)
        tk.Entry(cf, textvariable=v["kindergarten"], width=20, relief="flat").grid(row=0, column=1, padx=(6, 18))
        tk.Label(cf, text="Skupina", bg=BG, fg=TEXT).grid(row=0, column=2)
        tk.Entry(cf, textvariable=v["group"], width=20, relief="flat").grid(row=0, column=3, padx=6)
        poruka = tk.Label(cf, bg=BG, fg=stil.SVIJETLO)
        skupine_djece = self.db.skupine_djece()
        zadnje = None  # zadnji automatski upisani (vrtić, skupina)

        # Upisuje vrtić i skupinu kad se promijeni dijete. Ono što je korisnica sama upisala, i skupina
        # spremljena uz stari unos (dijete je otad moglo promijeniti skupinu), ostaje dok je dijete isto.
        def fill_group(*_a):
            nonlocal zadnje
            vrtic, skupina, tekst = vrtic_i_skupina(v["person"].get(), skupine_djece)
            upisano = v["kindergarten"].get() or v["group"].get()
            if (vrtic, skupina) != zadnje and not (zadnje is None and upisano):
                v["kindergarten"].set(vrtic)
                v["group"].set(skupina)
            zadnje = vrtic, skupina
            poruka.config(text=tekst)
            if tekst:
                poruka.grid(row=1, column=0, columnspan=4, sticky="w")
            else:
                poruka.grid_remove()

        v["person"].trace_add("write", fill_group)
        fill_group()

        # Razred i odjeljenje: u istom redu umjesto vrtića i skupine, za školske statuse (npr. Đak)
        rl = tk.Label(w, text="Razred i odjeljenje", bg=BG, fg=TEXT)
        rl.grid(row=3, column=0, sticky="w", pady=4, padx=(0, 10))
        rf = tk.Frame(w, bg=BG)
        rf.grid(row=3, column=1, sticky="w", pady=4)
        tk.Label(rf, text="Razred", bg=BG, fg=TEXT).pack(side="left")
        tk.Entry(rf, textvariable=v["grade"], width=6, relief="flat").pack(side="left", padx=(6, 18))
        tk.Label(rf, text="Odjeljenje", bg=BG, fg=TEXT).pack(side="left")
        tk.Entry(rf, textvariable=v["section"], width=6, relief="flat").pack(side="left", padx=6)

        # Prikazuje red koji odabrani status traži: vrtić i skupinu, razred i odjeljenje ili ništa
        def update_class(ev=None):
            status = v["status"].get()
            skolski = status in self.db.skolski_statusi()
            vrticki = not skolski and self.db.statuses().get(status)
            for prikazi, polja in ((vrticki, (cl, cf)), (skolski, (rl, rf))):
                for x in polja:
                    x.grid() if prikazi else x.grid_remove()

        # Gumb "+ Novi status": otvara mali prozor, a novi status se odmah odabere u listi
        def new_status():
            def done(name):
                sc.configure(values=["(nema)"] + list(self.db.statuses()))
                v["status"].set(name)
                update_class()

            self.status_dialog(done, w)

        sc.bind("<<ComboboxSelected>>", update_class)
        self.btn(sf, "+ Novi status", new_status, "#f0d9ef")
        update_class()

        tk.Label(w, text="Tip", bg=BG, fg=TEXT).grid(row=7, column=0, sticky="w", pady=4)
        ttk.Combobox(w, textvariable=v["type"], values=list(self.db.types()), state="readonly").grid(
            row=7, column=1, sticky="ew", pady=4
        )
        # Veliko polje za bilješke sa klizačem
        tk.Label(w, text="Bilješke", bg=BG, fg=TEXT).grid(row=8, column=0, sticky="nw", pady=4)
        nf = tk.Frame(w, bg=BG)
        nf.grid(row=8, column=1, sticky="nsew", pady=4)
        sb = tk.Scrollbar(nf)
        sb.pack(side="right", fill="y")
        notes = tk.Text(nf, wrap="word", relief="flat", font=("Segoe UI", 11), padx=8, pady=6, yscrollcommand=sb.set)
        notes.pack(side="left", fill="both", expand=True)
        sb.config(command=notes.yview)
        notes.insert("1.0", e.get("notes", ""))

        # Klik na "Gotovo": provjeri unos, spremi ga i osvježi listu
        def ok():
            try:
                d = datetime.strptime(v["date"].get(), "%Y-%m-%d").date()
                datetime.strptime(v["time"].get(), "%H:%M")
            except ValueError:
                return messagebox.showerror("Pogreška", "Datum upišite kao GGGG-MM-DD, a vrijeme kao HH:MM.", parent=w)
            if not v["title"].get().strip():
                return messagebox.showerror("Pogreška", "Upišite što ste radili.", parent=w)
            new = {k: x.get().strip() for k, x in v.items()}
            new["notes"] = notes.get("1.0", "end").strip()
            new["person"] = ", ".join(split_people(new["person"]))  # uredno: "Ime, Ime"
            if new["status"] == "(nema)":
                new["status"] = ""
            # vrtić i skupina samo za vrtićku djecu, a razred i odjeljenje samo za đake
            skolski = self.db.skolski_statusi()
            dijete = self.db.statuses().get(new["status"])
            if not dijete or new["status"] in skolski:
                new["kindergarten"] = new["group"] = ""
            # razred iz starijih verzija (uz status Dijete) ne smije se izgubiti pri izmjeni unosa
            if not dijete or (new["status"] not in skolski and e.get("status") in skolski):
                new["grade"] = new["section"] = ""
            self.db.save_entry(new, idx)
            self.cur = d
            self.save()
            self.refresh()
            w.destroy()

        # Gumb "Gotovo" (i tipka Enter)
        bf = tk.Frame(w, bg=BG)
        bf.grid(row=10, column=0, columnspan=2, sticky="e", pady=(10, 0))
        self.btn(bf, "Odustani", w.destroy, "#fcdce1")  # zatvara prozor bez čuvanja
        self.btn(bf, "Gotovo", ok, "#cde9dc")
        w.bind("<Return>", lambda ev: ok() if ev.widget is not notes else None)
        w.bind("<Control-Return>", lambda ev: ok())  # Ctrl+Enter čuva i dok pišete bilješke
        w.bind("<Escape>", lambda ev: w.destroy())  # tipka Esc = Cancel

    # Mali prozor za novi status osobe (npr. "Psiholog"): naziv + što se uz njega upisuje
    # (ništa, vrtić i skupina ili razred i odjeljenje). Poslije dodavanja poziva on_done(ime); parent je prozor iz kojeg je otvoren.
    def status_dialog(self, on_done, parent=None):
        w = self.popup("Novi status")
        name, vrsta = tk.StringVar(), tk.StringVar(value="ostali")
        tk.Label(w, text="Naziv statusa", bg=BG, fg=TEXT).grid(row=0, column=0, sticky="w", padx=(0, 10))
        tk.Entry(w, textvariable=name, width=28, relief="flat").grid(row=0, column=1, pady=4)
        vrste = (
            ("ostali", "Odrasla osoba ili ostalo"),
            ("vrtic", "Dijete u vrtiću (vrtić i skupina upisuju se sami)"),
            ("skola", "Đak (upisuju se razred i odjeljenje)"),
        )
        for r, (kljuc, tekst) in enumerate(vrste, start=1):
            tk.Radiobutton(
                w, text=tekst, variable=vrsta, value=kljuc, bg=BG, fg=TEXT, activebackground=BG, selectcolor=CARD
            ).grid(row=r, column=0, columnspan=2, sticky="w", pady=2)

        # Zatvara mali prozor i vraća fokus na prozor za unos
        def close():
            w.destroy()
            if parent is not None and parent.winfo_exists():
                parent.grab_set()

        # i zatvaranje na X mora vratiti fokus (grab) prozoru za unos, inače on prestaje biti modalan
        w.protocol("WM_DELETE_WINDOW", close)

        # Dodaje novi status i čuva ga
        def ok():
            n = name.get().strip()
            if not n:
                return messagebox.showerror("Pogreška", "Upišite naziv.", parent=w)
            self.db.add_status(n, vrsta.get() != "ostali", skolski=vrsta.get() == "skola")
            self.save()
            close()
            on_done(n)

        bf = tk.Frame(w, bg=BG)
        bf.grid(row=4, column=0, columnspan=2, sticky="e", pady=(10, 0))
        self.btn(bf, "Dodaj status", ok, "#cde9dc")

    # Prozor za novi tip događaja: naziv i boja.
    def type_dialog(self):
        w = self.popup("Novi tip")
        w.columnconfigure(1, weight=1)
        name, color = tk.StringVar(), tk.StringVar(value=PALETTE[0])
        tk.Label(w, text="Naziv tipa", bg=BG, fg=TEXT).grid(row=0, column=0, sticky="w", padx=(0, 12), pady=5)
        tk.Entry(w, textvariable=name, width=30, relief="flat").grid(row=0, column=1, sticky="ew", pady=5)
        tk.Label(w, text="Boja", bg=BG, fg=TEXT).grid(row=1, column=0, sticky="nw", padx=(0, 12), pady=8)
        boje = tk.Frame(w, bg=BG)
        boje.grid(row=1, column=1, sticky="w", pady=5)
        preview = tk.Label(w, text="Pregled boje", bg=color.get(), fg=TEXT, padx=14, pady=5)
        preview.grid(row=2, column=1, sticky="w", pady=(2, 5))

        # Izbor boje iz ponuđene palete
        def pick(c):
            color.set(c)
            preview.config(bg=c)

        for n, c in enumerate(PALETTE):
            tk.Button(boje, bg=c, width=5, bd=0, command=lambda c=c: pick(c)).grid(
                row=n // 3, column=n % 3, padx=3, pady=3
            )

        # Izbor bilo koje druge boje (prozor za izbor boje)
        def custom():
            c = colorchooser.askcolor(parent=w)[1]
            if c:
                pick(c)

        tk.Button(boje, text="Druga boja…", command=custom, bd=0, bg=CARD, fg=TEXT, padx=8).grid(
            row=0, column=3, rowspan=2, padx=(12, 0)
        )

        # Dodaje novi tip i sprema ga
        def ok():
            n = name.get().strip()
            if not n:
                return messagebox.showerror("Pogreška", "Upišite naziv.", parent=w)
            self.db.add_type(n, color.get())
            self.save()
            self.refresh()
            w.destroy()

        bf = tk.Frame(w, bg=BG)
        bf.grid(row=3, column=0, columnspan=2, sticky="e", pady=(12, 0))
        self.btn(bf, "Odustani", w.destroy, "#fcdce1")
        self.btn(bf, "Dodaj tip", ok, "#cde9dc")
