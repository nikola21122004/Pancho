"""Kanta za smeće: vraćanje i trajno brisanje obrisanih unosa."""

import tkinter as tk
from tkinter import messagebox, ttk

from .config import BG, TEXT, TRASH_DAYS
from .pomocne import fmt_date


# Prozor sa izbrisanim unosima: vraćanje (Vrati), trajno brisanje i pražnjenje koša.
# Unosi ovdje ostaju TRASH_DAYS dana, a zatim se sami trajno uklone (App.purge_trash).
class TrashWindow(tk.Toplevel):
    # Gradi prozor: naslov, gumbi i tablica sa izbrisanim unosima.
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Koš za smeće")
        self.geometry("900x520")
        self.configure(bg=BG)
        tk.Label(self, text="Koš za smeće", bg=BG, fg=TEXT, font=("Segoe UI", 18, "bold")).pack(pady=(12, 2))
        tk.Label(
            self,
            bg=BG,
            fg=TEXT,
            text=f"Izbrisani unosi ovdje ostaju {TRASH_DAYS} dana, a zatim se trajno uklanjaju.",
        ).pack()
        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x", padx=14, pady=8)
        app.btn(bar, "Vrati", self.restore, "#cde9dc")
        app.btn(bar, "Izbriši zauvijek", self.forever, "#fcdce1")
        app.btn(bar, "Isprazni koš", self.empty, "#ffe6bb")
        cols = ("deleted", "date", "time", "title", "people")
        self.tree = ttk.Treeview(self, columns=cols, show="headings", selectmode="browse")
        for c, t, w in zip(
            cols, ("Izbrisano", "Datum", "Vrijeme", "Što sam radila", "Osobe"), (130, 100, 60, 380, 180)
        ):
            self.tree.heading(c, anchor="w", text=t)
            self.tree.column(c, width=w, anchor="w")
        self.tree.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        self.refresh()

    # Ponovno puni tablicu (najskorije izbrisani su na vrhu).
    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        rows = [(t["id"], t) for t in self.app.db.trash()]  # najskorije izbrisani prvi
        for i, t in rows:
            e = t["entry"]
            self.tree.insert(
                "",
                "end",
                iid=str(i),
                values=(t.get("deleted", ""), e["date"], e["time"], e["title"], e.get("person", "")),
            )

    # Redni broj označenog unosa u košu (ili None).
    def selected(self):
        sel = self.tree.selection()
        return int(sel[0]) if sel else None

    # Vraća označeni unos u dnevnik (na njegov originalni datum).
    def restore(self):
        i = self.selected()
        if i is None:
            return messagebox.showinfo("Vraćanje", "Prvo odaberite unos na popisu.", parent=self)
        e = self.app.db.restore_entry(i)
        self.app.save()
        self.app.refresh()
        self.refresh()
        messagebox.showinfo("Vraćeno", f'Unos je ponovno u dnevniku, na datumu {fmt_date(e["date"])}.', parent=self)

    # Trajno briše označeni unos (prvo pita za potvrdu).
    def forever(self):
        i = self.selected()
        if i is None:
            return messagebox.showinfo("Brisanje", "Prvo odaberite unos na popisu.", parent=self)
        if messagebox.askyesno("Brisanje", "Trajno izbrisati ovaj unos? Ovo se ne može poništiti.", parent=self):
            self.app.db.purge_entry(i)
            self.app.save()
            self.refresh()

    # Prazni cijelu koš (prvo pita za potvrdu).
    def empty(self):
        if not self.app.db.trash():
            return messagebox.showinfo("Koš za smeće", "Koš je već prazan.", parent=self)
        if messagebox.askyesno(
            "Pražnjenje koša", "Trajno izbrisati sve iz koša? Ovo se ne može poništiti.", parent=self
        ):
            self.app.db.empty_trash()
            self.app.save()
            self.refresh()
