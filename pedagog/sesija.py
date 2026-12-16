"""Sesija: zaključavanje nakon neaktivnosti, promjena lozinke, postavke, evidencija aktivnosti."""

import gc
import json
import os
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, ttk

from .config import ACTIVITY_FILE, BG, MIN_PASSWORD_LEN, TEXT, int_setting, write_app_settings
from .sigurnost import (
    _read_security,
    _write_security,
    new_recovery_key,
    security_with_new_password,
    security_with_new_recovery,
    setup_or_login,
    show_recovery_key_dialog,
    verify_password,
)


class SesijaMixin:
    """Metode glavnog prozora za sigurnost: zaključavanje, lozinka, postavke, evidencija aktivnosti."""

    def log_activity(self, action):
        """Bilježi samo metapodatke aktivnosti, nikad tekst dnevnika ili lozinke."""
        try:
            try:
                with open(ACTIVITY_FILE, encoding="utf-8") as f:
                    events = json.load(f)
                if not isinstance(events, list):
                    events = []
            except (OSError, ValueError):
                events = []
            events.append(
                {
                    "time": datetime.now().isoformat(timespec="seconds"),
                    "user": getattr(self, "username", ""),
                    "action": str(action)[:120],
                }
            )
            events = events[-2000:]
            tmp = ACTIVITY_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(events, f, ensure_ascii=False, indent=2)
            os.replace(tmp, ACTIVITY_FILE)
        except OSError:
            pass

    # Prozor sa evidencijom aktivnosti (vrijeme, korisnik, radnja); najnovije je na vrhu.
    def show_activity(self):
        w = tk.Toplevel(self)
        w.title("Evidencija aktivnosti")
        w.geometry("760x480")
        w.configure(bg=BG)
        tree = ttk.Treeview(w, columns=("time", "user", "action"), show="headings")
        for col, label, width in (("time", "Vrijeme", 180), ("user", "Korisnik", 130), ("action", "Aktivnost", 400)):
            tree.heading(col, anchor="w", text=label)
            tree.column(col, width=width, anchor="w")
        tree.pack(fill="both", expand=True, padx=12, pady=12)
        try:
            with open(ACTIVITY_FILE, encoding="utf-8") as f:
                events = json.load(f)
            if not isinstance(events, list):
                events = []
            for e in reversed(events[-1000:]):
                if isinstance(e, dict):
                    tree.insert("", "end", values=(e.get("time", ""), e.get("user", ""), e.get("action", "")))
        except (OSError, ValueError):
            pass

    # Pamti trenutak posljednje aktivnosti (tipka ili klik) – za zaključavanje nakon neaktivnosti.
    def _touch_activity(self, event=None):
        self._last_activity = datetime.now().timestamp()

    def _schedule_security_checks(self):
        self.after(15000, self._security_tick)

    # Svakih 15 sekundi provjerava je li prošlo vrijeme neaktivnosti; ako jeste, zaključava aplikaciju.
    def _security_tick(self):
        if not self.winfo_exists():
            return
        timeout = int_setting(self.settings, "idle_lock_minutes", 10, 1) * 60
        if datetime.now().timestamp() - self._last_activity >= timeout:
            self.lock_now()
        else:
            self._schedule_security_checks()

    # Pravo zaključavanje: čuva podatke, zatvara SVE prozore, briše ključ i podatke iz memorije
    # i prazni tablicu. Tek nakon ponovne prijave podaci se opet učitaju sa diska.
    def lock_now(self):
        if self._activity_guard:
            return
        self._activity_guard = True
        self.log_activity("Zaključavanje aplikacije")
        try:
            try:
                self.save()  # ništa se ne smije izgubiti kad se podaci izbace iz memorije
            except Exception:
                pass
            self.locked = True
            # Zatvori sve pomoćne prozore (podsjetnici, koš, zakoni, izvješće, iskočni podsjetnici...).
            for child in list(self.winfo_children()):
                if isinstance(child, tk.Toplevel):
                    try:
                        child.destroy()
                    except tk.TclError:
                        pass
            # Isprazni ono što glavni prozor prikazuje.
            self.tree.delete(*self.tree.get_children())
            self.total.config(text="")
            self.day_lbl.config(text="")
            # Ukloni ključ i podatke iz memorije (Python ne može garantovati brisanje, ali ne drži reference).
            self.fernet = None
            self.data_key = None
            if self.db is not None:
                self.db.close()
            self.db = None  # podaci se brišu iz memorije; učitavaju se tek nakon prijave
            gc.collect()
            self.withdraw()
            try:
                fernet, username, data_key = setup_or_login(self)
            except Exception as exc:  # glavni prozor je skriven: bez ovoga bi aplikacija ostala nevidljiva
                messagebox.showerror("Sigurnost", str(exc), parent=self)
                self.destroy()
                return
            if fernet is None:
                self.destroy()
                return
            self.fernet, self.username, self.data_key = fernet, username, data_key
            try:
                self.db = self._read_data()
            except RuntimeError as exc:
                messagebox.showerror("Podaci", str(exc), parent=self)
                self.destroy()
                return
            self.locked = False
            self._last_activity = datetime.now().timestamp()
            self.refresh()
            self.deiconify()
            self.log_activity("Ponovna prijava uspješna")
        finally:
            self._activity_guard = False
        if self.winfo_exists():
            self._schedule_security_checks()

    # Provjerava trenutnu lozinku (koristi se prije promjene lozinke i pravljenja novog ključa za oporavak).
    def _verify_current_password(self, password):
        security = _read_security()
        return bool(security) and verify_password(security, password)

    # Promjena lozinke: dnevnik se ne šifruje ponovno, samo se ključ za podatke zaključa novom lozinkom.
    def change_password(self):
        if self.fernet is None:
            return
        w = self.popup("Promjena lozinke")
        labels = ["Trenutna lozinka", "Nova lozinka", "Ponovi novu lozinku"]
        vars_ = [tk.StringVar() for _ in labels]
        for i, (label, var) in enumerate(zip(labels, vars_)):
            tk.Label(w, text=label, bg=BG, fg=TEXT).grid(row=i, column=0, sticky="w", pady=5, padx=(0, 10))
            tk.Entry(w, textvariable=var, show="•", width=30, relief="flat").grid(row=i, column=1, pady=5)
        tk.Label(
            w,
            text=f"Najmanje {MIN_PASSWORD_LEN} znakova. Starije sigurnosne kopije i dalje se otvaraju starom lozinkom.",
            bg=BG,
            fg="#806b79",
            wraplength=380,
            justify="left",
        ).grid(row=3, column=0, columnspan=2, pady=(6, 10))

        def ok():
            cur, new, rep_pw = (v.get() for v in vars_)
            if not self._verify_current_password(cur):
                return messagebox.showerror("Lozinka", "Trenutna lozinka nije točna.", parent=w)
            if len(new) < MIN_PASSWORD_LEN:
                return messagebox.showerror(
                    "Lozinka", f"Nova lozinka mora imati najmanje {MIN_PASSWORD_LEN} znakova.", parent=w
                )
            if new != rep_pw:
                return messagebox.showerror("Lozinka", "Nove lozinke se ne podudaraju.", parent=w)
            if new == cur:
                return messagebox.showerror("Lozinka", "Nova lozinka mora biti drugačija od trenutne.", parent=w)
            try:
                _write_security(security_with_new_password(_read_security(), self.data_key, new))
            except (OSError, ValueError) as exc:
                return messagebox.showerror("Lozinka", f"Lozinka nije promijenjena.\n\n{exc}", parent=w)
            self.log_activity("Promjena lozinke")
            w.destroy()
            messagebox.showinfo("Lozinka", "Lozinka je promijenjena.", parent=self)

        tk.Button(
            w,
            text="Promijeni lozinku",
            command=ok,
            bg="#cde9dc",
            fg=TEXT,
            bd=0,
            font=("Segoe UI", 10, "bold"),
            padx=18,
            pady=7,
        ).grid(row=4, column=0, columnspan=2)

    # Pravi novi ključ za oporavak (stari prestaje da važi). Traži trenutnu lozinku.
    def new_recovery_key(self):
        if self.fernet is None:
            return
        w = self.popup("Novi ključ za oporavak")
        tk.Label(
            w,
            text="Stari ključ za oporavak (ako postoji) prestaje da važi.\nUnesite trenutnu lozinku da nastavite.",
            bg=BG,
            fg=TEXT,
            justify="left",
        ).grid(row=0, column=0, columnspan=2, pady=(0, 10))
        pw = tk.StringVar()
        tk.Label(w, text="Trenutna lozinka", bg=BG, fg=TEXT).grid(row=1, column=0, sticky="w", padx=(0, 10))
        entry = tk.Entry(w, textvariable=pw, show="•", width=30, relief="flat")
        entry.grid(row=1, column=1, pady=5)
        entry.focus_set()

        def ok():
            if not self._verify_current_password(pw.get()):
                return messagebox.showerror("Ključ za oporavak", "Trenutna lozinka nije točna.", parent=w)
            key = new_recovery_key()
            try:
                _write_security(security_with_new_recovery(_read_security(), self.data_key, key))
            except (OSError, ValueError) as exc:
                return messagebox.showerror("Ključ za oporavak", f"Ključ nije spremljen.\n\n{exc}", parent=w)
            self.log_activity("Novi ključ za oporavak")
            w.destroy()
            show_recovery_key_dialog(self, key)

        entry.bind("<Return>", lambda e: ok())
        tk.Button(
            w,
            text="Napravi ključ",
            command=ok,
            bg="#cde9dc",
            fg=TEXT,
            bd=0,
            font=("Segoe UI", 10, "bold"),
            padx=18,
            pady=7,
        ).grid(row=2, column=0, columnspan=2, pady=(10, 0))

    # Gumb "Postavke": automatski backup, zaključavanje nakon neaktivnosti i broj neuspješnih prijava.
    def open_settings(self):
        w = tk.Toplevel(self)
        w.title("Postavke")
        w.configure(bg=BG, padx=18, pady=16)
        w.resizable(False, False)
        auto = tk.BooleanVar(value=bool(self.settings.get("auto_backup", True)))
        tk.Checkbutton(w, text="Automatska sigurnosna kopija", variable=auto, bg=BG, fg=TEXT).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=5
        )
        tk.Label(w, text="Razmak između kopija (minuta)", bg=BG, fg=TEXT).grid(row=1, column=0, sticky="w", pady=5)
        interval = tk.StringVar(value=str(self.settings.get("backup_interval_minutes", 60)))
        tk.Entry(w, textvariable=interval, width=10).grid(row=1, column=1, pady=5)
        tk.Label(w, text="Zaključaj nakon neaktivnosti (minuta)", bg=BG, fg=TEXT).grid(
            row=2, column=0, sticky="w", pady=5
        )
        idle = tk.StringVar(value=str(self.settings.get("idle_lock_minutes", 10)))
        tk.Entry(w, textvariable=idle, width=10).grid(row=2, column=1, pady=5)
        tk.Label(w, text="Neuspješni pokušaji prije blokade", bg=BG, fg=TEXT).grid(row=3, column=0, sticky="w", pady=5)
        attempts = tk.StringVar(value=str(self.settings.get("failed_attempt_limit", 5)))
        tk.Entry(w, textvariable=attempts, width=10).grid(row=3, column=1, pady=5)

        # Provjerava brojeve i čuva postavke
        def save_settings():
            try:
                self.settings.update(
                    {
                        "auto_backup": auto.get(),
                        "backup_interval_minutes": max(5, int(interval.get())),
                        "idle_lock_minutes": max(1, int(idle.get())),
                        "failed_attempt_limit": max(3, int(attempts.get())),
                    }
                )
                write_app_settings(self.settings)
                self.log_activity("Promjena postavki")
                messagebox.showinfo("Postavke", "Postavke su spremljena.", parent=w)
                w.destroy()
            except ValueError:
                messagebox.showerror("Postavke", "Unesite ispravne cijele brojeve.", parent=w)

        self.btn(w, "Spremi", save_settings, "#cde9dc", side=None).grid(row=4, column=0, columnspan=2, pady=12)
