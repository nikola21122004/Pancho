"""Podsjetnici: lista, izmjena i iskočni prozor kad dođe vrijeme."""

import tkinter as tk
from datetime import datetime, timedelta
from tkinter import messagebox, ttk

from .config import BG, CARD, TEXT
from .pomocne import fmt_date

# Prozor sa popisom podsjetnika: dodavanje, izmjena (dvoklik) i brisanje.
# Kad dođe vrijeme, glavni prozor prikaže mali prozorčić (App.show_reminder).
STANJA = {"waiting": "čeka", "shown": "prikazan", "done": "gotovo"}  # stanje podsjetnika na popisu


class ReminderWindow(tk.Toplevel):
    # Gradi prozor: naslov, gumbi i tablica sa podsjetnicima.
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Podsjetnici")
        self.geometry("900x520")
        self.configure(bg=BG)
        tk.Label(self, text="Podsjetnici", bg=BG, fg=TEXT, font=("Segoe UI", 18, "bold")).pack(pady=(12, 2))
        tk.Label(
            self,
            bg=BG,
            fg=TEXT,
            text="Kad dođe vrijeme, na zaslonu se pojavi mali prozor. Aplikacija mora biti otvorena (može biti smanjena).\n"
            "Obavili ste nešto ranije? Kliknite kućicu u prvom stupcu i podsjetnik se neće pojaviti.",
        ).pack()
        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x", padx=14, pady=8)
        app.btn(bar, "+ Novi podsjetnik", lambda: self.edit(None), "#cde9dc")
        app.btn(bar, "Označi kao gotovo / poništi", self.toggle_selected, "#f0d9ef")
        app.btn(bar, "Izbriši", self.delete, "#fcdce1")
        cols = ("check", "when", "title", "notes", "status")
        self.tree = ttk.Treeview(self, columns=cols, show="headings", selectmode="browse")
        for c, t, w in zip(cols, ("Gotovo", "Kada", "Podsjetnik", "Bilješke", "Stanje"), (70, 150, 230, 300, 90)):
            self.tree.heading(c, anchor="w", text=t)
            self.tree.column(c, width=w, anchor="w")
        self.tree.tag_configure("waiting", background="#ffe6bb")  # čeka da dođe vrijeme
        self.tree.tag_configure("done", foreground="#b8a3af")  # gotov (sivo)
        self.tree.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        self.tree.bind("<Button-1>", self.on_click)  # klik na kvadratić = gotovo / nije gotovo
        self.tree.bind("<Double-1>", self.on_double)  # dvoklik = izmjena
        self.refresh()

    # Ponovno puni tablicu (poredano po datumu i vremenu).
    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        rows = [(r["id"], r) for r in self.app.db.reminders()]
        for i, r in rows:
            note = " ".join(r.get("notes", "").split())
            if len(note) > 60:
                note = note[:60] + "…"
            done = bool(r.get("done"))
            status = "done" if done else ("shown" if r.get("fired") else "waiting")
            self.tree.insert(
                "",
                "end",
                iid=str(i),
                tags=(status,),
                values=("☑" if done else "☐", f'{fmt_date(r["date"])} {r["time"]}', r["title"], note, STANJA[status]),
            )

    # Označi / skini kvačicu "gotovo" na podsjetniku (gotovi podsjetnici se ne prikazuju na zaslonu).
    def toggle(self, i):
        r = self.app.db.get_reminder(i)
        self.app.db.update_reminder(i, done=not r.get("done"))
        self.app.save()
        self.refresh()
        self.tree.selection_set(str(i))

    # Gumb "Označi kao gotovo / poništi": isto za označeni podsjetnik.
    def toggle_selected(self):
        i = self.selected()
        if i is not None:
            self.toggle(i)

    # Klik na kvadratić u prvoj stupcu označava podsjetnik kao gotov (ili vraća nazad).
    def on_click(self, ev):
        if self.tree.identify_region(ev.x, ev.y) == "cell" and self.tree.identify_column(ev.x) == "#1":
            row = self.tree.identify_row(ev.y)
            if row:
                self.toggle(int(row))
                return "break"

    # Dvoklik otvara izmjenu (osim na kvadratiću, da se ne otvori slučajno).
    def on_double(self, ev):
        if self.tree.identify_column(ev.x) != "#1":
            self.edit(self.selected())

    # Redni broj označenog podsjetnika (ili None).
    def selected(self):
        sel = self.tree.selection()
        return int(sel[0]) if sel else None

    # Briše označeni podsjetnik (prvo pita za potvrdu).
    def delete(self):
        i = self.selected()
        if i is not None and messagebox.askyesno("Brisanje", "Izbrisati ovaj podsjetnik?", parent=self):
            self.app.db.delete_reminder(i)
            self.app.save()
            self.refresh()

    # Prozor za novi podsjetnik ili izmjenu postojećeg (kad je zadan idx): naziv, datum, vrijeme, bilješke.
    def edit(self, idx):
        r = self.app.db.get_reminder(idx) if idx is not None else {}
        w = self.app.popup("Uređivanje podsjetnika" if r else "Novi podsjetnik")
        w.geometry("640x560")
        w.minsize(480, 400)
        w.columnconfigure(1, weight=1)
        w.rowconfigure(3, weight=1)
        soon = datetime.now() + timedelta(hours=1)  # početno: za sat vremena, na puni sat
        v = {
            "title": tk.StringVar(value=r.get("title", "")),
            "date": tk.StringVar(value=r.get("date", soon.strftime("%Y-%m-%d"))),
            "time": tk.StringVar(value=r.get("time", soon.strftime("%H:00"))),
            "done": tk.BooleanVar(value=bool(r.get("done"))),
        }
        for n, (label, key) in enumerate(
            [("Podsjetnik", "title"), ("Datum (GGGG-MM-DD)", "date"), ("Vrijeme (HH:MM)", "time")]
        ):
            tk.Label(w, text=label, bg=BG, fg=TEXT).grid(row=n, column=0, sticky="w", pady=4, padx=(0, 10))
            tk.Entry(w, textvariable=v[key], relief="flat").grid(row=n, column=1, sticky="ew", pady=4)
        tk.Label(w, text="Bilješke", bg=BG, fg=TEXT).grid(row=3, column=0, sticky="nw", pady=4)
        nf = tk.Frame(w, bg=BG)
        nf.grid(row=3, column=1, sticky="nsew", pady=4)
        sb = tk.Scrollbar(nf)
        sb.pack(side="right", fill="y")
        notes = tk.Text(nf, wrap="word", relief="flat", font=("Segoe UI", 11), padx=8, pady=6, yscrollcommand=sb.set)
        notes.pack(side="left", fill="both", expand=True)
        sb.config(command=notes.yview)
        notes.insert("1.0", r.get("notes", ""))
        # Kvačica: gotovo unaprijed – takav podsjetnik se neće prikazati na zaslonu
        tk.Checkbutton(
            w,
            text="Već gotovo (neće se pojaviti)",
            variable=v["done"],
            bg=BG,
            fg=TEXT,
            activebackground=BG,
            selectcolor=CARD,
        ).grid(row=4, column=1, sticky="w", pady=4)

        # Klik na "Spremi": provjeri unos i spremi podsjetnik (ponovno se "naoruža", osim ako je gotov)
        def ok():
            try:
                when = datetime.strptime(v["date"].get().strip() + " " + v["time"].get().strip(), "%Y-%m-%d %H:%M")
            except ValueError:
                return messagebox.showerror("Pogreška", "Datum upišite kao GGGG-MM-DD, a vrijeme kao HH:MM.", parent=w)
            if not v["title"].get().strip():
                return messagebox.showerror("Pogreška", "Upišite na što vas treba podsjetiti.", parent=w)
            if (
                when < datetime.now()
                and not v["done"].get()
                and not messagebox.askyesno(
                    "Vrijeme je prošlo",
                    "To je vrijeme već prošlo pa će se podsjetnik odmah pojaviti. Ipak spremiti?",
                    parent=w,
                )
            ):
                return
            new = {
                "title": v["title"].get().strip(),
                "date": when.strftime("%Y-%m-%d"),
                "time": when.strftime("%H:%M"),
                "notes": notes.get("1.0", "end").strip(),
                "fired": False,
                "done": v["done"].get(),
            }
            self.app.db.save_reminder(new, idx)
            self.app.save()
            self.refresh()
            w.destroy()

        bf = tk.Frame(w, bg=BG)
        bf.grid(row=6, column=0, columnspan=2, sticky="e", pady=(10, 0))
        self.app.btn(bf, "Spremi", ok, "#cde9dc")
        w.bind("<Return>", lambda ev: ok() if ev.widget is not notes else None)
        w.bind("<Control-Return>", lambda ev: ok())  # Ctrl+Enter čuva i dok pišete bilješke


