"""Migracija sa starih formata: JSON dnevnik -> SQLite, te prijevod zadanih engleskih naziva na hrvatski."""

import json
import os
import shutil
import sqlite3
from datetime import datetime

from .baza import JSON_FORMAT, Store
from .config import ACTIVITY_FILE, APP_DIR, AUTO_BACKUP_DIR, DB_FILE, LAWS_FILE, SECURITY_FILE, SETTINGS_FILE

STARI_ENKRIPTOVANI = os.path.join(APP_DIR, "school_log.ped")  # JSON dnevnik, šifriran
STARI_JSON = os.path.join(APP_DIR, "school_log.json")  # JSON dnevnik, običan tekst


def _isti_sadrzaj(a, b):
    with open(a, "rb") as fa, open(b, "rb") as fb:
        return fa.read() == fb.read()


def preuzmi_iz_korisnickog_foldera():
    """Kopira podatke iz najstarijeg mjesta (korisnički folder) u APP_DIR.

    Originali se nikad ne brišu: starija verzija programa ih i dalje čita, pa se korisnica može vratiti na nju.
    Ako nova baza već postoji, ne dira se ništa. Ako kopiranje ne uspije, poništava se."""
    if os.path.exists(DB_FILE):
        return
    home = os.path.expanduser("~")
    stara_sigurnost = os.path.join(home, "pedagog_asistent_security.json")
    stari_dnevnik = os.path.join(home, "school_log.ped")
    parovi = [
        (stara_sigurnost, SECURITY_FILE),
        (stari_dnevnik, STARI_ENKRIPTOVANI),
        (os.path.join(home, "school_log.json"), STARI_JSON),
        (os.path.join(home, "pedagog_asistent_laws.json"), LAWS_FILE),
        (os.path.join(home, "pedagog_asistent_settings.json"), SETTINGS_FILE),
        (os.path.join(home, "pedagog_asistent_activity.json"), ACTIVITY_FILE),
    ]
    kopirano = []
    sklonjeno = None
    try:
        # Šifrirani dnevnik otvara samo njegova sigurnosna datoteka. Ako u APP_DIR već postoji drugi račun, a uz
        # njega nema nijednog dnevnika, taj se račun sklanja (ne briše) da dnevnik i ključ ostanu zajedno.
        if (
            os.path.isfile(stari_dnevnik)
            and os.path.isfile(stara_sigurnost)
            and os.path.exists(SECURITY_FILE)
            and not os.path.exists(STARI_ENKRIPTOVANI)
            and not _isti_sadrzaj(stara_sigurnost, SECURITY_FILE)
        ):
            cilj = SECURITY_FILE + ".drugi_racun_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".bak"
            os.replace(SECURITY_FILE, cilj)
            sklonjeno = cilj
        for stara, nova in parovi:
            if os.path.isfile(stara) and not os.path.exists(nova):
                kopirano.append(nova)
                shutil.copy2(stara, nova)
                if os.path.getsize(stara) != os.path.getsize(nova):
                    raise OSError("Kopija nije potpuna")
    except OSError:
        for nova in kopirano:  # poništi: ostaje sve kako je bilo
            try:
                os.remove(nova)
            except OSError:
                pass
        if sklonjeno:
            try:
                os.replace(sklonjeno, SECURITY_FILE)
            except OSError:
                pass
        return
    stari_backup = os.path.join(home, "Pedagog_Asistent_AutoBackup")
    if os.path.isdir(stari_backup) and not os.path.exists(AUTO_BACKUP_DIR):
        try:
            shutil.copytree(stari_backup, AUTO_BACKUP_DIR)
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


def ucitaj_izvoz(putanja):
    """Nešifrirani izvoz cijele baze -> nova baza, ili None ako je datoteka nešto drugo (npr. stari dnevnik)."""
    with open(putanja, "rb") as f:
        raw = f.read()
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except ValueError:
        return None
    if not isinstance(data, dict) or data.get("format") != JSON_FORMAT:
        return None
    return Store.iz_json(data)


def ucitaj_json_za_uvoz(putanja):
    """Stari JSON dnevnik koji je korisnica odabrala -> privremena baza. Za neispravnu datoteku diže RuntimeError.
    Datumi se provjeravaju jer bi unos s neispravnim datumom kasnije rušio prikaz i podsjetnike."""
    with open(putanja, "rb") as f:
        raw = f.read()
    try:
        store = dnevnik_iz_jsona(raw.removeprefix(b"\xef\xbb\xbf"))  # Notepad zna dodati BOM na početak
    except (AttributeError, TypeError, ValueError, sqlite3.Error):
        raise RuntimeError("Neispravan format dnevnika.") from None
    for tablica in ("unos", "podsjetnik"):
        for r in store.conn.execute(f"SELECT id, naslov, datum, vrijeme FROM {tablica}").fetchall():
            try:
                datum = datetime.strptime(r["datum"].strip(), "%Y-%m-%d").strftime("%Y-%m-%d")  # 2026-1-5 -> 2026-01-05
                vrijeme = datetime.strptime(r["vrijeme"].strip(), "%H:%M").strftime("%H:%M")
            except ValueError:
                store.close()
                raise RuntimeError(
                    f"Neispravan datum ili vrijeme: „{r['naslov']}” ({r['datum']} {r['vrijeme']})."
                ) from None
            store.conn.execute(f"UPDATE {tablica} SET datum=?, vrijeme=? WHERE id=?", (datum, vrijeme, r["id"]))
    store.conn.commit()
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
            # Datoteka se ne može pročitati: sklanja se pod drugim imenom i ostaje sačuvana.
            try:
                os.replace(STARI_JSON, STARI_JSON + ".neucitan.bak")
            except OSError:
                pass
    return Store.nova()


def ukloni_kopiju_jsona():
    """Poslije čuvanja nove baze uklanja nešifriranu kopiju starog dnevnika iz APP_DIR, ali samo ako isti takav
    original i dalje postoji u korisničkom folderu. Stari dnevnici se inače ne brišu i ne preimenuju, jer ih
    starija verzija programa traži pod istim imenom."""
    original = os.path.join(os.path.expanduser("~"), "school_log.json")
    try:
        if (
            os.path.exists(DB_FILE)
            and os.path.exists(STARI_JSON)
            and os.path.isfile(original)
            and _isti_sadrzaj(original, STARI_JSON)
        ):
            os.remove(STARI_JSON)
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
