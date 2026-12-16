"""Podaci: čuvanje šifrirane baze, automatski backup, backup / restore, uvoz i izvoz."""

import json
import os
import shutil
import time
from datetime import datetime
from tkinter import filedialog, messagebox

from .baza import Store
from .config import AUTO_BACKUP_DIR, DB_FILE, LAWS_FILE, SECURITY_FILE, TRASH_DAYS, int_setting
from .migracija import otvori_dnevnik, ucitaj_izvoz, ucitaj_json_za_uvoz, ukloni_kopiju_jsona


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
        ukloni_kopiju_jsona()  # poslije migracije sa starog JSON dnevnika

    # Pravi automatsku kopiju (dnevnik, sigurnosna datoteka, zakoni) najviše jednom u zadatom intervalu.
    def _maybe_auto_backup(self):
        if not self.settings.get("auto_backup", True):
            return
        now = time.time()
        interval = int_setting(self.settings, "backup_interval_minutes", 60, 5) * 60
        if now - self._last_auto_backup < interval:
            return
        try:
            os.makedirs(AUTO_BACKUP_DIR, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            for path in (DB_FILE, SECURITY_FILE, LAWS_FILE):
                if os.path.isfile(path):
                    shutil.copy2(path, os.path.join(AUTO_BACKUP_DIR, stamp + "_" + os.path.basename(path)))
            # Čuva posljednjih 30 kopija. Datoteke iste kopije dijele vremensku oznaku na početku imena
            # (GGGGMMDD_HHMMSS_), pa se brišu zajedno. Ne sortira se po vremenu izmjene: copy2 zadržava
            # vrijeme izvorne datoteke, pa bi se kopije sigurnosne datoteke (bez koje se dnevnik ne može
            # otvoriti) brisale prve.
            stamps = sorted({x[:15] for x in os.listdir(AUTO_BACKUP_DIR) if len(x) > 16 and x[15] == "_"})
            for old_stamp in stamps[:-30]:
                for x in os.listdir(AUTO_BACKUP_DIR):
                    if x.startswith(old_stamp + "_"):
                        try:
                            os.remove(os.path.join(AUTO_BACKUP_DIR, x))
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

    # Nešifrirani izvoz: cijela baza u JSON koji se može uvesti na bilo kojem računalu i računu, bez stare lozinke.
    # Datoteka se prije potvrde uspjeha pročita natrag i usporedi s bazom.
    def export_json(self):
        naslov = "Nešifrirani izvoz"
        if not messagebox.askyesno(
            naslov,
            "Izvest će se svi podaci: dnevnik, koš, podsjetnici, kontakti, vrtić (djeca, skrbnici, osoblje) i plan "
            "stažiranja. Zakoni i postavke ne izvoze se.\n\n"
            "PAŽNJA: datoteka NIJE zaštićena lozinkom. Tko god dođe do nje, može pročitati osobne podatke djece. "
            "Čuvajte je na sigurnom mjestu (npr. USB pod ključem) i ne šaljite je e-mailom.\n\nNastaviti?",
            icon="warning",
            default="no",
            parent=self,
        ):
            return
        path = filedialog.asksaveasfilename(
            parent=self,
            title="Spremi nešifrirani izvoz",
            initialfile=f"Pedagog_Asistent_NESIFRIRANO_{datetime.now():%Y-%m-%d}.json",
            defaultextension=".json",
            filetypes=[("Nešifrirani izvoz", "*.json")],
        )
        if not path or self.db is None:  # db je None ako se aplikacija u međuvremenu zaključala
            return
        tmp = path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.db.u_json(), f, ensure_ascii=False, indent=1)
            provjera = ucitaj_izvoz(tmp)
            if provjera is None:
                raise RuntimeError("Izvezena datoteka nije čitljiva.")
            try:
                if not provjera.sadrzi_sve_iz(self.db):
                    raise RuntimeError("Izvezena datoteka ne sadrži sve podatke.")
            finally:
                provjera.close()
            os.replace(tmp, path)
        except (OSError, RuntimeError, ValueError) as exc:
            try:
                os.remove(tmp)  # nešifrirani podaci ne smiju ostati u pomoćnoj datoteci
            except OSError:
                pass
            return messagebox.showerror(naslov, f"Izvoz nije uspio.\n\n{exc}", parent=self)
        self.log_activity("Nešifrirani izvoz podataka")
        messagebox.showinfo(
            naslov,
            f"Izvoz je uspio i datoteka je provjerena.\n\n{path}\n\n"
            "Na drugom računalu izradite račun, pa odaberite Ostalo → Uvoz iz JSON-a.",
            parent=self,
        )

    # Vraća cijelu bazu iz nešifriranog izvoza (zamjenjuje trenutnu). Ako spremanje ne uspije, ništa se ne mijenja.
    def _uvezi_izvoz(self, nova, naslov):
        def opis(db):
            t = db.u_json()["tablice"]
            return f"unosa {len(t['unos'])}, djece {len(t['dijete'])}, kontakata {len(t['kontakt'])}"

        if (
            not messagebox.askyesno(
                naslov,
                f"Ovo je izvoz cijele aplikacije i ZAMIJENIT će trenutne podatke.\n\nU datoteci: {opis(nova)}\n"
                f"Trenutno: {opis(self.db)}\n\nPrije toga bit će spremljena kopija. Nastaviti?",
                icon="warning",
                parent=self,
            )
            or self.db is None
        ):
            return nova.close()
        try:
            self.db.save(self.fernet, DB_FILE)  # u kopiju ide najnovije stanje
            shutil.copy2(DB_FILE, f"{DB_FILE}.before_import_{datetime.now():%Y%m%d_%H%M%S}.bak")
            nova.save(self.fernet, DB_FILE)
        except OSError as exc:
            nova.close()
            return messagebox.showerror(naslov, f"Podaci nisu uvezeni.\n\n{exc}", parent=self)
        self.db.close()
        self.db = nova
        self.refresh()
        self.log_activity("Uvoz nešifriranog izvoza")
        messagebox.showinfo(
            naslov, "Svi podaci su uvezeni.\n\nOdabrana datoteka nije šifrirana: čuvajte je na sigurnom.", parent=self
        )

    # Uvoz iz JSON-a. Izvoz cijele aplikacije (export_json) zamjenjuje bazu, vidi _uvezi_izvoz. Inače je to
    # nešifrirani dnevnik starije verzije (school_log.json). Unosi se dodaju postojećima, a ono što već
    # postoji se preskače. Odabrana datoteka se samo čita.
    def import_json(self):
        naslov = "Uvoz iz JSON-a"
        path = filedialog.askopenfilename(
            parent=self, title="Odaberite nešifrirani izvoz ili stari dnevnik", filetypes=[("JSON", "*.json")]
        )
        if not path or self.db is None:  # db je None ako se aplikacija u međuvremenu zaključala
            return
        try:
            izvoz = ucitaj_izvoz(path)
            if izvoz is not None:
                return self._uvezi_izvoz(izvoz, naslov)
            stari = ucitaj_json_za_uvoz(path)
        except (OSError, RuntimeError) as exc:
            return messagebox.showerror(naslov, f"Datoteku nije moguće uvesti.\n\n{exc}", parent=self)
        try:
            nove = self.db.nove_stavke(stari)
            if not any(nove.values()):
                return messagebox.showinfo(naslov, "Nema ničega novog: sve iz datoteke već postoji.", parent=self)
            opis = f"Novih unosa: {len(nove['unos'])}"
            if nove["unos"]:
                datumi = [datetime.strptime(u["datum"], "%Y-%m-%d") for u in nove["unos"]]
                opis += f" ({min(datumi):%d.%m.%Y.} – {max(datumi):%d.%m.%Y.})"
            opis += f"\nNovih podsjetnika: {len(nove['podsjetnik'])}\nNovih kontakata: {len(nove['kontakt'])}"
            preskoceno = len(stari.conn.execute("SELECT id FROM unos").fetchall()) - len(nove["unos"])
            if preskoceno:
                opis += f"\nUnosa koji već postoje (preskaču se): {preskoceno}"
            if not messagebox.askyesno(
                naslov, opis + "\n\nPostojeći podaci ostaju, a novi se dodaju. Nastaviti?", parent=self
            ):
                return
            if self.db is None:
                return
            try:
                if os.path.exists(DB_FILE):
                    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    shutil.copy2(DB_FILE, f"{DB_FILE}.before_import_{stamp}.bak")
            except OSError as exc:
                return messagebox.showerror(
                    naslov, f"Kopiju trenutnih podataka nije moguće izraditi, pa ništa nije uvezeno.\n\n{exc}", parent=self
                )
            self.db.dodaj_iz(stari)
        finally:
            stari.close()
        self.refresh()
        try:
            self.save()
        except OSError as exc:
            return messagebox.showerror(
                naslov,
                "Podaci su uvezeni, ali nisu spremljeni na disk. Ne zatvarajte program; "
                f"pokušajte Ostalo → Spremi.\n\n{exc}",
                parent=self,
            )
        self.log_activity("Uvoz starog dnevnika (JSON)")
        messagebox.showinfo(
            naslov,
            "Uvoz je uspio.\n\n" + opis + "\n\nOdabrana datoteka nije šifrirana. "
            "Kad provjerite da je sve preneseno, izbrišite je.",
            parent=self,
        )

    # Pravi sigurnosnu kopiju dnevnika i zakona/pravilnika u odabrani folder.
    def backup_data(self):
        folder = filedialog.askdirectory(title="Odaberite mapu za sigurnosnu kopiju", parent=self)
        if not folder:
            return
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        backup_dir = os.path.join(folder, f"Pedagog_Asistent_backup_{stamp}")
        copied = []
        try:
            self.save()  # u kopiju ide najnovije stanje
            os.makedirs(backup_dir, exist_ok=True)
            # Backup dnevnika ostaje šifriran; bez sigurnosnog ključa ne može se pročitati.
            for path in (DB_FILE, SECURITY_FILE, LAWS_FILE):
                if os.path.exists(path):
                    shutil.copy2(path, os.path.join(backup_dir, os.path.basename(path)))
                    copied.append(os.path.basename(path))
        except OSError as exc:
            return messagebox.showerror("Sigurnosna kopija", f"Kopiju nije moguće izraditi.\n\n{exc}", parent=self)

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