class PodsjetniciMixin:
    """Metode glavnog prozora za podsjetnike (provjera, iskočni prozor, otvaranje liste)."""

    # Ctrl+R: odmah otvara formu za novi podsjetnik.
    def new_reminder(self):
        self.open_reminders()
        self.rem_win.edit(None)

    # Svakih 20 sekundi provjerava je li neki podsjetnik stigao na red i prikazuje ga.
    # Podsjetnik se prikaže samo jednom (označi se kao "fired"), čak i kad se aplikacija ponovno pokrene.
    def check_reminders(self):
        if self.locked:  # dok je zaključano ništa ne iskače; stiglo bi se nakon prijave
            self.after(20000, self.check_reminders)
            return
        now = datetime.now()
        shown = 0
        for r in self.db.reminders():
            if r.get("fired") or r.get("done"):
                continue
            # Uspoređuje se pravo vrijeme, ne tekst: "9:00" iz starih podataka bi kao tekst bio "kasniji" od "10:00".
            try:
                when = datetime.strptime(f'{r["date"]} {r["time"]}'.strip(), "%Y-%m-%d %H:%M")
            except ValueError:
                continue
            if when <= now:
                self.db.update_reminder(r["id"], fired=True)
                self.show_reminder(r, shown)
                shown += 1
        if shown:
            self.save()
            self.refresh_reminder_window()
        self.after(20000, self.check_reminders)

    # Mali prozor koji iskoči na zaslonu (dolje desno, uvijek preko ostalih) kad dođe vrijeme podsjetnika.
    # Ako ih iskoči više odjednom, svaki je malo iznad prethodnog.
    def show_reminder(self, r, n=0):
        pink = "#fcdce1"
        w = tk.Toplevel(self)
        w.title("Podsjetnik")
        w.configure(bg=pink, padx=22, pady=16)
        w.attributes("-topmost", True)
        tk.Label(w, text="Podsjetnik", bg=pink, fg=TEXT, font=("Segoe UI", 11, "bold")).pack(anchor="w")
        tk.Label(
            w, text=r["title"], bg=pink, fg=TEXT, font=("Segoe UI", 15, "bold"), wraplength=380, justify="left"
        ).pack(anchor="w", pady=(6, 2))
        tk.Label(w, text=f'{fmt_date(r["date"])}  {r["time"]}', bg=pink, fg=TEXT, font=("Segoe UI", 10)).pack(
            anchor="w"
        )
        if r.get("notes"):
            note = r["notes"] if len(r["notes"]) <= 500 else r["notes"][:500] + "…"
            tk.Label(w, text=note, bg=pink, fg=TEXT, font=("Segoe UI", 11), wraplength=380, justify="left").pack(
                anchor="w", pady=(8, 0)
            )
        row = tk.Frame(w, bg=pink)
        row.pack(anchor="e", pady=(14, 0))

        # "Podsjeti me za 10 min": isti podsjetnik se vraća za 10 minuta
        def snooze():
            t = datetime.now() + timedelta(minutes=10)
            self.db.update_reminder(r["id"], date=t.strftime("%Y-%m-%d"), time=t.strftime("%H:%M"), fired=False)
            self.save()
            self.refresh_reminder_window()
            w.destroy()

        # "Označi kao gotovo": podsjetnik je gotov i dobija kvačicu u listi podsjetnika
        def mark_done():
            self.db.update_reminder(r["id"], done=True)
            self.save()
            self.refresh_reminder_window()
            w.destroy()

        self.btn(row, "Podsjeti me za 10 min", snooze, "#ffe6bb")
        self.btn(row, "Označi kao gotovo", mark_done, "#cde9dc")
        self.btn(row, "U redu", w.destroy, "#f0d9ef")
        w.update_idletasks()
        x = w.winfo_screenwidth() - w.winfo_reqwidth() - 30
        y = w.winfo_screenheight() - w.winfo_reqheight() - 90 - 40 * (n % 5)
        w.geometry(f"+{x}+{y}")
        w.lift()
        self.bell()

    # Otvara prozor sa popisom podsjetnika (ako je već otvoren, samo ga vraća naprijed).
    def open_reminders(self):
        w = getattr(self, "rem_win", None)
        if w is not None and w.winfo_exists():
            w.deiconify()
            w.lift()
            w.focus_force()
        else:
            self.rem_win = ReminderWindow(self)

    # Ako je prozor sa podsjetnicima otvoren, osvježi njegovu listu.
    def refresh_reminder_window(self):
        w = getattr(self, "rem_win", None)
        if w is not None and w.winfo_exists():
            w.refresh()
