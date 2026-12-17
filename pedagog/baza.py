"""Baza podataka (SQLite). Živi u memoriji, a na disk se upisuje samo šifrirana (isti Fernet ključ
kao i prije), pa su podaci u pravim relacijskim tablicama, a datoteka nije čitljiva bez lozinke.
Zahtijeva Python 3.11+ (sqlite3 serialize / deserialize)."""

import json
import os
import sqlite3
from collections import Counter
from datetime import date, datetime, timedelta

from .config import DEFAULT_STATUSES, DEFAULT_TYPES, STATUS_DAK
from .plan_staziranja import PLAN_STAZIRANJA
from .pomocne import fold

SQLITE_HEADER = b"SQLite format 3\x00"
JSON_FORMAT, JSON_VERZIJA = "pedagog-asistent-izvoz", 1  # nešifrirani izvoz cijele baze

SCHEMA = """
-- ---------- dnevnik ----------
CREATE TABLE IF NOT EXISTS tip (
    id     INTEGER PRIMARY KEY,
    naziv  TEXT NOT NULL UNIQUE,
    boja   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS status (
    id            INTEGER PRIMARY KEY,
    naziv         TEXT NOT NULL UNIQUE,
    trazi_razred  INTEGER NOT NULL DEFAULT 0 CHECK (trazi_razred IN (0,1)),  -- 1 = status za djecu
    skolski       INTEGER NOT NULL DEFAULT 0 CHECK (skolski IN (0,1))        -- 1 = razred i odjeljenje
);

CREATE TABLE IF NOT EXISTS unos (
    id           INTEGER PRIMARY KEY,
    naslov       TEXT NOT NULL,
    datum        TEXT NOT NULL,
    vrijeme      TEXT NOT NULL,
    tip          TEXT NOT NULL DEFAULT '',
    osobe        TEXT NOT NULL DEFAULT '',
    status       TEXT NOT NULL DEFAULT '',
    razred       TEXT NOT NULL DEFAULT '',
    odjeljenje   TEXT NOT NULL DEFAULT '',
    -- vrtić i skupina djeteta u vrijeme unosa (razred i odjeljenje: đaci i unosi iz starijih verzija)
    vrtic        TEXT NOT NULL DEFAULT '',
    skupina      TEXT NOT NULL DEFAULT '',
    biljeske     TEXT NOT NULL DEFAULT '',
    obrisano_u   TEXT              -- NULL = aktivan unos, inače je u kanti
);
CREATE INDEX IF NOT EXISTS ix_unos_datum ON unos(datum);

CREATE TABLE IF NOT EXISTS podsjetnik (
    id        INTEGER PRIMARY KEY,
    naslov    TEXT NOT NULL,
    datum     TEXT NOT NULL,
    vrijeme   TEXT NOT NULL,
    biljeske  TEXT NOT NULL DEFAULT '',
    prikazan  INTEGER NOT NULL DEFAULT 0 CHECK (prikazan IN (0,1)),
    gotov     INTEGER NOT NULL DEFAULT 0 CHECK (gotov IN (0,1))
);

CREATE TABLE IF NOT EXISTS kontakt (
    id        INTEGER PRIMARY KEY,
    ime       TEXT NOT NULL,
    uloga     TEXT NOT NULL DEFAULT '',
    telefon   TEXT NOT NULL DEFAULT '',
    email     TEXT NOT NULL DEFAULT '',
    ucenik    TEXT NOT NULL DEFAULT '',
    biljeske  TEXT NOT NULL DEFAULT ''
);

-- ---------- vrtić ----------
CREATE TABLE IF NOT EXISTS objekt (
    id     INTEGER PRIMARY KEY,
    naziv  TEXT NOT NULL UNIQUE
);

-- Stručni tim: odvojen, nije vezan ni za jedan objekt (radi za sve)
CREATE TABLE IF NOT EXISTS clan_strucnog_tima (
    id       INTEGER PRIMARY KEY,
    ime      TEXT NOT NULL,
    prezime  TEXT NOT NULL,
    uloga    TEXT NOT NULL,       -- ključ iz ULOGE_TIMA ili naziv koji je korisnica sama upisala
    aktivan  INTEGER NOT NULL DEFAULT 1 CHECK (aktivan IN (0,1))
);

CREATE TABLE IF NOT EXISTS skupina (
    id         INTEGER PRIMARY KEY,
    objekt_id  INTEGER NOT NULL REFERENCES objekt(id) ON DELETE RESTRICT,
    naziv      TEXT NOT NULL,
    vrsta      TEXT NOT NULL CHECK (vrsta IN ('jaslice','vrtic','predskola')),
    UNIQUE (objekt_id, naziv)
);

CREATE TABLE IF NOT EXISTS zaposlenik (
    id       INTEGER PRIMARY KEY,
    ime      TEXT NOT NULL,
    prezime  TEXT NOT NULL,
    aktivan  INTEGER NOT NULL DEFAULT 1 CHECK (aktivan IN (0,1))
);

CREATE TABLE IF NOT EXISTS dijete (
    id                     INTEGER PRIMARY KEY,
    ime                    TEXT NOT NULL,
    prezime                TEXT NOT NULL,
    datum_rodjenja         TEXT,
    skupina_id             INTEGER REFERENCES skupina(id) ON DELETE SET NULL,
    ima_rjesenje           INTEGER NOT NULL DEFAULT 0 CHECK (ima_rjesenje IN (0,1)),
    roditelji_rastavljeni  INTEGER NOT NULL DEFAULT 0 CHECK (roditelji_rastavljeni IN (0,1)),
    skrbnistvo             TEXT NOT NULL DEFAULT 'oba_roditelja'
                           CHECK (skrbnistvo IN ('oba_roditelja','majka','otac','skrbnik')),
    aktivno                INTEGER NOT NULL DEFAULT 1 CHECK (aktivno IN (0,1)),
    napomene               TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS skrbnik (
    id       INTEGER PRIMARY KEY,
    ime      TEXT NOT NULL,
    prezime  TEXT NOT NULL,
    telefon  TEXT,
    email    TEXT
);

CREATE TABLE IF NOT EXISTS dijete_skrbnik (
    dijete_id   INTEGER NOT NULL REFERENCES dijete(id) ON DELETE CASCADE,
    skrbnik_id  INTEGER NOT NULL REFERENCES skrbnik(id) ON DELETE RESTRICT,
    srodstvo    TEXT NOT NULL CHECK (srodstvo IN ('majka','otac','skrbnik','drugo')),
    primarni    INTEGER NOT NULL DEFAULT 0 CHECK (primarni IN (0,1)),
    PRIMARY KEY (dijete_id, skrbnik_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_jedan_primarni ON dijete_skrbnik(dijete_id) WHERE primarni = 1;

CREATE TABLE IF NOT EXISTS zaposlenje (
    id             INTEGER PRIMARY KEY,
    zaposlenik_id  INTEGER NOT NULL REFERENCES zaposlenik(id) ON DELETE CASCADE,
    skupina_id     INTEGER NOT NULL REFERENCES skupina(id) ON DELETE CASCADE,
    uloga          TEXT NOT NULL CHECK (uloga IN ('odgojitelj','asistent_ispomoc','asistent_uz_dijete')),
    dijete_id      INTEGER REFERENCES dijete(id) ON DELETE CASCADE,
    CHECK ( (uloga = 'asistent_uz_dijete' AND dijete_id IS NOT NULL)
         OR (uloga <> 'asistent_uz_dijete' AND dijete_id IS NULL) )
);
CREATE INDEX IF NOT EXISTS ix_zaposlenje_skupina ON zaposlenje(skupina_id);
-- ista osoba ne može biti dvaput u istoj skupini s istom ulogom (i istim djetetom)
CREATE UNIQUE INDEX IF NOT EXISTS ux_zaposlenje ON zaposlenje(zaposlenik_id, skupina_id, uloga, COALESCE(dijete_id, 0));
CREATE INDEX IF NOT EXISTS ix_dijete_skupina ON dijete(skupina_id);

-- ---------- plan i program stažiranja ----------
CREATE TABLE IF NOT EXISTS faza (
    id          INTEGER PRIMARY KEY,
    oznaka      TEXT NOT NULL UNIQUE,          -- "I. faza" (bočna traka)
    naziv       TEXT NOT NULL,
    datum_od    TEXT NOT NULL,
    datum_do    TEXT NOT NULL,
    redoslijed  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS zadatak (
    id          INTEGER PRIMARY KEY,
    faza_id     INTEGER NOT NULL REFERENCES faza(id) ON DELETE CASCADE,
    grupa       TEXT NOT NULL,
    tekst       TEXT NOT NULL,
    gotovo      INTEGER NOT NULL DEFAULT 0 CHECK (gotovo IN (0,1)),
    rok         TEXT,
    zavrseno    TEXT CHECK (gotovo = 1 OR zavrseno IS NULL),
    redoslijed  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_zadatak_faza ON zadatak(faza_id);

-- istraživački rad postoji samo jednom (uvijek red s id = 1)
CREATE TABLE IF NOT EXISTS istrazivacki_rad (
    id     INTEGER PRIMARY KEY CHECK (id = 1),
    vrsta  TEXT NOT NULL DEFAULT 'istrazivacki' CHECK (vrsta IN ('istrazivacki','prakticni')),
    tema   TEXT NOT NULL DEFAULT ''
);

-- istraživački rad: plan -> provedbe -> vrednovanje (najviše jedno po provedbi)
CREATE TABLE IF NOT EXISTS plan (
    id          INTEGER PRIMARY KEY,
    naslov      TEXT NOT NULL,
    tekst       TEXT NOT NULL DEFAULT '',
    uneseno     TEXT NOT NULL,
    obrisano_u  TEXT                           -- NULL = aktivan, inače je u košu (s provedbama i vrednovanjima)
);

CREATE TABLE IF NOT EXISTS provedba (
    id       INTEGER PRIMARY KEY,
    plan_id  INTEGER NOT NULL REFERENCES plan(id) ON DELETE CASCADE,
    tekst    TEXT NOT NULL,
    datum    TEXT,
    uneseno  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_provedba_plan ON provedba(plan_id);

CREATE TABLE IF NOT EXISTS vrednovanje (
    id           INTEGER PRIMARY KEY,
    provedba_id  INTEGER NOT NULL UNIQUE REFERENCES provedba(id) ON DELETE CASCADE,
    tekst        TEXT NOT NULL,
    uneseno      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS strucni_aktiv (
    id                    INTEGER PRIMARY KEY,
    tema                  TEXT NOT NULL DEFAULT '',
    datum                 TEXT,
    planiranje            TEXT NOT NULL DEFAULT '',
    provedba              TEXT NOT NULL DEFAULT '',
    vrednovanje           TEXT NOT NULL DEFAULT '',
    planiranje_izmjena    TEXT,
    provedba_izmjena      TEXT,
    vrednovanje_izmjena   TEXT,
    obrisano_u            TEXT                 -- NULL = aktivan, inače je u košu
);

CREATE TABLE IF NOT EXISTS esej (
    id          INTEGER PRIMARY KEY,
    tema        TEXT NOT NULL DEFAULT '',
    tekst       TEXT NOT NULL DEFAULT '',
    izmjena     TEXT,
    oblik       TEXT NOT NULL DEFAULT '[]',    -- oblikovanje teksta kao JSON, vidi esej.py
    obrisano_u  TEXT                           -- NULL = aktivan, inače je u košu
);

CREATE TABLE IF NOT EXISTS literatura (
    id      INTEGER PRIMARY KEY,
    naslov  TEXT NOT NULL,
    autor   TEXT NOT NULL DEFAULT '',
    godina  TEXT NOT NULL
);

CREATE TRIGGER IF NOT EXISTS tr_asistent_dijete_ins BEFORE INSERT ON zaposlenje
WHEN NEW.uloga = 'asistent_uz_dijete'
BEGIN
    SELECT RAISE(ABORT, 'Dijete nema rješenje ili nije u toj skupini')
    WHERE NOT EXISTS (SELECT 1 FROM dijete
                      WHERE id = NEW.dijete_id AND ima_rjesenje = 1
                        AND skupina_id = NEW.skupina_id);
END;

CREATE TRIGGER IF NOT EXISTS tr_asistent_dijete_upd BEFORE UPDATE ON zaposlenje
WHEN NEW.uloga = 'asistent_uz_dijete'
BEGIN
    SELECT RAISE(ABORT, 'Dijete nema rješenje ili nije u toj skupini')
    WHERE NOT EXISTS (SELECT 1 FROM dijete
                      WHERE id = NEW.dijete_id AND ima_rjesenje = 1
                        AND skupina_id = NEW.skupina_id);
END;

CREATE VIEW IF NOT EXISTS v_osoblje_skupine AS
SELECT o.naziv AS objekt, s.naziv AS skupina, s.vrsta,
       z.ime || ' ' || z.prezime AS zaposlenik, w.uloga,
       d.ime || ' ' || d.prezime AS uz_dijete
FROM zaposlenje w
JOIN zaposlenik z ON z.id = w.zaposlenik_id
JOIN skupina s ON s.id = w.skupina_id
JOIN objekt o ON o.id = s.objekt_id
LEFT JOIN dijete d ON d.id = w.dijete_id;

CREATE VIEW IF NOT EXISTS v_djeca AS
SELECT o.naziv AS objekt, s.naziv AS skupina,
       d.ime || ' ' || d.prezime AS dijete, d.ima_rjesenje,
       d.roditelji_rastavljeni, d.skrbnistvo,
       k.ime || ' ' || k.prezime AS primarni_skrbnik, k.telefon
FROM dijete d
LEFT JOIN skupina s ON s.id = d.skupina_id
LEFT JOIN objekt o ON o.id = s.objekt_id
LEFT JOIN dijete_skrbnik ds ON ds.dijete_id = d.id AND ds.primarni = 1
LEFT JOIN skrbnik k ON k.id = ds.skrbnik_id;
"""

