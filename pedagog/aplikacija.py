"""Glavni prozor aplikacije."""

import re
import sys
import tkinter as tk
from datetime import date, datetime, timedelta
from tkinter import filedialog, messagebox, ttk

from . import stil
from .config import BG, CARD, EXTRA_SHORTCUTS, SEL, SHORTCUTS, TEXT, read_app_settings
from .izvjestaji import PersonReportWindow, build_pdf, day_report_data, status_text
from .kanta import TrashWindow
from .kontakti import ContactsWindow
from .migracija import preuzmi_iz_korisnickog_foldera
from .podaci import PodaciMixin
from .podsjetnici import PodsjetniciMixin
from .pomocne import hr_datum, open_file
from .pregled import PregledWindow
from .sesija import SesijaMixin
from .sigurnost import setup_or_login
from .staziranje import StaziranjeWindow
from .tipkovnica import ispravi_unos
from .unos import UnosMixin
from .vrtic import VrticWindow
from .zakoni import LawsWindow

# Windows High-DPI: mora se pokrenuti prije kreiranja prvog Tk prozora (oštar tekst na skaliranju 125-200%).
if sys.platform == "win32":
    import ctypes

    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass


class App(SesijaMixin, PodaciMixin, UnosMixin, PodsjetniciMixin, tk.Tk):
    """Glavni prozor: lista unosa za odabrani dan (ili sedmicu / mjesec) i sva gumbi."""

    # Pravi prozor: učitava podatke, postavlja stil, gradi izgled i prikazuje unose.
    def __init__(self):
        super().__init__()
        self.title("Pancho")
        self.geometry("1240x640")
        self.configure(bg=BG)
        self.withdraw()
        stil.polja_za_unos(self)
        ispravi_unos(self)  # prije prijave, jer i lozinka može imati č, ć, đ
        self.locked = False
        self.db = None
        try:
            self.fernet, self.username, self.data_key = setup_or_login(self)
        except RuntimeError as exc:
            messagebox.showerror("Sigurnost", str(exc), parent=self)
            self.destroy()
            return
        if self.fernet is None:
            self.destroy()
            return
        try:
            self.db = self._read_data()
        except RuntimeError as exc:
            messagebox.showerror("Podaci", str(exc), parent=self)
            self.destroy()
            return
        self.settings = read_app_settings()
        self._last_activity = datetime.now().timestamp()
        self._last_auto_backup = 0.0
        self._activity_guard = False
        self.bind_all("<Key>", self._touch_activity, add="+")
        self.bind_all("<Button>", self._touch_activity, add="+")
        self._schedule_security_checks()
        self.purge_trash()  # trajno ukloni unose koji su u košu predugo
        self.cur = date.today()
        self.style_setup()
        self.build()
        self.refresh()
        self.after(1500, self.check_reminders)  # počni provjeru podsjetnika
        self.setup_shortcuts()  # poveži prečaci na tastaturi
        self.deiconify()

    # Neuhvaćena greška u nekoj radnji (npr. disk je pun pa spremanje ne uspije): prikaži je korisnici.
    # Bez ovoga Tkinter grešku samo ispiše u konzolu, a korisnica misli da je sve spremljeno.
    def report_callback_exception(self, exc, val, tb):
        import traceback

        traceback.print_exception(exc, val, tb)
        try:
            self.log_activity(f"Greška: {exc.__name__}")
            messagebox.showerror("Greška", f"Radnja nije uspjela.\n\n{val}", parent=self)
        except Exception:
            pass

    # Boje i izgled tablice (naslovi stupac, označeni red).
    def style_setup(self):
        s = ttk.Style(self)
        s.theme_use("clam")
        stil.polja_za_unos(self)  # boje ttk polja vrijede samo za temu koja je uključena
        s.configure(
            "Treeview",
            background=CARD,
            fieldbackground=CARD,
            foreground=TEXT,
            rowheight=32,
            font=("Segoe UI", 10),
            borderwidth=0,
        )
        s.configure(
            "Treeview.Heading", background="#c4dfe5", foreground=TEXT, font=("Segoe UI", 10, "bold"), relief="flat"
        )
        s.configure("Treeview.Heading", anchor="w", padding=(6, 5))  # naslovi poravnati s tekstom ispod njih
        s.map("Treeview", background=[("selected", SEL)], foreground=[("selected", TEXT)])
        # Trake napretka (plan stažiranja)
        s.configure(
            "Horizontal.TProgressbar",
            background="#cde9dc",
            lightcolor="#cde9dc",
            darkcolor="#cde9dc",
            troughcolor=CARD,
            bordercolor="#e3cfd9",
        )
        # Ujednačen izgled polja za unos: tanki obrub, bez dodatnog okvira oko kućica
        self.option_add("*Entry.highlightThickness", 1)
        self.option_add("*Entry.highlightBackground", "#e3cfd9")
        self.option_add("*Entry.highlightColor", SEL)
        self.option_add("*Text.highlightThickness", 1)
        self.option_add("*Text.highlightBackground", "#e3cfd9")
        self.option_add("*Text.highlightColor", SEL)
        self.option_add("*Checkbutton.highlightThickness", 0)

    # Pravi jedan obojeni gumb i stavlja ga u zadani dio prozora (side=None: raspored ostaje pozivatelju).
    def btn(self, parent, text, cmd, color="#f0d9ef", side="left"):
        b = tk.Button(
            parent,
            text=text,
            command=cmd,
            bg=color,
            fg=TEXT,
            bd=0,
            font=("Segoe UI", 10, "bold"),
            padx=14,
            pady=6,
            cursor="hand2",
            activebackground=SEL,
            activeforeground=TEXT,
        )
        if side:
            b.pack(side=side, padx=4)
        return b

    # Pravi mali prozor (dijalog) u bojama aplikacije.
    def popup(self, title):
        w = tk.Toplevel(self)
        w.title(title)
        w.configure(bg=BG, padx=20, pady=16)
        w.transient(self)
        w.grab_set()
        return w

    # Otvara zajednički meni za pomoćne radnje.
    def open_other_menu(self, button):
        menu = tk.Menu(
            self, tearoff=0, bg=CARD, fg=TEXT, activebackground=SEL, activeforeground=TEXT, font=("Segoe UI", 10)
        )
        menu.add_command(label="Spremi", command=self.save)
        menu.add_command(label="Koš za smeće", command=self.open_trash)
        menu.add_command(label="Sigurnosna kopija", command=self.backup_data)
        menu.add_command(label="Vraćanje iz kopije", command=self.restore_data)
        menu.add_command(label="Evidencija aktivnosti", command=self.show_activity)
        menu.add_command(label="Izvoz / uvoz", command=self.import_export_data)
        menu.add_command(label="Nešifrirani izvoz (JSON)", command=self.export_json)
        menu.add_command(label="Uvoz iz JSON-a", command=self.import_json)
        menu.add_separator()
        menu.add_command(label="Promjena lozinke", command=self.change_password)
        menu.add_command(label="Novi ključ za oporavak", command=self.new_recovery_key)
        menu.add_command(label="Zaključaj", command=self.lock_now)
        menu.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())

    # Gradi izgled glavnog prozora, odozgo prema dolje.
    def build(self):
        # Naslov aplikacije i datum koji je trenutno otvoren
        tk.Label(self, text="Pancho", bg=BG, fg=TEXT, font=("Segoe UI", 20, "bold")).pack(pady=(14, 2))
        self.day_lbl = tk.Label(self, bg=BG, fg=TEXT, font=("Segoe UI", 12))
        self.day_lbl.pack()

        # Gumbi za kretanje kroz dane
        nav = tk.Frame(self, bg=BG)
        nav.pack(pady=6)
        self.btn(nav, "◀", lambda: self.move(-1), "#fcdce1")
        self.btn(nav, "Danas", lambda: self.goto(date.today()), "#ffe6bb")
        self.btn(nav, "▶", lambda: self.move(1), "#fcdce1")
        self.btn(nav, "Idi na datum…", self.pick_date, "#e9ecce")

        # Traka s gumbima (novi unos, tip, zakoni, osoba), izborom prikaza i pretragom
        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x", padx=16, pady=6)
        self.btn(bar, "+ Novi unos", lambda: self.entry_dialog(), "#cde9dc")
        self.btn(bar, "+ Novi tip", self.type_dialog, "#f0d9ef")
        self.btn(bar, "Izbriši", self.delete, "#fcdce1")
        self.btn(bar, "Zakoni i pravilnici", self.open_laws, "#c4dfe5")
        self.btn(bar, "Kontakti", self.open_contacts, "#cde9dc")
        self.btn(bar, "Vrtić", self.open_vrtic, "#f0d9ef")
        self.btn(bar, "Baza podataka", self.open_pregled, "#ffe6bb")
        self.view = tk.StringVar(value="Dan")
        cb = ttk.Combobox(
            bar, textvariable=self.view, state="readonly", width=8, values=["Dan", "Tjedan", "Mjesec", "Sve"]
        )
        cb.pack(side="right", padx=4)
        cb.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        tk.Label(bar, text="Prikaz:", bg=BG, fg=TEXT).pack(side="right")
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *a: self.refresh())
        self.search_entry = tk.Entry(bar, textvariable=self.search, width=16, relief="flat")
        self.search_entry.pack(side="right", padx=(0, 14))
        tk.Label(bar, text="Pretraga:", bg=BG, fg=TEXT).pack(side="right")

        # Tablica sa unosima
        cols = ("date", "time", "activity", "person", "status", "type")
        self.tree = ttk.Treeview(self, columns=cols, show="headings", selectmode="browse")
        for c, t, w in zip(
            cols, ("Datum", "Vrijeme", "Područje Rada", "Osobe", "Status", "Tip"), (95, 65, 300, 190, 140, 140)
        ):
            self.tree.heading(c, anchor="w", text=t)
            self.tree.column(c, width=w, anchor="w")
        self.tree.pack(fill="both", expand=True, padx=16, pady=(4, 6))
        self.tree.bind("<Double-1>", lambda e: self.edit_selected())
        self.tree.bind("<Button-3>", self.on_right_click)  # desni klik: meni za studenta
        if sys.platform == "darwin":  # na Macu: Button-2 ili Ctrl + klik
            self.tree.bind("<Button-2>", self.on_right_click)
            self.tree.bind("<Control-Button-1>", self.on_right_click)
        self.tree.bind("<Delete>", lambda e: self.delete())  # tipka Delete: u koš
        self.tree.bind("<Return>", lambda e: self.edit_selected())  # tipka Enter: izmjena
        # Red ispod tablice: broj unosa i ukupno vrijeme
        self.total = tk.Label(self, bg=BG, fg=TEXT, font=("Segoe UI", 10, "bold"))
        self.total.pack(pady=(0, 6))
        # Gumbi na dnu: izvješće za kraj dana u PDF-u i podsjetnici
        foot = tk.Frame(self, bg=BG)
        foot.pack(pady=(0, 4))
        self.btn(foot, "Plan i program stažiranja", self.open_staziranje, "#cde9dc")
        self.btn(foot, "Dnevno izvješće (PDF)", self.export_pdf, "#ffe6bb")
        self.btn(foot, "Izvješće o osobi", self.open_person, "#ffe6bb")
        self.btn(foot, "Podsjetnici", self.open_reminders, "#f0d9ef")
        self.btn(foot, "Postavke", self.open_settings, "#c4dfe5")
        other_btn = self.btn(foot, "Ostalo", lambda: self.open_other_menu(other_btn), "#c4dfe5")

        # Mali podsjetnik na najvažnije prečaci (cijela lista: F1)
        k = "Cmd" if sys.platform == "darwin" else "Ctrl"
        tk.Label(
            self,
            text=f"Prečaci:  {k}+N novi unos  ·  {k}+R podsjetnik  ·  {k}+S PDF izvješće  ·  F1 svi prečaci",
            bg=BG,
            fg="#a58a9c",
            font=("Segoe UI", 9),
        ).pack(pady=(0, 8))

    # Povezuje tipka iz SHORTCUTS sa radnjama. Za slova se isto radi i kad je uključen Caps Lock.
    def setup_shortcuts(self):
        mod = "Command" if sys.platform == "darwin" else "Control"
        for seq, _, _, method in SHORTCUTS:
            seq = seq.replace("Mod", mod)
            variants = [seq]
            m = re.fullmatch(r"<(\w+)-([a-z])>", seq)
            if m:
                variants.append(f"<{m.group(1)}-{m.group(2).upper()}>")
            for v in variants:
                self.bind_all(v, lambda ev, name=method: self.run_shortcut(name))

    # Izvršava radnju prečaci, osim ako je otvoren prozor za unos (da se ne otvori novi usred pisanja).
    def run_shortcut(self, method):
        if not self.grab_current() and not self.locked:
            getattr(self, method)()
        return "break"

    # Ctrl+F: prebacuje kursor u polje za pretragu u glavnom prozoru.
    def focus_search(self):
        self.deiconify()
        self.lift()
        self.focus_force()
        self.search_entry.focus_set()
        self.search_entry.select_range(0, "end")

    # F5, Alt+Lijevo, Alt+Desno: skok na danas, dan unazad, dan naprijed.
    def go_today(self):
        self.goto(date.today())

    def go_prev(self):
        self.move(-1)

    def go_next(self):
        self.move(1)

    # F1: prozor sa popisom svih prečac.
    def show_shortcuts(self):
        w = self.popup("Prečaci na tipkovnici")
        tk.Label(w, text="Prečaci na tipkovnici", bg=BG, fg=TEXT, font=("Segoe UI", 16, "bold")).grid(
            row=0, column=0, columnspan=2, pady=(0, 10)
        )
        mac = sys.platform == "darwin"
        rows = [(label.replace("Ctrl", "Cmd") if mac else label, desc) for _, label, desc, _ in SHORTCUTS]
        rows += EXTRA_SHORTCUTS
        for r, (key, desc) in enumerate(rows, start=1):
            tk.Label(w, text=key, bg="#f0d9ef", fg=TEXT, font=("Segoe UI", 10, "bold"), padx=8, pady=2).grid(
                row=r, column=0, sticky="ew", padx=(0, 14), pady=3
            )
            tk.Label(w, text=desc, bg=BG, fg=TEXT, anchor="w").grid(row=r, column=1, sticky="w")
        bf = tk.Frame(w, bg=BG)
        bf.grid(row=len(rows) + 1, column=0, columnspan=2, sticky="e", pady=(12, 0))
        self.btn(bf, "Zatvori", w.destroy, "#cde9dc")

    # Otvara koš za smeće (ako je već otvorena, samo je vraća naprijed).
    def open_trash(self):
        w = getattr(self, "trash_win", None)
        if w is not None and w.winfo_exists():
            w.deiconify()
            w.lift()
            w.focus_force()
        else:
            self.trash_win = TrashWindow(self)

    # Ako je koš otvorena, osvježi njenu listu.
    def refresh_trash_window(self):
        w = getattr(self, "trash_win", None)
        if w is not None and w.winfo_exists():
            w.refresh()

    # Otvara prozor sa kontaktima (ako je već otvoren, osvježi ga i vrati naprijed).
    def open_contacts(self):
        w = getattr(self, "contacts_win", None)
        if w is not None and w.winfo_exists():
            w.refresh()
            w.deiconify()
            w.lift()
            w.focus_force()
        else:
            self.contacts_win = ContactsWindow(self)

    # Otvara prozor "Vrtić" (objekti, skupine, djeca, odgojitelji, asistenti, stručni tim).
    def open_vrtic(self):
        w = getattr(self, "vrtic_win", None)
        if w is not None and w.winfo_exists():
            w.deiconify()
            w.lift()
            w.focus_force()
        else:
            self.vrtic_win = VrticWindow(self)

    # Otvara prozor "Plan i program stažiranja" (faze, statistika, stručne obveze).
    def open_staziranje(self):
        w = getattr(self, "staz_win", None)
        if w is not None and w.winfo_exists():
            w.deiconify()
            w.lift()
            w.focus_force()
        else:
            self.staz_win = StaziranjeWindow(self)

    # Ako je prozor stažiranja otvoren, prikaže ono što je vraćeno iz koša.
    def refresh_staziranje(self):
        w = getattr(self, "staz_win", None)
        if w is not None and w.winfo_exists():
            w.osvjezi()

    # Otvara prozor sa zakonima i pravilnicima (ako je već otvoren, samo ga vraća naprijed).
    def open_laws(self):
        w = getattr(self, "laws", None)
        if w is not None and w.winfo_exists():
            w.deiconify()
            w.lift()
            w.focus_force()
        else:
            self.laws = LawsWindow(self)

    # Otvara prozor "Person report" (izvješće po osobi). Ako je ime zadano, odmah prikaže njegov izvješće.
    def open_person(self, name=""):
        w = getattr(self, "person_win", None)
        if w is not None and w.winfo_exists():
            w.destroy()  # reopen fresh so names and dates are up to date
        self.person_win = PersonReportWindow(self, name)

    # Gumb "End of day": pravi PDF izvješće za dan koji je otvoren.
    def export_pdf(self):
        day = self.cur.isoformat()
        entries = [e for e in self.db.entries() if e["date"] == day]
        if not entries:
            return messagebox.showinfo("Nema što izvesti", f"Nema unosa za {day}.", parent=self)
        path = filedialog.asksaveasfilename(
            defaultextension=".pdf",
            filetypes=[("PDF", "*.pdf")],
            initialfile=f"Pancho_{day}.pdf",
            title="Spremi dnevno izvješće",
        )
        if not path:
            return
        try:
            build_pdf(path, *day_report_data(self.cur, entries))
        except ImportError:
            return messagebox.showerror("Nedostaje paket", "Jednom pokrenite u terminalu:\n\npip install reportlab")
        except Exception as ex:
            return messagebox.showerror("PDF nije moguće spremiti", str(ex))
        if messagebox.askyesno("Spremljeno", "Izvješće je spremljeno. Otvoriti ga sada?"):
            open_file(path)

    # Pomjera prikaz naprijed/nazad (za 1 dan, 7 dana ili 1 mjesec, zavisno od prikaza).
    def move(self, n):
        if self.view.get() == "Mjesec":
            # Pravi kalendarski mjesec: +30 dana od 31.1. skače na 2.3. i preskoči veljaču.
            m = self.cur.year * 12 + self.cur.month - 1 + n
            year, month = divmod(m, 12)
            month += 1
            days_in_month = (date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)).day
            return self.goto(date(year, month, min(self.cur.day, days_in_month)))
        step = {"Dan": 1, "Tjedan": 7, "Sve": 1}[self.view.get()]
        self.goto(self.cur + timedelta(days=n * step))

    # Prelazi na odabrani datum i osvježava listu.
    def goto(self, d):
        self.cur = d
        self.refresh()

    # Mali prozor za upis datuma na koji želite da pređete.
    def pick_date(self):
        w = self.popup("Idi na datum")
        v = tk.StringVar(value=self.cur.isoformat())
        tk.Label(w, text="Datum (GGGG-MM-DD)", bg=BG, fg=TEXT).pack()
        tk.Entry(w, textvariable=v, relief="flat").pack(pady=6)

        # Prelazi na upisani datum (javlja grešku ako format nije dobar)
        def ok():
            try:
                self.goto(datetime.strptime(v.get(), "%Y-%m-%d").date())
                w.destroy()
            except ValueError:
                messagebox.showerror("Pogreška", "Datum upišite kao GGGG-MM-DD.", parent=w)

        self.btn(w, "Idi", ok, "#cde9dc")
        w.bind("<Return>", lambda e: ok())

    # Spada li datum u trenutni prikaz (Dan / Tjedan / Mjesec / Sve)?
    def in_range(self, d):
        v = self.view.get()
        if v == "Sve":
            return True
        if v == "Dan":
            return d == self.cur
        if v == "Tjedan":
            start = self.cur - timedelta(days=self.cur.weekday())
            return start <= d <= start + timedelta(days=6)
        return (d.year, d.month) == (self.cur.year, self.cur.month)

    # Ponovno puni tablicu: uzima unose za odabrani period, primjenjuje pretragu i boji redove.
    def refresh(self):
        self.day_lbl.config(text=hr_datum(self.cur))
        self.tree.delete(*self.tree.get_children())
        types = self.db.types()
        for c in set(types.values()):
            self.tree.tag_configure("c" + c[1:], background=c)
        # Riječ iz polja za pretragu
        q = self.search.get().lower().strip()
        # Unosi poredani po datumu i vremenu
        rows = [(e["id"], e) for e in self.db.entries()]  # već poredano po datumu i vremenu
        count = 0
        for i, e in rows:
            try:
                d = datetime.strptime(e["date"], "%Y-%m-%d").date()
            except ValueError:
                continue
            if not self.in_range(d):
                continue
            # Polja se spajaju s razmakom, inače bi se našao i tekst nastao spajanjem kraja jednog
            # i početka drugog polja.
            hay = " ".join((e["title"], e["type"], e.get("notes", ""), e.get("person", ""), status_text(e)))
            if q and q not in hay.lower():
                continue
            color = types.get(e["type"], "#ffffff")
            self.tree.insert(
                "",
                "end",
                iid=str(i),
                tags=("c" + color[1:],),
                values=(e["date"], e["time"], e["title"], e.get("person", ""), status_text(e), e["type"]),
            )
            count += 1
        self.total.config(text=f"Unosa: {count}")

    # Vraća redni broj označenog unosa (ili None ako ništa nije označeno).
    def selected(self):
        sel = self.tree.selection()
        return int(sel[0]) if sel else None

    # Otvara tablični pregled cijele baze (sa filterima).
    def open_pregled(self):
        w = getattr(self, "pregled_win", None)
        if w is not None and w.winfo_exists():
            w.osvjezi()
            w.deiconify()
            w.lift()
            w.focus_force()
        else:
            self.pregled_win = PregledWindow(self)


def pokreni():
    """Pokretanje aplikacije."""
    preuzmi_iz_korisnickog_foldera()  # jednokratno: podaci iz starog mjesta u folder aplikacije
    App().mainloop()
