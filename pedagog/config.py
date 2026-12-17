"""Putanje do datoteka, boje, zadane vrijednosti, prečaci i postavke aplikacije."""

import json
import os
import sys


# --- PUTANJE ---------------------------------------------------------------
# Svi podaci su u posebnom folderu aplikacije:
#   Windows: %APPDATA%\PedagogAsistent     macOS: ~/Library/Application Support/PedagogAsistent
#   Linux:   ~/.local/share/PedagogAsistent
def _app_data_dir():
    home = os.path.expanduser("~")
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.join(home, "AppData", "Roaming")
    elif sys.platform == "darwin":
        base = os.path.join(home, "Library", "Application Support")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.join(home, ".local", "share")
    # Aplikacija se sada zove Pancho, ali mapa zadržava staro ime: inače se postojeći dnevnik ne bi našao.
    return os.path.join(base, "PedagogAsistent")


APP_DIR = _app_data_dir()
try:
    os.makedirs(APP_DIR, exist_ok=True)
    if sys.platform != "win32":
        os.chmod(APP_DIR, 0o700)  # samo vlasnik smije čitati folder
except OSError:
    pass

DB_FILE = os.path.join(APP_DIR, "school_log.pedb")  # šifrirana SQLite baza
SECURITY_FILE = os.path.join(APP_DIR, "pedagog_asistent_security.json")  # prijava i ključ za oporavak
LAWS_FILE = os.path.join(APP_DIR, "pedagog_asistent_laws.json")  # tekst zakona i pravilnika
SETTINGS_FILE = os.path.join(APP_DIR, "pedagog_asistent_settings.json")  # postavke
ACTIVITY_FILE = os.path.join(APP_DIR, "pedagog_asistent_activity.json")  # evidencija aktivnosti
AUTO_BACKUP_DIR = os.path.join(APP_DIR, "AutoBackup")


# --- BOJE ------------------------------------------------------------------
# Pozadina, bijela "kartica", boja teksta i boja označenog reda.
BG, CARD, TEXT, SEL = "#fff8fa", "#ffffff", "#5e4458", "#e3b9dc"
# Šest pastelnih boja koje se nude za tipove događaja:
PALETTE = ["#f0d9ef", "#fcdce1", "#ffe6bb", "#e9ecce", "#cde9dc", "#c4dfe5"]


# --- ZADANE VRIJEDNOSTI (koriste se kad se aplikacija prvi put pokrene) ------
DEFAULT_TYPES = {
    "Sastanak": "#f0d9ef",
    "Roditeljski sastanak": "#fcdce1",
    "Rad u skupini": "#ffe6bb",
    "Administrativni poslovi": "#e9ecce",
    "Podrška djetetu": "#cde9dc",
    "Ostalo": "#c4dfe5",
}
# Status osobe -> je li to dijete (tada se uz unos upisuju njegov vrtić i skupina).
DEFAULT_STATUSES = {"Roditelj": False, "Dijete": True, "Odgojitelj": False, "Ostalo": False}
# Zadani status za školsku djecu: uz njega se upisuju razred i odjeljenje, a ne vrtić i skupina.
STATUS_DAK = "Đak"
# Koliko dana izbrisani unosi ostaju u košu prije trajnog uklanjanja:
TRASH_DAYS = 30
MIN_PASSWORD_LEN = 8


# --- PREČICE NA TASTATURI ----------------------------------------------------
# Red: (kombinacija, tekst za prikaz, opis, naziv metode u App). "Mod" je Ctrl (Cmd na Macu).
SHORTCUTS = [
    ("<Mod-n>", "Ctrl+N", "Novi unos", "entry_dialog"),
    ("<Mod-r>", "Ctrl+R", "Novi podsjetnik", "new_reminder"),
    ("<Mod-Shift-R>", "Ctrl+Shift+R", "Otvori popis podsjetnika", "open_reminders"),
    ("<Mod-l>", "Ctrl+L", "Otvori zakone i pravilnike", "open_laws"),
    ("<Mod-p>", "Ctrl+P", "Otvori izvješće o osobi", "open_person"),
    ("<Mod-s>", "Ctrl+S", "Spremi dnevno izvješće kao PDF", "export_pdf"),
    ("<Mod-Shift-T>", "Ctrl+Shift+T", "Otvori koš za smeće", "open_trash"),
    ("<Mod-f>", "Ctrl+F", "Pretraži dnevnik", "focus_search"),
    ("<F5>", "F5", "Idi na današnji dan", "go_today"),
    ("<Alt-Left>", "Alt+Left", "Prethodni dan (ili tjedan / mjesec)", "go_prev"),
    ("<Alt-Right>", "Alt+Right", "Sljedeći dan (ili tjedan / mjesec)", "go_next"),
    ("<F1>", "F1", "Prikaži ovaj popis prečaca", "show_shortcuts"),
]

# Prečaci koje važe samo na određenom mjestu (prikazuju se u listi na F1):
EXTRA_SHORTCUTS = [
    ("Delete", "Izbriši odabrani unos (ide u koš)"),
    ("Enter", "Uredi odabrani unos (kad je popis označen)"),
    ("Ctrl+Enter", "Spremi unos ili podsjetnik, čak i dok pišete bilješke"),
]


# --- PODEŠAVANJA -------------------------------------------------------------
def read_app_settings():
    settings = {
        "auto_backup": True,
        "backup_interval_minutes": 60,
        "idle_lock_minutes": 10,
        "failed_attempt_limit": 5,
        "lockout_seconds": 30,
    }
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            saved = json.load(f)
        if isinstance(saved, dict):
            settings.update(saved)
    except (OSError, ValueError, TypeError):
        pass
    return settings


def int_setting(settings, key, default, minimum):
    """Cijeli broj iz postavki. Neispravna vrijednost (npr. ručno izmijenjena datoteka) daje zadanu,
    umjesto da sruši provjeru (npr. automatsko zaključavanje bi prestalo raditi)."""
    try:
        value = int(settings.get(key, default))
    except (TypeError, ValueError):
        value = default
    return max(minimum, value)


def write_app_settings(settings):
    tmp = SETTINGS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(settings, f, ensure_ascii=False, indent=2)
    os.replace(tmp, SETTINGS_FILE)