# Prikazni nazivi za vrijednosti koje se u bazi čuvaju kao ključevi.
VRSTE_SKUPINE = {"jaslice": "Jaslice", "vrtic": "Vrtić", "predskola": "Predškola"}
ULOGE_OSOBLJA = {
    "odgojitelj": "Odgojitelj",
    "asistent_ispomoc": "Asistent (ispomoć)",
    "asistent_uz_dijete": "Asistent uz dijete",
}
ULOGE_TIMA = {
    "mentorica": "Mentorica",
    "ravnateljica": "Ravnateljica",
    "zdravstveni_djelatnik": "Zdravstveni djelatnik",
    "racunovodstvo": "Računovodstvo",
    "tajnik": "Tajnik",
    "domar_vozac": "Domar - vozač",
    "referent_zastite": "Stručni referent za zaštitu na radu",
}
SKRBNISTVO = {"oba_roditelja": "Oba roditelja", "majka": "Majka", "otac": "Otac", "skrbnik": "Skrbnik"}
SRODSTVO = {"majka": "Majka", "otac": "Otac", "skrbnik": "Skrbnik", "drugo": "Drugo"}

VRSTE_RADA = {"istrazivacki": "Istraživački rad", "prakticni": "Praktični rad"}
TRI_POLJA = ("planiranje", "provedba", "vrednovanje")  # velika polja stručnog aktiva
# Stavke plana stažiranja koje idu u koš: vrsta -> (tablica, stupac s nazivom, opis u košu)
KOS_STAZIRANJA = {
    "aktiv": ("strucni_aktiv", "tema", "Stručni aktiv"),
    "esej": ("esej", "tema", "Ogledni esej"),
    "plan": ("plan", "naslov", "Plan istraživačkog rada"),
}
# Tablice čije je staro ograničenje (CHECK) prestrogo: tablica -> dio po kojem se prepoznaje.
# Stručni tim je dopuštao samo tri uloge, a esej samo jedan redak.
ZASTARJELE = {"clan_strucnog_tima": "'mentorica'", "esej": "CHECK (id = 1)"}

DA_NE = "da_ne"  # oznaka za stupac 0/1 koja se prikazuje kao Da / –

DEFAULT_OBJEKTI = ("Rakovac", "Švarča", "Turanj", "Mahično")

# Rječnik polja: ključ koji aplikacija koristi (engleski, kao u starom JSON-u) -> stupac u bazi
ENTRY_MAP = (
    ("title", "naslov"),
    ("date", "datum"),
    ("time", "vrijeme"),
    ("type", "tip"),
    ("person", "osobe"),
    ("status", "status"),
    ("grade", "razred"),
    ("section", "odjeljenje"),
    ("kindergarten", "vrtic"),
    ("group", "skupina"),
    ("notes", "biljeske"),
)
REMINDER_MAP = (("title", "naslov"), ("date", "datum"), ("time", "vrijeme"), ("notes", "biljeske"))
CONTACT_MAP = (
    ("name", "ime"),
    ("role", "uloga"),
    ("phone", "telefon"),
    ("email", "email"),
    ("student", "ucenik"),
    ("notes", "biljeske"),
)


