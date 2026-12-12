"""Migracija sa starih formata: JSON dnevnik -> SQLite, te prijevod zadanih engleskih naziva na hrvatski."""

import json
import os
import shutil

from .baza import Store
from .config import ACTIVITY_FILE, APP_DIR, AUTO_BACKUP_DIR, DB_FILE, LAWS_FILE, SECURITY_FILE, SETTINGS_FILE

STARI_ENKRIPTOVANI = os.path.join(APP_DIR, "school_log.ped")  # JSON dnevnik, šifriran
STARI_JSON = os.path.join(APP_DIR, "school_log.json")  # JSON dnevnik, običan tekst


def premjesti_iz_korisnickog_foldera():
    """Prebacuje podatke iz najstarijeg mjesta (korisnički folder) u APP_DIR.

    Sigurno: prvo se kopiraju svi datoteke, provjeri se veličina, i tek onda se brišu originali.
    Ako išta pođe po zlu, originali ostaju gdje su. Postojeći datoteke se nikad ne prepisuju."""
    home = os.path.expanduser("~")
    # Sigurnosni datoteka ide prvi: bez njega se šifrirani dnevnik ne može otvoriti.
    parovi = [
        ("pedagog_asistent_security.json", SECURITY_FILE),
        ("school_log.ped", STARI_ENKRIPTOVANI),
        ("school_log.json", STARI_JSON),
        ("pedagog_asistent_laws.json", LAWS_FILE),
        ("pedagog_asistent_settings.json", SETTINGS_FILE),
        ("pedagog_asistent_activity.json", ACTIVITY_FILE),
    ]
    kopirano = []
    try:
        for staro_ime, nova_putanja in parovi:
            stara_putanja = os.path.join(home, staro_ime)
            if os.path.isfile(stara_putanja) and not os.path.exists(nova_putanja):
                shutil.copy2(stara_putanja, nova_putanja)
                kopirano.append((stara_putanja, nova_putanja))
                if os.path.getsize(stara_putanja) != os.path.getsize(nova_putanja):
                    raise OSError("Kopija nije potpuna")
    except OSError:
        for _stara, nova in kopirano:  # poništi: ostaje sve kako je bilo
            try:
                os.remove(nova)
            except OSError:
                pass
        return
    for stara, _nova in kopirano:
        try:
            os.remove(stara)
        except OSError:
            pass
    stari_backup = os.path.join(home, "Pedagog_Asistent_AutoBackup")
    if os.path.isdir(stari_backup) and not os.path.exists(AUTO_BACKUP_DIR):
        try:
            shutil.move(stari_backup, AUTO_BACKUP_DIR)
        except OSError:
            pass


def dnevnik_iz_jsona(raw):
    """Stari dnevnik (JSON bajtovi) -> nova SQLite baza."""
    try:
        data = json.loads(raw.decode("utf-8"))
    except ValueError:
        raise RuntimeError("Neispravan format dnevnika.")
    if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
        raise RuntimeError("Neispravan format dnevnika.")
    store = Store.nova()
    for naziv, boja in (data.get("types") or {}).items():
        store.add_type(naziv, boja)
    for naziv, trazi in (data.get("statuses") or {}).items():
        store.add_status(naziv, trazi)
    for unos in data["entries"]:
        store.uvezi_unos(unos)
    for stavka in data.get("trash", []):
        store.uvezi_unos(stavka.get("entry", {}), stavka.get("deleted") or "2000-01-01 00:00")
    for r in data.get("reminders", []):
        store.save_reminder(r, fired=bool(r.get("fired")), done=bool(r.get("done")))
    for k in data.get("contacts", []):
        store.save_contact(k)
    prevedi_zadane_nazive(store)
    return store


def otvori_dnevnik(fernet):
    """Otvara dnevnik: novu bazu ako postoji, inače prebacuje stari JSON dnevnik, inače pravi praznu."""
    if os.path.exists(DB_FILE):
        return Store.otvori(fernet, DB_FILE)
    if os.path.exists(STARI_ENKRIPTOVANI):
        try:
            with open(STARI_ENKRIPTOVANI, "rb") as f:
                return dnevnik_iz_jsona(fernet.decrypt(f.read()))
        except Exception:
            raise RuntimeError("Dnevnik je zaključan ili oštećen. Podaci nisu učitani.")
    if os.path.exists(STARI_JSON):
        try:
            with open(STARI_JSON, "rb") as f:
                return dnevnik_iz_jsona(f.read())
        except Exception:
            # Datoteka se ne može pročitati: sklanja se pod drugim imenom, da je ukloni_stare_fajlove()
            # ne izbriše pri prvom spremanju (prije se brisala, a s njom i svi stari podaci).
            try:
                os.replace(STARI_JSON, STARI_JSON + ".neucitan.bak")
            except OSError:
                pass
    return Store.nova()


def ukloni_stare_fajlove():
    """Poslije prvog uspješnog čuvanja nove baze: običan JSON se briše, a stari šifrirani dnevnik
    se sklanja u .bak (ostaje za svaki slučaj; možeš ga izbrisati kad provjeriš da je sve preneseno)."""
    if not os.path.exists(DB_FILE):
        return
    try:
        if os.path.exists(STARI_JSON):
            os.remove(STARI_JSON)
        if os.path.exists(STARI_ENKRIPTOVANI):
            os.replace(STARI_ENKRIPTOVANI, STARI_ENKRIPTOVANI + ".prije_sqlitea.bak")
    except OSError:
        pass


# Zadani nazivi iz starije, engleske verzije aplikacije -> hrvatski.
PRIJEVOD_TIPOVA = {
    "Meeting": "Sastanak",
    "Parent meeting": "Roditeljski sastanak",
    "Class": "Rad u skupini",
    "Paperwork": "Administrativni poslovi",
    "Student support": "Podrška djetetu",
    "Other": "Ostalo",
}
PRIJEVOD_STATUSA = {"Parent": "Roditelj", "Student": "Dijete", "Teacher": "Odgojitelj", "Other": "Ostalo"}
PRIJEVOD_ULOGA = {
    "Parent": "Roditelj",
    "Guardian": "Skrbnik",
    "Teacher": "Odgojitelj",
    "Important person": "Važna osoba",
    "Institution": "Ustanova",
    "Other": "Ostalo",
}


def prevedi_zadane_nazive(store):
    """Preimenuje zadane engleske tipove, statuse i uloge kontakata (i unose koji ih koriste).
    Nazive koje je korisnica sama dodala ne dira. Siguran je za višestruko pokretanje."""
    c = store.conn
    with c:
        for tablica, stupac, rjecnik in (("tip", "tip", PRIJEVOD_TIPOVA), ("status", "status", PRIJEVOD_STATUSA)):
            for staro, novo in rjecnik.items():
                if c.execute(f"SELECT 1 FROM {tablica} WHERE naziv=?", (staro,)).fetchone() is None:
                    continue
                c.execute(f"UPDATE unos SET {stupac}=? WHERE {stupac}=?", (novo, staro))
                if c.execute(f"SELECT 1 FROM {tablica} WHERE naziv=?", (novo,)).fetchone():
                    c.execute(f"DELETE FROM {tablica} WHERE naziv=?", (staro,))  # novi naziv već postoji: spoji
                else:
                    c.execute(f"UPDATE {tablica} SET naziv=? WHERE naziv=?", (novo, staro))
        for staro, novo in PRIJEVOD_ULOGA.items():
            c.execute("UPDATE kontakt SET uloga=? WHERE uloga=?", (novo, staro))
