"""Baza podataka (SQLite). Živi u memoriji, a na disk se upisuje samo šifrirana (isti Fernet ključ
kao i prije), pa su podaci u pravim relacijskim tablicama, a datoteka nije čitljiva bez lozinke.
Zahtijeva Python 3.11+ (sqlite3 serialize / deserialize)."""

import os
import sqlite3
from datetime import datetime, timedelta

from .config import DEFAULT_STATUSES, DEFAULT_TYPES
from .pomocne import fold

SQLITE_HEADER = b"SQLite format 3\x00"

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
    trazi_razred  INTEGER NOT NULL DEFAULT 0 CHECK (trazi_razred IN (0,1))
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
    uloga    TEXT NOT NULL CHECK (uloga IN ('mentorica','ravnateljica','zdravstveni_djelatnik')),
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
}
SKRBNISTVO = {"oba_roditelja": "Oba roditelja", "majka": "Majka", "otac": "Otac", "skrbnik": "Skrbnik"}
SRODSTVO = {"majka": "Majka", "otac": "Otac", "skrbnik": "Skrbnik", "drugo": "Drugo"}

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
        for naziv, boja in DEFAULT_TYPES.items():
            store.conn.execute("INSERT OR IGNORE INTO tip(naziv, boja) VALUES (?,?)", (naziv, boja))
        for naziv, trazi in DEFAULT_STATUSES.items():
            store.conn.execute(
                "INSERT OR IGNORE INTO status(naziv, trazi_razred) VALUES (?,?)", (naziv, 1 if trazi else 0)
            )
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
        store.conn.executescript(SCHEMA)  # dodaje samo ono što fali (npr. tablice iz novijih verzija)
        store._dodaj_stupce()
        store._seed_objekti()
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

    def _seed_objekti(self):
        for naziv in DEFAULT_OBJEKTI:
            self.conn.execute("INSERT OR IGNORE INTO objekt(naziv) VALUES (?)", (naziv,))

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
        return {r["naziv"]: bool(r["trazi_razred"]) for r in self.conn.execute("SELECT * FROM status ORDER BY id")}

    def add_status(self, naziv, trazi_razred):
        with self.conn:
            self.conn.execute(
                "INSERT INTO status(naziv, trazi_razred) VALUES (?,?) "
                "ON CONFLICT(naziv) DO UPDATE SET trazi_razred=excluded.trazi_razred",
                (naziv, 1 if trazi_razred else 0),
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
        rows = self.conn.execute("SELECT * FROM unos WHERE obrisano_u IS NOT NULL ORDER BY obrisano_u DESC, id DESC")
        return [{"id": r["id"], "deleted": r["obrisano_u"], "entry": self._from_row(r, ENTRY_MAP)} for r in rows]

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

    def purge_old_trash(self, days):
        cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M")
        with self.conn:
            cur = self.conn.execute("DELETE FROM unos WHERE obrisano_u IS NOT NULL AND obrisano_u < ?", (cutoff,))
        return cur.rowcount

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