# ----------------------------------------------------------------------
# Tabelarni pregled baze. Svaki pregled: kolone (naslov, oblikovanje), SQL i dozvoljeni filteri.
# Filter je uvjet s jednim parametrom; koriste se samo oni koje korisnik odabere.
# ----------------------------------------------------------------------
PREGLEDI = {
    "Djeca": {
        "kolone": (
            ("Vrtić", None),
            ("Skupina", None),
            ("Dijete", None),
            ("Rođen/a", None),
            ("Rješenje", DA_NE),
            ("Rastavljeni", DA_NE),
            ("Skrbništvo", SKRBNISTVO),
            ("Primarni skrbnik", None),
            ("Telefon", None),
            ("E-mail", None),
        ),
        "sql": """SELECT o.naziv, s.naziv, d.prezime || ' ' || d.ime, d.datum_rodjenja, d.ima_rjesenje,
                         d.roditelji_rastavljeni, d.skrbnistvo, TRIM(COALESCE(k.ime,'') || ' ' || COALESCE(k.prezime,'')),
                         k.telefon, k.email
                  FROM dijete d
                  LEFT JOIN skupina s ON s.id = d.skupina_id
                  LEFT JOIN objekt o ON o.id = s.objekt_id
                  LEFT JOIN dijete_skrbnik ds ON ds.dijete_id = d.id AND ds.primarni = 1
                  LEFT JOIN skrbnik k ON k.id = ds.skrbnik_id""",
        "filteri": {
            "objekt": "o.id = ?",
            "skupina": "s.id = ?",
            "rjesenje": "d.ima_rjesenje = ?",
            "rastavljeni": "d.roditelji_rastavljeni = ?",
            "skrbnistvo": "d.skrbnistvo = ?",
        },
        "poredak": "o.id, s.naziv, d.prezime, d.ime",
    },
    "Odgojitelji i asistenti": {
        "kolone": (("Vrtić", None), ("Skupina", None), ("Osoba", None), ("Uloga", ULOGE_OSOBLJA), ("Uz dijete", None)),
        "sql": """SELECT o.naziv, s.naziv, z.prezime || ' ' || z.ime, w.uloga,
                         TRIM(COALESCE(d.prezime,'') || ' ' || COALESCE(d.ime,''))
                  FROM zaposlenje w
                  JOIN zaposlenik z ON z.id = w.zaposlenik_id
                  JOIN skupina s ON s.id = w.skupina_id
                  JOIN objekt o ON o.id = s.objekt_id
                  LEFT JOIN dijete d ON d.id = w.dijete_id""",
        "filteri": {"objekt": "o.id = ?", "skupina": "s.id = ?", "uloga": "w.uloga = ?"},
        "poredak": "o.id, s.naziv, w.uloga, z.prezime",
    },
    "Skupine": {
        "kolone": (
            ("Vrtić", None),
            ("Skupina", None),
            ("Vrsta", VRSTE_SKUPINE),
            ("Djece", None),
            ("Odgojitelja", None),
            ("Asistenata", None),
        ),
        "sql": """SELECT o.naziv, s.naziv, s.vrsta,
                         (SELECT COUNT(*) FROM dijete d WHERE d.skupina_id = s.id),
                         (SELECT COUNT(*) FROM zaposlenje w WHERE w.skupina_id = s.id AND w.uloga = 'odgojitelj'),
                         (SELECT COUNT(*) FROM zaposlenje w WHERE w.skupina_id = s.id AND w.uloga <> 'odgojitelj')
                  FROM skupina s JOIN objekt o ON o.id = s.objekt_id""",
        "filteri": {"objekt": "o.id = ?", "vrsta": "s.vrsta = ?"},
        "poredak": "o.id, s.naziv",
    },
    "Stručni tim": {
        "kolone": (("Osoba", None), ("Uloga", ULOGE_TIMA)),
        "sql": "SELECT prezime || ' ' || ime, uloga FROM clan_strucnog_tima t",
        "filteri": {"uloga": "t.uloga = ?"},
        "poredak": "t.prezime, t.ime",
    },
    "Dnevnik (unosi)": {
        "kolone": (
            ("Datum", None),
            ("Vrijeme", None),
            ("Što sam radila", None),
            ("Osobe", None),
            ("Status", None),
            ("Tip", None),
            ("Bilješke", None),
        ),
        "sql": """SELECT u.datum, u.vrijeme, u.naslov, u.osobe, u.status, u.tip, u.biljeske
                  FROM unos u WHERE u.obrisano_u IS NULL""",
        "filteri": {
            "tip": "u.tip = ?",
            "status": "u.status = ?",
            "datum_od": "u.datum >= ?",
            "datum_do": "u.datum <= ?",
        },
        "poredak": "u.datum, u.vrijeme",
    },
    "Kontakti": {
        "kolone": (
            ("Ime", None),
            ("Uloga", None),
            ("Telefon", None),
            ("E-mail", None),
            ("Učenik / razred", None),
            ("Bilješke", None),
        ),
        "sql": "SELECT k.ime, k.uloga, k.telefon, k.email, k.ucenik, k.biljeske FROM kontakt k",
        "filteri": {"uloga": "k.uloga = ?"},
        "poredak": "k.ime",
    },
}


def _oblikuj(vrijednost, oblikovanje):
    if oblikovanje == DA_NE:
        return "Da" if vrijednost else "–"
    if isinstance(oblikovanje, dict):
        return oblikovanje.get(vrijednost, vrijednost or "")
    return "" if vrijednost is None else str(vrijednost)


def pripremi_dijete(d):
    """Provjere koje vrijede za svako dijete, upisano ručno ili uvezeno iz Excela: ime i prezime su obvezni,
    a datum rođenja je prazan ili GGGG-MM-DD. Vraća očišćenu kopiju podataka, a za neispravne diže
    ValueError s porukom za korisnicu."""
    d = dict(d, ime=d["ime"].strip(), prezime=d["prezime"].strip())
    d["datum_rodjenja"] = (d.get("datum_rodjenja") or "").strip()
    if not d["ime"] or not d["prezime"]:
        raise ValueError("Upišite ime i prezime djeteta.")
    if d["datum_rodjenja"]:
        try:
            datetime.strptime(d["datum_rodjenja"], "%Y-%m-%d")
        except ValueError:
            raise ValueError("Datum rođenja upišite kao GGGG-MM-DD.") from None
    return d


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


