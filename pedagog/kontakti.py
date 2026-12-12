"""Prozor sa kontaktima."""

import sys
import tkinter as tk
from tkinter import messagebox, ttk

from .config import BG, TEXT
from .pomocne import fold


# Prozor sa imenikom kontakata: dodavanje, izmjena (dvoklik) i brisanje.
# Kontakti se čuvaju zajedno sa dnevnikom (šifrirano).
class ContactsWindow(tk.Toplevel):
    """Imenik kontakata, spremljen zajedno sa šifriranim dnevnikom."""

    fields = (
        ("name", "Ime i prezime *"),
        ("role", "Uloga / odnos"),
        ("phone", "Telefon"),
        ("email", "E-pošta"),
        ("student", "Povezano dijete / skupina"),
    )

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Kontakti")
        self.geometry("1040x560")
        self.minsize(640, 380)
        self.configure(bg=BG)
        tk.Label(self, text="Kontakti", bg=BG, fg=TEXT, font=("Segoe UI", 18, "bold")).pack(pady=12)
        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x", padx=14, pady=6)
        app.btn(bar, "+ Novi kontakt", lambda: self.edit(), "#cde9dc")
        app.btn(bar, "Uredi", self.edit_selected)
        app.btn(bar, "Izbriši", self.delete, "#fcdce1")
        searchbar = tk.Frame(self, bg=BG)
        searchbar.pack(fill="x", padx=18, pady=6)
        tk.Label(searchbar, text="Pretraga:", bg=BG, fg=TEXT).pack(side="left")
        self.query = tk.StringVar()
        tk.Entry(searchbar, textvariable=self.query).pack(side="left", fill="x", expand=True, padx=8)
        self.count = tk.Label(self, bg=BG, fg=TEXT)
        self.count.pack(side="bottom", pady=(0, 10))
        frame = tk.Frame(self, bg=BG)
        frame.pack(fill="both", expand=True, padx=14, pady=8)
        cols = tuple(k for k, _ in self.fields) + ("notes",)
        self.tree = ttk.Treeview(frame, columns=cols, show="headings", selectmode="browse")
        for key, label in self.fields + (("notes", "Bilješke"),):
            self.tree.heading(key, anchor="w", text=label.replace(" *", ""))
            self.tree.column(
                key,
                width={"name": 200, "role": 150, "phone": 130, "email": 210, "student": 230}.get(key, 260),
                minwidth=100,
            )
        sy = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        sx = ttk.Scrollbar(frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        sy.grid(row=0, column=1, sticky="ns")
        sx.grid(row=1, column=0, sticky="ew")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        self.tree.bind("<Double-1>", lambda e: self.edit_selected())
        self.tree.bind("<Return>", lambda e: self.edit_selected())
        self.tree.bind("<Delete>", lambda e: self.delete())
        self.query.trace_add("write", lambda *a: self.refresh())
        self.refresh()

    # Ponovno puni tablicu: kontakti poredani po imenu, filtrirani po riječima iz pretrage.
    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        terms = fold(self.query.get()).split()
        contacts = self.app.db.contacts()
        for contact in sorted(contacts, key=lambda c: fold(c.get("name", ""))):
            text = fold(" ".join(str(contact.get(k, "")) for k in self.tree["columns"]))
            if all(term in text for term in terms):
                self.tree.insert(
                    "",
                    "end",
                    iid=str(contact["id"]),
                    values=tuple(" ".join(str(contact.get(k, "")).split()) for k in self.tree["columns"]),
                )
        self.count.config(text=f"Prikazano: {len(self.tree.get_children())} / {len(contacts)} kontakata")

    # Redni broj označenog kontakta (ili None, uz poruku da ga treba izabrati).
    def selected(self):
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo("Kontakti", "Prvo odaberite kontakt.", parent=self)
            return None
        return int(selection[0])

    def edit_selected(self):
        i = self.selected()
        if i is not None:
            self.edit(i)

    # Čuva šifriranu bazu i osvježava listu kontakata.
    def commit(self):
        try:
            self.app.save()
        except Exception as exc:
            messagebox.showerror("Kontakti", f"Kontakte nije moguće spremiti.\n{exc}", parent=self)
            return False
        self.refresh()
        return True

    # Briše označeni kontakt (prvo pita za potvrdu).
    def delete(self):
        i = self.selected()
        if i is None:
            return
        contact = self.app.db.get_contact(i)
        if messagebox.askyesno("Brisanje kontakta", f"Izbrisati kontakt: {contact.get('name', '')}?", parent=self):
            self.app.db.delete_contact(i)
            self.commit()

    # Prozor za novi kontakt ili izmjenu postojećeg (kad je zadan index).
    def edit(self, index=None):
        contact = self.app.db.get_contact(index) if index is not None else {}
        d = tk.Toplevel(self)
        d.title("Novi kontakt" if index is None else "Uređivanje kontakta")
        d.configure(bg=BG, padx=20, pady=16)
        d.transient(self)
        d.columnconfigure(1, weight=1)
        variables = {}
        first = None
        for row, (key, label) in enumerate(self.fields):
            tk.Label(d, text=label, bg=BG, fg=TEXT).grid(row=row, column=0, sticky="w", padx=(0, 12), pady=6)
            var = tk.StringVar(value=contact.get(key, ""))
            variables[key] = var
            if key == "role":
                entry = ttk.Combobox(
                    d,
                    textvariable=var,
                    values=("Roditelj", "Skrbnik", "Odgojitelj", "Važna osoba", "Ustanova", "Ostalo"),
                    width=36,
                )
            else:
                entry = ttk.Entry(d, textvariable=var, width=38)
            entry.grid(row=row, column=1, sticky="ew", pady=6)
            if first is None:
                first = entry
        tk.Label(d, text="Bilješke", bg=BG, fg=TEXT).grid(row=5, column=0, sticky="nw", pady=6)
        notes = tk.Text(d, width=38, height=5, wrap="word")
        notes.insert("1.0", contact.get("notes", ""))
        notes.grid(row=5, column=1, sticky="ew", pady=6)

        def save_contact():
            new = {key: var.get().strip() for key, var in variables.items()}
            new["notes"] = notes.get("1.0", "end-1c").strip()
            if not new["name"]:
                messagebox.showwarning("Kontakt", "Upišite ime i prezime kontakta.", parent=d)
                first.focus_set()
                return
            self.app.db.save_contact(new, index)
            if self.commit():
                d.destroy()

        buttons = tk.Frame(d, bg=BG)
        buttons.grid(row=6, column=0, columnspan=2, pady=(12, 0))
        self.app.btn(buttons, "Spremi", save_contact, "#cde9dc")
        self.app.btn(buttons, "Odustani", d.destroy)
        d.bind("<Control-Return>", lambda e: save_contact())
        if sys.platform == "darwin":
            d.bind("<Command-Return>", lambda e: save_contact())
        d.bind("<Escape>", lambda e: d.destroy())
        d.grab_set()
        first.focus_set()
