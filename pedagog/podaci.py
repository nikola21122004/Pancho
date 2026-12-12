"""Podaci: čuvanje šifrirane baze, automatski backup, backup / restore, uvoz i izvoz."""

import os
import shutil
import time
from datetime import datetime
from tkinter import filedialog, messagebox

from .baza import Store
from .config import AUTO_BACKUP_DIR, DB_FILE, LAWS_FILE, SECURITY_FILE, TRASH_DAYS
from .migracija import otvori_dnevnik, ukloni_stare_fajlove


class PodaciMixin:
    """Metode glavnog prozora za čuvanje: učitavanje baze, čuvanje, backup, restore, uvoz i izvoz."""

    # Učitava dnevnik s diska (ili ga prebacuje sa starog formata pri prvom pokretanju).
    def _read_data(self):
        return otvori_dnevnik(self.fernet)

    # Čuva cijeli dnevnik šifriran, tako da sama datoteka nije čitljiva kao običan JSON.
    def save(self):
        if self.fernet is None or self.db is None:  # zaključano: ključa nema, pa nema ni čuvanja
            return
        self.db.save(self.fernet, DB_FILE)  # cijela baza se šifrira i atomski upisuje na disk
        self.log_activity("Čuvanje podataka")
        self._maybe_auto_backup()
        ukloni_stare_fajlove()  # poslije migracije sa starog JSON dnevnika

    # Pravi automatsku kopiju (dnevnik, sigurnosna datoteka, zakoni) najviše jednom u zadatom intervalu.
    def _maybe_auto_backup(self):
        if not self.settings.get("auto_backup", True):
            return
        now = time.time()
        interval = max(5, int(self.settings.get("backup_interval_minutes", 60))) * 60
        if now - self._last_auto_backup < interval:
            return
        try:
            os.makedirs(AUTO_BACKUP_DIR, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            for path in (DB_FILE, SECURITY_FILE, LAWS_FILE):
                if os.path.isfile(path):
                    shutil.copy2(path, os.path.join(AUTO_BACKUP_DIR, stamp + "_" + os.path.basename(path)))
            # Čuvaj posljednjih 30 kopija po vrsti; sigurnosne datoteke se kopiraju zajedno po vremenskoj oznaci.
            files = sorted(
                (os.path.join(AUTO_BACKUP_DIR, x) for x in os.listdir(AUTO_BACKUP_DIR)),
                key=os.path.getmtime,
                reverse=True,
            )
            for old in files[90:]:
                try:
                    os.remove(old)
                except OSError:
                    pass
            self._last_auto_backup = now
        except OSError:
            self.log_activity("Automatska sigurnosna kopija nije uspjela")

    # Trajno uklanja unose koji su u košu duže od TRASH_DAYS dana (poziva se pri pokretanju).
    def purge_trash(self):
        if self.db.purge_old_trash(TRASH_DAYS):
            self.save()

    # Izvoz: šifrirana kopija dnevnika u odabranu datoteku. Uvoz: dnevnik se zamjenjuje kopijom
    # (prethodno se čuva trenutna datoteka).
    def import_export_data(self):
        choice = messagebox.askyesnocancel(
            "Izvoz / uvoz",
            "Da – izvezite šifriranu kopiju dnevnika.\nNe – uvezite šifriranu kopiju.\nOdustani – bez promjene.",
            parent=self,
        )
        if choice is None:
            return
        if choice:
            path = filedialog.asksaveasfilename(
                parent=self,
                title="Izvezi šifrirani dnevnik",
                defaultextension=".pedb",
                filetypes=[("Šifrirani dnevnik", "*.pedb")],
            )
            if not path:
                return
            try:
                self.save()
                shutil.copy2(DB_FILE, path)
                self.log_activity("Izvoz šifriranih podataka")
                messagebox.showinfo(
                    "Izvoz",
                    "Šifrirani dnevnik je izvezen. Za otvaranje na drugom računalu "
                    "potrebni su odgovarajući sigurnosni podaci.",
                    parent=self,
                )
            except OSError as exc:
                messagebox.showerror("Izvoz", str(exc), parent=self)
        else:
            path = filedialog.askopenfilename(
                parent=self,
                title="Uvezi šifrirani dnevnik",
                filetypes=[("Šifrirani dnevnik", ("*.pedb", "*.ped"))],
            )
            if not path:
                return
            try:
                with open(path, "rb") as f:  # prihvata novi (SQLite) i stari (JSON) format
                    restored = Store.iz_bajtova(self.fernet.decrypt(f.read()))
                if not messagebox.askyesno(
                    "Potvrda uvoza",
                    "Uvoz će zamijeniti trenutne podatke. " "Prije toga će biti spremljena kopija. Nastaviti?",
                    parent=self,
                ):
                    return
                if os.path.exists(DB_FILE):
                    shutil.copy2(
                        DB_FILE, DB_FILE + ".before_import_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".bak"
                    )
                self.db.close()
                self.db = restored
                self.save()
                self.refresh()
                self.log_activity("Uvoz šifriranih podataka")
                messagebox.showinfo("Uvoz", "Podaci su uspješno uvezeni.", parent=self)
            except Exception as exc:
                messagebox.showerror(
                    "Uvoz",
                    "Uvoz nije uspio. Provjerite pripada li datoteka ovom računu.\n\n" + str(exc),
                    parent=self,
                )

    # Pravi sigurnosnu kopiju dnevnika i zakona/pravilnika u odabrani folder.
    def backup_data(self):
        folder = filedialog.askdirectory(title="Odaberite mapu za sigurnosnu kopiju", parent=self)
        if not folder:
            return
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        backup_dir = os.path.join(folder, f"Pedagog_Asistent_backup_{stamp}")
        os.makedirs(backup_dir, exist_ok=True)

        copied = []
        # Backup dnevnika ostaje šifriran; bez sigurnosnog ključa ne može se pročitati.
        for path in (DB_FILE, SECURITY_FILE, LAWS_FILE):
            if os.path.exists(path):
                shutil.copy2(path, os.path.join(backup_dir, os.path.basename(path)))
                copied.append(os.path.basename(path))

        if copied:
            messagebox.showinfo(
                "Sigurnosna kopija izrađena",
                "Sigurnosna kopija je uspješno izrađena.\n\nLokacija:\n" + backup_dir,
                parent=self,
            )
        else:
            messagebox.showwarning("Sigurnosna kopija", "Nema podataka za sigurnosnu kopiju.", parent=self)

    # Vraća dnevnik iz ranije sigurnosne kopije; prije toga čuva trenutnu datoteku.
    def restore_data(self):
        path = filedialog.askopenfilename(
            title="Odaberite šifriranu sigurnosnu kopiju",
            filetypes=[("Šifrirani podaci Pedagog asistenta", ("*.pedb", "*.ped")), ("Sve datoteke", "*.*")],
            parent=self,
        )
        if not path:
            return
        try:
            with open(path, "rb") as f:
                token = f.read()
            restored = Store.iz_bajtova(self.fernet.decrypt(token))
        except Exception as exc:
            messagebox.showerror("Vraćanje", f"Kopiju nije moguće otvoriti ovom prijavom.\n\n{exc}", parent=self)
            return
        if not messagebox.askyesno(
            "Vraćanje iz kopije",
            "Ovo će zamijeniti trenutni dnevnik podacima iz sigurnosne kopije.\n\nNastaviti?",
            parent=self,
        ):
            return
        if os.path.exists(DB_FILE):
            stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            shutil.copy2(DB_FILE, f"{DB_FILE}.before_restore_{stamp}.bak")
        self.db.close()
        self.db = restored
        self.save()
        self.refresh()
        messagebox.showinfo("Vraćanje", "Dnevnik je uspješno vraćen iz šifrirane sigurnosne kopije.", parent=self)