class Store:
    """Jedna baza u memoriji + šifrirano čuvanje na disk."""

    def __init__(self, conn):
        self.conn = conn
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")

    # ------------------------------------------------------------------
    # Otvaranje, migracija, čuvanje
    # ------------------------------------------------------------------
    @staticmethod
    def _need_py():
        if not hasattr(sqlite3.Connection, "serialize"):
            raise RuntimeError("Potreban je Python 3.11 ili noviji (za SQLite serialize/deserialize).")

    @classmethod
    def nova(cls):
        """Prazna baza sa zadanim objektima, tipovima i statusima."""
        cls._need_py()
        store = cls(sqlite3.connect(":memory:"))
        store.conn.executescript(SCHEMA)
        store._seed_objekti()
        store._seed_staziranje()
        for naziv, boja in DEFAULT_TYPES.items():
            store.conn.execute("INSERT OR IGNORE INTO tip(naziv, boja) VALUES (?,?)", (naziv, boja))
        for naziv, trazi in DEFAULT_STATUSES.items():
            store.conn.execute(
                "INSERT OR IGNORE INTO status(naziv, trazi_razred) VALUES (?,?)", (naziv, 1 if trazi else 0)
            )
        store._seed_dak()
        store.conn.commit()
        return store

    @classmethod
    def iz_bajtova(cls, raw):
        """Dekriptovan sadržaj: SQLite baza, ili (stare sigurnosne kopije) JSON dnevnik koji se prebacuje u SQLite."""
        cls._need_py()
        if not raw.startswith(SQLITE_HEADER):
            from .migracija import dnevnik_iz_jsona

            return dnevnik_iz_jsona(raw)
        conn = sqlite3.connect(":memory:")
        try:
            conn.deserialize(raw)
        except sqlite3.Error as exc:
            raise RuntimeError("Dnevnik je oštećen: " + str(exc))
        store = cls(conn)
        store._skloni_zastarjele()
        store.conn.executescript(SCHEMA)  # dodaje samo ono što fali (npr. tablice iz novijih verzija)
        store._prepisi_zastarjele()
        store._dodaj_stupce()
        store._seed_dak()
        store._prebaci_istrazivacki_rad()
        store._seed_objekti()
        store._seed_staziranje()
        store.conn.commit()
        from .migracija import prevedi_zadane_nazive

        prevedi_zadane_nazive(store)
        return store

    @classmethod
    def otvori(cls, fernet, putanja):
        """Otvara šifriranu bazu sa diska."""
        with open(putanja, "rb") as f:
            token = f.read()
        try:
            raw = fernet.decrypt(token)
        except Exception:
            raise RuntimeError("Dnevnik je zaključan ili oštećen. Podaci nisu učitani.")
        return cls.iz_bajtova(raw)

    def to_bytes(self):
        self.conn.commit()
        return self.conn.serialize()

    def save(self, fernet, db_path):
        """Šifrira cijelu bazu i atomski je upisuje na disk."""
        token = fernet.encrypt(self.to_bytes())
        tmp = db_path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(token)
        os.replace(tmp, db_path)

    def _tablice(self):
        """Nazivi svih tablica, redom kojim su u SCHEMA (roditelji prije djece zbog stranih ključeva)."""
        sql = "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY rowid"
        return [r["name"] for r in self.conn.execute(sql)]

    def u_json(self):
        """Cijela baza kao rječnik za nešifrirani izvoz. Tablice se čitaju iz same baze, pa se nova ne može zaboraviti."""
        return {
            "format": JSON_FORMAT,
            "verzija": JSON_VERZIJA,
            "izvezeno": _now(),
            "tablice": {t: [dict(r) for r in self.conn.execute(f"SELECT * FROM {t}")] for t in self._tablice()},
        }

    @classmethod
    def iz_json(cls, data):
        """Nešifrirani izvoz (u_json) -> nova baza. Ono što ova verzija ne poznaje ne preskače se tiho, nego diže
        RuntimeError. Stupci koji nedostaju (izvoz iz starije verzije) dobivaju zadanu vrijednost."""
        cls._need_py()
        if not isinstance(data, dict) or data.get("format") != JSON_FORMAT or not isinstance(data.get("tablice"), dict):
            raise RuntimeError("Neispravan format izvoza.")
        novija = "Izvoz je iz novije verzije aplikacije. Najprije nadogradite aplikaciju."
        if data.get("verzija") != JSON_VERZIJA:
            raise RuntimeError(novija)
        store = cls(sqlite3.connect(":memory:"))
        try:
            store.conn.executescript(SCHEMA)
            # Okidači provjeravaju nove unose, a ovdje se vraća postojeće stanje: zbog njih uvoz ne smije pasti.
            for r in store.conn.execute("SELECT name FROM sqlite_master WHERE type='trigger'").fetchall():
                store.conn.execute(f"DROP TRIGGER {r['name']}")
            tablice = store._tablice()
            if set(data["tablice"]) - set(tablice):
                raise RuntimeError(novija)
            for t in tablice:
                poznati = {r["name"] for r in store.conn.execute(f"PRAGMA table_info({t})")}
                for red in data["tablice"].get(t, []):
                    if set(red) - poznati:
                        raise RuntimeError(novija)
                    stupci = list(red)
                    store.conn.execute(
                        f"INSERT INTO {t}({','.join(stupci)}) VALUES ({','.join('?' * len(stupci))})",
                        [red[s] for s in stupci],
                    )
            store.conn.executescript(SCHEMA)  # vraća okidače
            store._seed_dak()
            store._seed_objekti()
            store._seed_staziranje()
            store.conn.commit()
        except (TypeError, sqlite3.Error) as exc:
            store.close()
            raise RuntimeError(f"Izvoz je oštećen: {exc}") from None
        except RuntimeError:
            store.close()
            raise
        return store

    def sadrzi_sve_iz(self, druga):
        """Ima li ova baza svaki redak druge baze (provjera izvoza prije nego što se korisnici javi uspjeh)."""
        ovdje, tamo = self.u_json()["tablice"], druga.u_json()["tablice"]
        return all({frozenset(r.items()) for r in tamo[t]} <= {frozenset(r.items()) for r in ovdje[t]} for t in tamo)

    def close(self):
        try:
            self.conn.close()
        except sqlite3.Error:
            pass

    def _dodaj_stupce(self):
        """Stupci dodani nakon prve verzije: CREATE TABLE IF NOT EXISTS ne mijenja tablicu koja već postoji.
        Postojeći podaci ostaju netaknuti, a novi stupac dobiva zadanu vrijednost."""
        stupci = {r["name"] for r in self.conn.execute("PRAGMA table_info(dijete)")}
        if "napomene" not in stupci:
            self.conn.execute("ALTER TABLE dijete ADD COLUMN napomene TEXT NOT NULL DEFAULT ''")
        stupci = {r["name"] for r in self.conn.execute("PRAGMA table_info(unos)")}
        for stupac in ("vrtic", "skupina"):
            if stupac not in stupci:
                self.conn.execute(f"ALTER TABLE unos ADD COLUMN {stupac} TEXT NOT NULL DEFAULT ''")

        if "skolski" not in {r["name"] for r in self.conn.execute("PRAGMA table_info(status)")}:
            self.conn.execute("ALTER TABLE status ADD COLUMN skolski INTEGER NOT NULL DEFAULT 0 CHECK (skolski IN (0,1))")
            # ako je korisnica već sama dodala takav status, odsad traži razred i odjeljenje
            self.conn.execute("UPDATE status SET trazi_razred=1, skolski=1 WHERE naziv=?", (STATUS_DAK,))

    def _seed_dak(self):
        self.conn.execute("INSERT OR IGNORE INTO status(naziv, trazi_razred, skolski) VALUES (?,1,1)", (STATUS_DAK,))

    def _skloni_zastarjele(self):
        """SQLite ne može ukloniti CHECK iz postojeće tablice. Zato se stara tablica sklanja, SCHEMA izrađuje
        novu, a _prepisi_zastarjele u nju prepisuje podatke."""
        for t, znak in ZASTARJELE.items():
            r = self.conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone()
            if r and znak in r["sql"]:
                self.conn.execute(f"ALTER TABLE {t} RENAME TO {t}_staro")

    def _prepisi_zastarjele(self):
        for t in ZASTARJELE:
            stupci = ",".join(r["name"] for r in self.conn.execute(f"PRAGMA table_info({t}_staro)"))
            if not stupci:
                continue
            self.conn.execute(f"INSERT INTO {t}({stupci}) SELECT {stupci} FROM {t}_staro")
            self.conn.execute(f"DROP TABLE {t}_staro")
            if t == "esej":  # prije je jedan, možda prazan, esej uvijek postojao
                self.conn.execute("DELETE FROM esej WHERE tema='' AND tekst=''")

    def _prebaci_istrazivacki_rad(self):
        """Prva verzija je imala po jedno polje Planiranje, Provedba i Vrednovanje. Upisani tekst postaje prvi
        plan, njegova provedba i njezino vrednovanje, a stari se stupci uklanjaju (pa se ovo radi samo jednom)."""
        stupci = {r["name"] for r in self.conn.execute("PRAGMA table_info(istrazivacki_rad)")}
        if "planiranje" not in stupci:
            return
        r = self.conn.execute("SELECT * FROM istrazivacki_rad").fetchone()
        if r and any(r[p].strip() for p in TRI_POLJA):
            vrijeme = {p: r[p + "_izmjena"] or _now() for p in TRI_POLJA}
            pid = self.conn.execute(
                "INSERT INTO plan(naslov,tekst,uneseno) VALUES (?,?,?)",
                (r["tema"].strip() or "Prvi plan", r["planiranje"], vrijeme["planiranje"]),
            ).lastrowid
            if r["provedba"].strip() or r["vrednovanje"].strip():  # vrednovanje mora imati svoju provedbu
                rid = self.conn.execute(
                    "INSERT INTO provedba(plan_id,tekst,uneseno) VALUES (?,?,?)",
                    (pid, r["provedba"], vrijeme["provedba"]),
                ).lastrowid
                if r["vrednovanje"].strip():
                    self.conn.execute(
                        "INSERT INTO vrednovanje(provedba_id,tekst,uneseno) VALUES (?,?,?)",
                        (rid, r["vrednovanje"], vrijeme["vrednovanje"]),
                    )
        for p in TRI_POLJA:
            for stupac in (p, p + "_izmjena"):
                self.conn.execute(f"ALTER TABLE istrazivacki_rad DROP COLUMN {stupac}")

    def _seed_objekti(self):
        for naziv in DEFAULT_OBJEKTI:
            self.conn.execute("INSERT OR IGNORE INTO objekt(naziv) VALUES (?)", (naziv,))

    def _seed_staziranje(self):
        """Upisuje početni plan stažiranja samo ako faza još nema. Ne uspoređuje se zadatak po zadatak:
        zadatak koji je korisnica izmijenila ili obrisala ne smije se vratiti pri sljedećem pokretanju."""
        self.conn.execute("INSERT OR IGNORE INTO istrazivacki_rad(id) VALUES (1)")
        if self.conn.execute("SELECT 1 FROM faza").fetchone():
            return
        for n, (oznaka, naziv, od, do, grupe) in enumerate(PLAN_STAZIRANJA, start=1):
            fid = self.conn.execute(
                "INSERT INTO faza(oznaka,naziv,datum_od,datum_do,redoslijed) VALUES (?,?,?,?,?)",
                (oznaka, naziv, od, do, n),
            ).lastrowid
            zadaci = [(grupa, tekst) for grupa, tekstovi in grupe for tekst in tekstovi]
            self.conn.executemany(
                "INSERT INTO zadatak(faza_id,grupa,tekst,redoslijed) VALUES (?,?,?,?)",
                [(fid, grupa, tekst, r) for r, (grupa, tekst) in enumerate(zadaci, start=1)],
            )

    # ------------------------------------------------------------------
    # Pomoćne funkcije
    # ------------------------------------------------------------------
    def _save_row(self, table, mapping, d, rid, extra=None):
        cols = [col for _k, col in mapping]
        vals = [str(d.get(k, "") if d.get(k, "") is not None else "") for k, _c in mapping]
        for col, val in (extra or {}).items():
            cols.append(col)
            vals.append(val)
        if rid is None:
            cur = self.conn.execute(f"INSERT INTO {table}({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", vals)
            return cur.lastrowid
        self.conn.execute(f"UPDATE {table} SET {','.join(c + '=?' for c in cols)} WHERE id=?", vals + [rid])
        return rid

    @staticmethod
    def _from_row(row, mapping):
        out = {"id": row["id"]}
        for k, col in mapping:
            out[k] = row[col]
        return out

    # ------------------------------------------------------------------
    # Tipovi i statusi
    # ------------------------------------------------------------------
    def types(self):
        return {r["naziv"]: r["boja"] for r in self.conn.execute("SELECT * FROM tip ORDER BY id")}

    def add_type(self, naziv, boja):
        with self.conn:
            self.conn.execute(
                "INSERT INTO tip(naziv, boja) VALUES (?,?) " "ON CONFLICT(naziv) DO UPDATE SET boja=excluded.boja",
                (naziv, boja),
            )

    def statuses(self):
        """{naziv: je li status za djecu}; i vrtićka i školska djeca su djeca."""
        return {r["naziv"]: bool(r["trazi_razred"]) for r in self.conn.execute("SELECT * FROM status ORDER BY id")}

    def skolski_statusi(self):
        """Statusi uz koje se upisuju razred i odjeljenje."""
        return {r["naziv"] for r in self.conn.execute("SELECT naziv FROM status WHERE skolski=1")}

    def add_status(self, naziv, trazi_razred, skolski=False):
        with self.conn:
            self.conn.execute(
                "INSERT INTO status(naziv, trazi_razred, skolski) VALUES (?,?,?) "
                "ON CONFLICT(naziv) DO UPDATE SET trazi_razred=excluded.trazi_razred, skolski=excluded.skolski",
                (naziv, 1 if trazi_razred or skolski else 0, 1 if skolski else 0),
            )

    # ------------------------------------------------------------------
    # Unosi i koš
    # ------------------------------------------------------------------
    def uvezi_unos(self, e, obrisano_u=None):
        """Upisuje unos iz rječnika (koristi se pri migraciji); obrisano_u != None znači da je u kanti."""
        d = {k: e.get(k, "") for k, _c in ENTRY_MAP}
        for k in ("title", "date", "time"):
            d[k] = d[k] or ""
        self._save_row("unos", ENTRY_MAP, d, None, {"obrisano_u": obrisano_u})

    def nove_stavke(self, druga):
        """Unosi, podsjetnici i kontakti iz baze `druga` kojih ovdje još nema: {tablica: [red, ...]}.
        Uspoređuje se sadržaj, a ne oznaka izbrisano / prikazano, pa se ni stavka iz koša ne uvozi ponovno."""
        out = {}
        for tablica, mapa in (("unos", ENTRY_MAP), ("podsjetnik", REMINDER_MAP), ("kontakt", CONTACT_MAP)):
            stupci = [s for _k, s in mapa]
            postoji = Counter(tuple(r[s] for s in stupci) for r in self.conn.execute(f"SELECT * FROM {tablica}"))
            out[tablica] = []
            for r in druga.conn.execute(f"SELECT * FROM {tablica} ORDER BY id"):
                kljuc = tuple(r[s] for s in stupci)
                if postoji[kljuc]:
                    postoji[kljuc] -= 1
                else:
                    out[tablica].append({s: r[s] for s in r.keys() if s != "id"})
        return out

    def dodaj_iz(self, druga):
        """Dodaje ono čega nema iz baze `druga` (sve ili ništa). Postojeći podaci i boje tipova se ne mijenjaju."""
        stavke = self.nove_stavke(druga)
        with self.conn:
            for tablica in ("tip", "status"):
                for r in druga.conn.execute(f"SELECT * FROM {tablica} ORDER BY id"):
                    stupci = [s for s in r.keys() if s != "id"]
                    self.conn.execute(
                        f"INSERT OR IGNORE INTO {tablica}({','.join(stupci)}) VALUES ({','.join('?' * len(stupci))})",
                        [r[s] for s in stupci],
                    )
            for tablica, redovi in stavke.items():
                for red in redovi:
                    self.conn.execute(
                        f"INSERT INTO {tablica}({','.join(red)}) VALUES ({','.join('?' * len(red))})",
                        list(red.values()),
                    )
        return stavke

    def entries(self):
        rows = self.conn.execute("SELECT * FROM unos WHERE obrisano_u IS NULL ORDER BY datum, vrijeme, id")
        return [self._from_row(r, ENTRY_MAP) for r in rows]

    def get_entry(self, eid):
        r = self.conn.execute("SELECT * FROM unos WHERE id=?", (eid,)).fetchone()
        return self._from_row(r, ENTRY_MAP) if r else {}

    def save_entry(self, e, eid=None):
        with self.conn:
            if eid is None:
                return self._save_row("unos", ENTRY_MAP, e, None, {"obrisano_u": None})
            return self._save_row("unos", ENTRY_MAP, e, eid)

    def delete_entry(self, eid):
        with self.conn:
            self.conn.execute("UPDATE unos SET obrisano_u=? WHERE id=?", (_now(), eid))

    def trash(self):
        """Sve u košu, najskorije izbrisano prvo. `vrsta` je "unos" (dnevnik) ili ključ iz KOS_STAZIRANJA."""
        rows = self.conn.execute("SELECT * FROM unos WHERE obrisano_u IS NOT NULL ORDER BY obrisano_u DESC, id DESC")
        out = [
            {"vrsta": "unos", "id": r["id"], "deleted": r["obrisano_u"], "entry": self._from_row(r, ENTRY_MAP)}
            for r in rows
        ]
        for vrsta, (tablica, naziv, opis) in KOS_STAZIRANJA.items():
            sql = f"SELECT id, {naziv} AS naziv, obrisano_u FROM {tablica} WHERE obrisano_u IS NOT NULL ORDER BY id DESC"
            for r in self.conn.execute(sql):
                unos = {"title": f'{opis}: {r["naziv"] or "(bez teme)"}', "date": "", "time": ""}
                out.append({"vrsta": vrsta, "id": r["id"], "deleted": r["obrisano_u"], "entry": unos})
        return sorted(out, key=lambda t: t["deleted"], reverse=True)

    def restore_entry(self, eid):
        with self.conn:
            self.conn.execute("UPDATE unos SET obrisano_u=NULL WHERE id=?", (eid,))
        return self.get_entry(eid)

    def purge_entry(self, eid):
        with self.conn:
            self.conn.execute("DELETE FROM unos WHERE id=? AND obrisano_u IS NOT NULL", (eid,))

    def empty_trash(self):
        with self.conn:
            self.conn.execute("DELETE FROM unos WHERE obrisano_u IS NOT NULL")
            for tablica, _naziv, _opis in KOS_STAZIRANJA.values():
                self.conn.execute(f"DELETE FROM {tablica} WHERE obrisano_u IS NOT NULL")

    def purge_old_trash(self, days):
        cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M")
        with self.conn:
            return sum(
                self.conn.execute(f"DELETE FROM {t} WHERE obrisano_u IS NOT NULL AND obrisano_u < ?", (cutoff,)).rowcount
                for t in ("unos", *(x[0] for x in KOS_STAZIRANJA.values()))
            )

    # ------------------------------------------------------------------
    # Podsjetnici
    # ------------------------------------------------------------------
    def reminders(self):
        out = []
        for r in self.conn.execute("SELECT * FROM podsjetnik ORDER BY datum, vrijeme, id"):
            d = self._from_row(r, REMINDER_MAP)
            d["fired"], d["done"] = bool(r["prikazan"]), bool(r["gotov"])
            out.append(d)
        return out

    def get_reminder(self, rid):
        for r in self.reminders():
            if r["id"] == rid:
                return r
        return {}

    def save_reminder(self, r, rid=None, fired=None, done=None, commit=True):
        extra = {
            "prikazan": 1 if (r.get("fired") if fired is None else fired) else 0,
            "gotov": 1 if (r.get("done") if done is None else done) else 0,
        }
        if commit:
            with self.conn:
                return self._save_row("podsjetnik", REMINDER_MAP, r, rid, extra)
        return self._save_row("podsjetnik", REMINDER_MAP, r, rid, extra)

    def update_reminder(self, rid, **fields):
        names = {"date": "datum", "time": "vrijeme", "fired": "prikazan", "done": "gotov"}
        sets, vals = [], []
        for k, v in fields.items():
            sets.append(names[k] + "=?")
            vals.append((1 if v else 0) if k in ("fired", "done") else v)
        with self.conn:
            self.conn.execute(f"UPDATE podsjetnik SET {','.join(sets)} WHERE id=?", vals + [rid])

    def delete_reminder(self, rid):
        with self.conn:
            self.conn.execute("DELETE FROM podsjetnik WHERE id=?", (rid,))

    # ------------------------------------------------------------------
    # Kontakti
    # ------------------------------------------------------------------
    def contacts(self):
        return [self._from_row(r, CONTACT_MAP) for r in self.conn.execute("SELECT * FROM kontakt ORDER BY id")]

    def get_contact(self, cid):
        r = self.conn.execute("SELECT * FROM kontakt WHERE id=?", (cid,)).fetchone()
        return self._from_row(r, CONTACT_MAP) if r else {}

    def save_contact(self, c, cid=None):
        with self.conn:
            return self._save_row("kontakt", CONTACT_MAP, c, cid)

    def delete_contact(self, cid):
        with self.conn:
            self.conn.execute("DELETE FROM kontakt WHERE id=?", (cid,))

    # ------------------------------------------------------------------
    # VRTIĆ: objekti, skupine
    # ------------------------------------------------------------------
    def objekti(self):
        return [dict(r) for r in self.conn.execute("SELECT * FROM objekt ORDER BY id")]

    def rename_objekt(self, oid, naziv):
        with self.conn:
            self.conn.execute("UPDATE objekt SET naziv=? WHERE id=?", (naziv, oid))

    def skupine(self, objekt_id):
        return [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM skupina WHERE objekt_id=? ORDER BY naziv COLLATE NOCASE", (objekt_id,)
            )
        ]

    def save_skupina(self, objekt_id, naziv, vrsta, sid=None):
        with self.conn:
            if sid is None:
                return self.conn.execute(
                    "INSERT INTO skupina(objekt_id,naziv,vrsta) VALUES (?,?,?)", (objekt_id, naziv, vrsta)
                ).lastrowid
            self.conn.execute("UPDATE skupina SET naziv=?, vrsta=? WHERE id=?", (naziv, vrsta, sid))
            return sid

    def sve_skupine(self):
        sql = """SELECT s.id, s.naziv, o.id AS objekt_id, o.naziv AS objekt FROM skupina s JOIN objekt o ON o.id = s.objekt_id
                 ORDER BY o.id, s.naziv COLLATE NOCASE"""
        return [dict(r) for r in self.conn.execute(sql)]

    def has_asistent(self, did):
        return self.conn.execute("SELECT 1 FROM zaposlenje WHERE dijete_id=?", (did,)).fetchone() is not None

    def delete_skupina(self, sid):
        """Briše skupinu i njeno osoblje; djeca ostaju u bazi, ali bez skupine."""
        with self.conn:
            self.conn.execute("DELETE FROM skupina WHERE id=?", (sid,))
            self._cleanup()

    def _cleanup(self):
        self.conn.execute("DELETE FROM zaposlenik WHERE id NOT IN (SELECT zaposlenik_id FROM zaposlenje)")
        self.conn.execute("DELETE FROM skrbnik WHERE id NOT IN (SELECT skrbnik_id FROM dijete_skrbnik)")

    # ------------------------------------------------------------------
    # VRTIĆ: djeca i primarni skrbnik
    # ------------------------------------------------------------------
    def djeca(self, skupina_id):
        sql = """SELECT d.*, k.ime AS sk_ime, k.prezime AS sk_prezime, k.telefon AS sk_telefon
                 FROM dijete d
                 LEFT JOIN dijete_skrbnik ds ON ds.dijete_id = d.id AND ds.primarni = 1
                 LEFT JOIN skrbnik k ON k.id = ds.skrbnik_id
                 WHERE d.skupina_id=? ORDER BY d.prezime COLLATE NOCASE, d.ime COLLATE NOCASE"""
        return [dict(r) for r in self.conn.execute(sql, (skupina_id,))]

    def skupine_djece(self):
        """(ime i prezime, vrtić, skupina) za svako dijete koje je u nekoj skupini."""
        sql = """SELECT d.ime || ' ' || d.prezime, o.naziv, s.naziv FROM dijete d
                 JOIN skupina s ON s.id = d.skupina_id JOIN objekt o ON o.id = s.objekt_id ORDER BY d.id"""
        return [tuple(r) for r in self.conn.execute(sql)]

    def get_dijete(self, did):
        r = self.conn.execute("SELECT * FROM dijete WHERE id=?", (did,)).fetchone()
        return dict(r) if r else {}

    def save_dijete(self, d, did=None, skrbnik=None):
        """Sprema dijete i (ako je zadan rječnik `skrbnik`) njegovog primarnog skrbnika u JEDNOJ transakciji:
        ako išta ne uspije, ne sprema se ništa (prije je dijete ostajalo spremljeno, a ponovni klik
        na Spremi pravio je duplikat)."""
        with self.conn:
            return self._save_dijete_i_skrbnika(d, did, skrbnik)

    def uvezi_djecu(self, djeca):
        """Sprema više nove djece (rječnici kao za save_dijete) u JEDNOJ transakciji: ili sva ili nijedno.
        Svako dijete prolazi isti put kao pri ručnom unosu. Vraća popis novih id-jeva."""
        with self.conn:
            return [self._save_dijete_i_skrbnika(d) for d in djeca]

    def ponisti_uvoz(self, ids):
        """Uklanja upravo uvezenu djecu (kad upis baze na disk nije uspio)."""
        with self.conn:
            self.conn.executemany("DELETE FROM dijete WHERE id=?", [(i,) for i in ids])

    def _save_dijete_i_skrbnika(self, d, did=None, skrbnik=None):
        """Zajednički put za ručni unos i uvoz; transakciju otvara pozivatelj."""
        did = self._save_dijete(pripremi_dijete(d), did)
        if skrbnik is not None:
            self._set_primarni_skrbnik(did, **skrbnik)
        return did

    def _save_dijete(self, d, did=None):
        vals = (
            d["ime"],
            d["prezime"],
            d.get("datum_rodjenja") or None,
            d["skupina_id"],
            1 if d.get("ima_rjesenje") else 0,
            1 if d.get("roditelji_rastavljeni") else 0,
            d.get("skrbnistvo") or "oba_roditelja",
            d.get("napomene") or "",
        )
        if did is None:
            return self.conn.execute(
                "INSERT INTO dijete(ime,prezime,datum_rodjenja,skupina_id,ima_rjesenje,"
                "roditelji_rastavljeni,skrbnistvo,napomene) VALUES (?,?,?,?,?,?,?,?)",
                vals,
            ).lastrowid
        prev = self.conn.execute("SELECT skupina_id FROM dijete WHERE id=?", (did,)).fetchone()
        # Asistent uz dijete vezan je za skupinu i za rješenje: ako se dijete prebaci u drugu skupinu
        # ili mu se skine rješenje, dodjela se uklanja (inače bi ostao asistent uz dijete bez rješenja).
        if prev and (prev["skupina_id"] != d["skupina_id"] or not vals[4]):
            self.conn.execute("DELETE FROM zaposlenje WHERE dijete_id=?", (did,))
            self._cleanup()
        self.conn.execute(
            "UPDATE dijete SET ime=?,prezime=?,datum_rodjenja=?,skupina_id=?,ima_rjesenje=?,"
            "roditelji_rastavljeni=?,skrbnistvo=?,napomene=? WHERE id=?",
            vals + (did,),
        )
        return did

    def delete_dijete(self, did):
        with self.conn:
            self.conn.execute("DELETE FROM dijete WHERE id=?", (did,))
            self._cleanup()

    def primarni_skrbnik(self, did):
        r = self.conn.execute(
            """SELECT k.id, k.ime, k.prezime, k.telefon, k.email, ds.srodstvo
               FROM dijete_skrbnik ds JOIN skrbnik k ON k.id = ds.skrbnik_id
               WHERE ds.dijete_id=? AND ds.primarni=1""",
            (did,),
        ).fetchone()
        return dict(r) if r else {}

    def set_primarni_skrbnik(self, did, ime, prezime, telefon="", email="", srodstvo="majka"):
        with self.conn:
            self._set_primarni_skrbnik(did, ime, prezime, telefon, email, srodstvo)

    def _set_primarni_skrbnik(self, did, ime, prezime, telefon="", email="", srodstvo="majka"):
        cur = self.primarni_skrbnik(did)
        if not ime and not prezime:
            if cur:
                self.conn.execute("DELETE FROM dijete_skrbnik WHERE dijete_id=? AND skrbnik_id=?", (did, cur["id"]))
                self._cleanup()
            return
        if cur:
            self.conn.execute(
                "UPDATE skrbnik SET ime=?,prezime=?,telefon=?,email=? WHERE id=?",
                (ime, prezime, telefon, email, cur["id"]),
            )
            self.conn.execute(
                "UPDATE dijete_skrbnik SET srodstvo=? WHERE dijete_id=? AND skrbnik_id=?",
                (srodstvo, did, cur["id"]),
            )
        else:
            kid = self.conn.execute(
                "INSERT INTO skrbnik(ime,prezime,telefon,email) VALUES (?,?,?,?)", (ime, prezime, telefon, email)
            ).lastrowid
            self.conn.execute(
                "INSERT INTO dijete_skrbnik(dijete_id,skrbnik_id,srodstvo,primarni) VALUES (?,?,?,1)",
                (did, kid, srodstvo),
            )

    # ------------------------------------------------------------------
    # VRTIĆ: odgojitelji i asistenti
    # ------------------------------------------------------------------
    def osoblje(self, skupina_id):
        sql = """SELECT w.id, w.uloga, w.dijete_id, z.ime, z.prezime,
                        d.ime AS dijete_ime, d.prezime AS dijete_prezime
                 FROM zaposlenje w JOIN zaposlenik z ON z.id = w.zaposlenik_id
                 LEFT JOIN dijete d ON d.id = w.dijete_id
                 WHERE w.skupina_id=?
                 ORDER BY CASE w.uloga WHEN 'odgojitelj' THEN 0 WHEN 'asistent_uz_dijete' THEN 1 ELSE 2 END,
                          z.prezime COLLATE NOCASE"""
        return [dict(r) for r in self.conn.execute(sql, (skupina_id,))]

    def zaposlenici(self):
        """Svi odgojitelji i asistenti (za povezivanje iste osobe s više skupina)."""
        return [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM zaposlenik ORDER BY prezime COLLATE NOCASE, ime COLLATE NOCASE, id"
            )
        ]

    def add_osoblje(self, skupina_id, ime, prezime, uloga, dijete_id=None, zaposlenik_id=None):
        """Povezuje osobu sa skupinom. Ako je zadan zaposlenik_id, koristi se postojeća osoba
        (ista osoba može raditi u više skupina, i u različitim objektima); inače se osoba stvara."""
        with self.conn:
            zid = (
                zaposlenik_id
                or self.conn.execute("INSERT INTO zaposlenik(ime,prezime) VALUES (?,?)", (ime, prezime)).lastrowid
            )
            return self.conn.execute(
                "INSERT INTO zaposlenje(zaposlenik_id,skupina_id,uloga,dijete_id) VALUES (?,?,?,?)",
                (zid, skupina_id, uloga, dijete_id),
            ).lastrowid

    def remove_osoblje(self, wid):
        with self.conn:
            self.conn.execute("DELETE FROM zaposlenje WHERE id=?", (wid,))
            self._cleanup()

    # ------------------------------------------------------------------
    # VRTIĆ: stručni tim (odvojen od objekata)
    # ------------------------------------------------------------------
    def strucni_tim(self):
        return [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM clan_strucnog_tima ORDER BY prezime COLLATE NOCASE, ime COLLATE NOCASE"
            )
        ]

    def uloge_tima(self):
        """{ključ: naziv} ponuđenih uloga i onih koje je korisnica sama upisala (dok ih netko ima)."""
        sql = "SELECT DISTINCT uloga FROM clan_strucnog_tima ORDER BY uloga COLLATE NOCASE"
        vlastite = [r["uloga"] for r in self.conn.execute(sql) if r["uloga"] not in ULOGE_TIMA]
        return {**ULOGE_TIMA, **{u: u for u in vlastite}}

    def save_clan_tima(self, ime, prezime, uloga, cid=None):
        with self.conn:
            if cid is None:
                return self.conn.execute(
                    "INSERT INTO clan_strucnog_tima(ime,prezime,uloga) VALUES (?,?,?)", (ime, prezime, uloga)
                ).lastrowid
            self.conn.execute(
                "UPDATE clan_strucnog_tima SET ime=?,prezime=?,uloga=? WHERE id=?", (ime, prezime, uloga, cid)
            )
            return cid

    def delete_clan_tima(self, cid):
        with self.conn:
            self.conn.execute("DELETE FROM clan_strucnog_tima WHERE id=?", (cid,))

    # ------------------------------------------------------------------
    # PLAN I PROGRAM STAŽIRANJA: faze i zadaci
    # ------------------------------------------------------------------
    def faze(self):
        """Faze redom, svaka s brojem zadataka (`ukupno`) i gotovih zadataka (`gotovih`)."""
        sql = """SELECT f.*, COUNT(z.id) AS ukupno, COALESCE(SUM(z.gotovo), 0) AS gotovih
                 FROM faza f LEFT JOIN zadatak z ON z.faza_id = f.id GROUP BY f.id ORDER BY f.redoslijed"""
        return [dict(r) for r in self.conn.execute(sql)]

    def save_faza(self, fid, naziv, datum_od, datum_do):
        with self.conn:
            self.conn.execute(
                "UPDATE faza SET naziv=?, datum_od=?, datum_do=? WHERE id=?", (naziv, datum_od, datum_do, fid)
            )

    def zadaci(self, faza_id):
        sql = "SELECT * FROM zadatak WHERE faza_id=? ORDER BY redoslijed, id"
        return [dict(r) for r in self.conn.execute(sql, (faza_id,))]

    def get_zadatak(self, zid):
        return dict(self.conn.execute("SELECT * FROM zadatak WHERE id=?", (zid,)).fetchone())

    def save_zadatak(self, faza_id, grupa, tekst, rok, zid=None):
        with self.conn:
            if zid is None:
                return self.conn.execute(
                    "INSERT INTO zadatak(faza_id,grupa,tekst,rok,redoslijed) SELECT ?,?,?,?,"
                    "COALESCE(MAX(redoslijed),0)+1 FROM zadatak WHERE faza_id=?",
                    (faza_id, grupa, tekst, rok or None, faza_id),
                ).lastrowid
            self.conn.execute("UPDATE zadatak SET grupa=?, tekst=?, rok=? WHERE id=?", (grupa, tekst, rok or None, zid))
            return zid

    def oznaci_zadatak(self, zid, gotovo):
        """Kvačica: gotov zadatak dobiva današnji datum završetka, a kad se skine, datum se briše.
        Vraća upisani datum završetka."""
        zavrseno = date.today().isoformat() if gotovo else None
        with self.conn:
            self.conn.execute(
                "UPDATE zadatak SET gotovo=?, zavrseno=? WHERE id=?", (1 if gotovo else 0, zavrseno, zid)
            )
        return zavrseno

    def set_rok(self, zid, rok):
        with self.conn:
            self.conn.execute("UPDATE zadatak SET rok=? WHERE id=?", (rok or None, zid))

    def set_zavrseno(self, zid, datum):
        with self.conn:
            self.conn.execute("UPDATE zadatak SET zavrseno=? WHERE id=? AND gotovo=1", (datum or None, zid))

    def delete_zadatak(self, zid):
        with self.conn:
            self.conn.execute("DELETE FROM zadatak WHERE id=?", (zid,))

    def rokovi(self, danas, dana=14):
        """(prošao rok, uskoro): nedovršeni zadaci kojima je rok prošao, odnosno ističe od danas do `dana` dana."""
        sql = """SELECT z.id, z.tekst, z.rok, z.faza_id, f.oznaka FROM zadatak z JOIN faza f ON f.id = z.faza_id
                 WHERE z.gotovo = 0 AND z.rok <= ? ORDER BY z.rok, f.redoslijed, z.redoslijed"""
        svi = [dict(r) for r in self.conn.execute(sql, ((danas + timedelta(days=dana)).isoformat(),))]
        iso = danas.isoformat()
        return [z for z in svi if z["rok"] < iso], [z for z in svi if z["rok"] >= iso]

    # ------------------------------------------------------------------
    # PLAN I PROGRAM STAŽIRANJA: stručne obveze
    # ------------------------------------------------------------------
    def istrazivacki_rad(self):
        return dict(self.conn.execute("SELECT * FROM istrazivacki_rad WHERE id=1").fetchone())

    def save_istrazivacki_rad(self, vrsta, tema):
        with self.conn:
            self.conn.execute("UPDATE istrazivacki_rad SET vrsta=?, tema=? WHERE id=1", (vrsta, tema))

    def planovi(self):
        """Planovi istraživačkog rada s brojem provedbi i vrednovanja."""
        sql = """SELECT p.id, p.naslov, COUNT(r.id) AS provedbi, COUNT(v.id) AS vrednovanja
                 FROM plan p LEFT JOIN provedba r ON r.plan_id = p.id LEFT JOIN vrednovanje v ON v.provedba_id = r.id
                 WHERE p.obrisano_u IS NULL GROUP BY p.id ORDER BY p.id"""
        return [dict(r) for r in self.conn.execute(sql)]

    def get_plan(self, pid):
        """Plan s popisom `provedbe`; svaka provedba ima `vrednovanje` (rječnik ili None)."""
        plan = dict(self.conn.execute("SELECT * FROM plan WHERE id=?", (pid,)).fetchone(), provedbe=[])
        sql = """SELECT r.*, v.id AS v_id, v.tekst AS v_tekst, v.uneseno AS v_uneseno
                 FROM provedba r LEFT JOIN vrednovanje v ON v.provedba_id = r.id
                 WHERE r.plan_id=? ORDER BY r.datum IS NULL, r.datum, r.id"""
        for r in self.conn.execute(sql, (pid,)):
            v = {"id": r["v_id"], "tekst": r["v_tekst"], "uneseno": r["v_uneseno"]} if r["v_id"] else None
            plan["provedbe"].append({k: r[k] for k in ("id", "tekst", "datum", "uneseno")} | {"vrednovanje": v})
        return plan

    def save_plan(self, naslov, tekst, pid=None):
        with self.conn:
            if pid is None:
                return self.conn.execute(
                    "INSERT INTO plan(naslov,tekst,uneseno) VALUES (?,?,?)", (naslov, tekst, _now())
                ).lastrowid
            self.conn.execute("UPDATE plan SET naslov=?, tekst=? WHERE id=?", (naslov, tekst, pid))
            return pid

    def save_provedba(self, plan_id, tekst, datum, rid=None):
        with self.conn:
            if rid is None:
                return self.conn.execute(
                    "INSERT INTO provedba(plan_id,tekst,datum,uneseno) VALUES (?,?,?,?)",
                    (plan_id, tekst, datum or None, _now()),
                ).lastrowid
            self.conn.execute("UPDATE provedba SET tekst=?, datum=? WHERE id=?", (tekst, datum or None, rid))
            return rid

    def save_vrednovanje(self, provedba_id, tekst, vid=None):
        with self.conn:
            if vid is None:
                return self.conn.execute(
                    "INSERT INTO vrednovanje(provedba_id,tekst,uneseno) VALUES (?,?,?)", (provedba_id, tekst, _now())
                ).lastrowid
            self.conn.execute("UPDATE vrednovanje SET tekst=? WHERE id=?", (tekst, vid))
            return vid

    def delete_plan(self, pid):
        """Plan ide u koš; provedbe i vrednovanja ostaju vezani uz njega i vraćaju se zajedno s njim."""
        with self.conn:
            self.conn.execute("UPDATE plan SET obrisano_u=? WHERE id=?", (_now(), pid))

    def delete_provedba(self, rid):
        with self.conn:
            self.conn.execute("DELETE FROM provedba WHERE id=?", (rid,))

    def delete_vrednovanje(self, vid):
        with self.conn:
            self.conn.execute("DELETE FROM vrednovanje WHERE id=?", (vid,))

    def aktivi(self):
        sql = "SELECT * FROM strucni_aktiv WHERE obrisano_u IS NULL ORDER BY datum IS NULL, datum, id"
        return [dict(r) for r in self.conn.execute(sql)]

    def add_aktiv(self):
        with self.conn:
            return self.conn.execute("INSERT INTO strucni_aktiv DEFAULT VALUES").lastrowid

    def save_aktiv(self, aid, d):
        """Sprema polja iz `d`; uz Planiranje, Provedbu i Vrednovanje bilježi vrijeme kad im se tekst promijenio."""
        staro = self.conn.execute("SELECT * FROM strucni_aktiv WHERE id=?", (aid,)).fetchone()
        d = dict(d, **{p + "_izmjena": _now() for p in TRI_POLJA if d[p] != staro[p]})
        with self.conn:
            self.conn.execute(
                f"UPDATE strucni_aktiv SET {','.join(k + '=?' for k in d)} WHERE id=?", (*d.values(), aid)
            )

    def delete_aktiv(self, aid):
        with self.conn:
            self.conn.execute("UPDATE strucni_aktiv SET obrisano_u=? WHERE id=?", (_now(), aid))

    def restore_staz(self, vrsta, rid):
        with self.conn:
            self.conn.execute(f"UPDATE {KOS_STAZIRANJA[vrsta][0]} SET obrisano_u=NULL WHERE id=?", (rid,))

    def purge_staz(self, vrsta, rid):
        with self.conn:
            self.conn.execute(
                f"DELETE FROM {KOS_STAZIRANJA[vrsta][0]} WHERE id=? AND obrisano_u IS NOT NULL", (rid,)
            )

    def eseji(self):
        rows = self.conn.execute("SELECT * FROM esej WHERE obrisano_u IS NULL ORDER BY id")
        return [dict(r, oblik=json.loads(r["oblik"])) for r in rows]

    def add_esej(self):
        with self.conn:
            return self.conn.execute("INSERT INTO esej DEFAULT VALUES").lastrowid

    def save_esej(self, eid, tema, tekst, oblik=()):
        with self.conn:
            self.conn.execute(
                "UPDATE esej SET tema=?, tekst=?, oblik=?, izmjena=? WHERE id=?",
                (tema, tekst, json.dumps(oblik), _now(), eid),
            )

    def delete_esej(self, eid):
        with self.conn:
            self.conn.execute("UPDATE esej SET obrisano_u=? WHERE id=?", (_now(), eid))

    def literatura(self):
        return [dict(r) for r in self.conn.execute("SELECT * FROM literatura ORDER BY id")]

    def save_literatura(self, naslov, autor, godina, lid=None):
        with self.conn:
            if lid is None:
                return self.conn.execute(
                    "INSERT INTO literatura(naslov,autor,godina) VALUES (?,?,?)", (naslov, autor, godina)
                ).lastrowid
            self.conn.execute("UPDATE literatura SET naslov=?, autor=?, godina=? WHERE id=?", (naslov, autor, godina, lid))
            return lid

    def delete_literatura(self, lid):
        with self.conn:
            self.conn.execute("DELETE FROM literatura WHERE id=?", (lid,))

    # ------------------------------------------------------------------
    # Imena iz baze za autokompletiranje u unosu
    # ------------------------------------------------------------------
    def known_names(self):
        sql = """SELECT ime || ' ' || prezime AS n FROM dijete
                 UNION SELECT ime || ' ' || prezime FROM skrbnik
                 UNION SELECT ime || ' ' || prezime FROM zaposlenik
                 UNION SELECT ime || ' ' || prezime FROM clan_strucnog_tima"""
        return sorted({r["n"].strip() for r in self.conn.execute(sql) if r["n"].strip()}, key=str.lower)

    def tabela(self, pregled, filteri=None, tekst=""):
        """Vraća (redovi, ukupno) za odabrani pregled. `filteri` je rječnik {ključ: vrijednost} (prazne
        vrijednosti se preskaču); `tekst` traži riječi u svim kolonama, bez obzira na kvačice."""
        p = PREGLEDI[pregled]
        uvjeti, parametri = [], []
        for kljuc, vrijednost in (filteri or {}).items():
            if vrijednost in (None, "") or kljuc not in p["filteri"]:
                continue
            uvjeti.append(p["filteri"][kljuc])
            parametri.append(vrijednost)
        sql = p["sql"]
        if uvjeti:
            sql += (" AND " if " WHERE " in sql else " WHERE ") + " AND ".join(uvjeti)
        sql += " ORDER BY " + p["poredak"]
        ukupno = self.conn.execute(f"SELECT COUNT(*) FROM ({p['sql']})").fetchone()[0]
        redovi = [[_oblikuj(v, o) for v, (_n, o) in zip(r, p["kolone"])] for r in self.conn.execute(sql, parametri)]
        pojmovi = fold(tekst).split()
        if pojmovi:
            redovi = [r for r in redovi if all(t in fold(" ".join(r)) for t in pojmovi)]
        return redovi, ukupno
