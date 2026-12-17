"""Provjera nešifriranog izvoza i vraćanja na drugom računu.
Pokretanje iz mape projekta:  python -m unittest discover testovi"""

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

# Prije uvoza modula: aplikacija pri učitavanju izrađuje svoju mapu, a test ne smije dirati stvarne podatke.
_mapa = tempfile.TemporaryDirectory()
for _v in ("HOME", "APPDATA", "XDG_DATA_HOME"):
    os.environ[_v] = _mapa.name
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cryptography.fernet import Fernet  # noqa: E402

from pedagog import podaci as p  # noqa: E402
from pedagog.baza import Store  # noqa: E402


class Prozor(p.PodaciMixin):
    """Glavni prozor bez Tk-a, sa svojim ključem (kao zaseban račun)."""

    def __init__(self):
        self.db, self.fernet = Store.nova(), Fernet(Fernet.generate_key())
        self.settings = {"auto_backup": False}

    def refresh(self):
        pass

    def log_activity(self, _radnja):
        pass


def napuni(db):
    """Barem jedan redak u svakoj tablici."""
    db.save_entry(
        {"title": "Čakovec „šđž”\nred", "date": "2026-10-05", "time": "08:00", "type": "Sastanak", "status": "Dijete"}
    )
    db.save_entry({"title": "U košu", "date": "2026-10-06", "time": "08:00", "type": "Sastanak", "status": "Dijete"})
    db.delete_entry(next(e["id"] for e in db.entries() if e["title"] == "U košu"))
    db.save_reminder({"title": "R", "date": "2026-10-06", "time": "09:00"}, done=True)
    db.save_contact({"name": "Žana"})
    skupina = db.save_skupina(db.objekti()[0]["id"], "Pčelice", "vrtic")
    pid = db.save_plan("Plan", "tekst")
    db.save_vrednovanje(db.save_provedba(pid, "provedba", "2026-10-07"), "vrednovanje")
    db.add_aktiv()
    db.save_esej(db.add_esej(), "Igra", "čćžšđ", [[0, 2, "b"]])
    c = db.conn
    c.execute("INSERT INTO dijete(id,ime,prezime,skupina_id,ima_rjesenje) VALUES (7,'Đurđa','Čačić',?,1)", (skupina,))
    c.execute("INSERT INTO skrbnik(id,ime,prezime) VALUES (3,'Ana','Čačić')")
    c.execute("INSERT INTO dijete_skrbnik VALUES (7,3,'majka',1)")
    c.execute("INSERT INTO zaposlenik(id,ime,prezime) VALUES (4,'Iva','Horvat')")
    c.execute(
        "INSERT INTO zaposlenje(zaposlenik_id,skupina_id,uloga,dijete_id) VALUES (4,?,'asistent_uz_dijete',7)", (skupina,)
    )
    # Stanje koje okidač ne bi dopustio pri unosu ne smije spriječiti vraćanje podataka.
    c.execute("UPDATE dijete SET ima_rjesenje=0 WHERE id=7")
    c.execute("INSERT INTO clan_strucnog_tima(ime,prezime,uloga) VALUES ('M','N','mentorica')")
    c.execute("INSERT INTO literatura(naslov,godina) VALUES ('Knjiga','2020')")
    c.execute("UPDATE zadatak SET gotovo=1, zavrseno='2026-10-01' WHERE id=1")
    c.execute("DELETE FROM zadatak WHERE id=2")
    c.commit()


class NesifriraniIzvozTest(unittest.TestCase):
    def setUp(self):
        mapa = tempfile.TemporaryDirectory()
        self.addCleanup(mapa.cleanup)
        self.mapa = mapa.name
        self.json, self.baza = os.path.join(self.mapa, "izvoz.json"), os.path.join(self.mapa, "baza.pedb")
        self.poruke, dijalog = mock.Mock(), mock.Mock()
        self.poruke.askyesno.return_value = True
        dijalog.askopenfilename.return_value = dijalog.asksaveasfilename.return_value = self.json
        for ime, zamjena in (("DB_FILE", self.baza), ("messagebox", self.poruke), ("filedialog", dijalog)):
            z = mock.patch.object(p, ime, zamjena)
            z.start()
            self.addCleanup(z.stop)
        self.stari, self.novi = Prozor(), Prozor()
        self.addCleanup(lambda: (self.stari.db.close(), self.novi.db.close()))
        napuni(self.stari.db)

    def tablice(self, db):
        return db.u_json()["tablice"]

    def test_sve_se_vraca_na_drugom_racunu(self):
        for tablica, redci in self.tablice(self.stari.db).items():
            self.assertTrue(redci, f"test ne pokriva tablicu {tablica}")
        self.stari.export_json()
        self.novi.import_json()
        self.poruke.showerror.assert_not_called()
        s_diska = Store.otvori(self.novi.fernet, self.baza)
        self.addCleanup(s_diska.close)
        for db in (self.novi.db, s_diska):
            self.assertEqual(self.tablice(db), self.tablice(self.stari.db))
        okidaci = "SELECT count(*) FROM sqlite_master WHERE type='trigger'"
        self.assertEqual(*(a.db.conn.execute(okidaci).fetchone()[0] for a in (self.stari, self.novi)))
        self.assertEqual(sorted(x.split("_2")[0] for x in os.listdir(self.mapa)),
                         ["baza.pedb", "baza.pedb.before_import", "izvoz.json"])  # fmt: skip

    def test_odustajanje(self):
        self.poruke.askyesno.return_value = False
        self.stari.export_json()
        self.assertEqual(os.listdir(self.mapa), [])
        self.poruke.askyesno.return_value = True
        self.stari.export_json()
        self.poruke.askyesno.return_value = False
        prije = self.tablice(self.novi.db)
        self.novi.import_json()
        self.assertEqual(self.tablice(self.novi.db), prije)
        self.assertEqual(os.listdir(self.mapa), ["izvoz.json"])

    def test_nepotpun_izvoz_se_javlja_i_ne_ostavlja_datoteku(self):
        with mock.patch.object(Store, "sadrzi_sve_iz", return_value=False):
            self.stari.export_json()
        self.poruke.showerror.assert_called_once()
        self.poruke.showinfo.assert_not_called()
        self.assertEqual(os.listdir(self.mapa), [])

    def test_neispravan_izvoz_ne_mijenja_nista(self):
        prije = self.tablice(self.novi.db)
        dobar = self.stari.db.u_json()
        losi = (
            dict(dobar, verzija=2),
            dict(dobar, tablice=[]),
            dict(dobar, tablice=dict(dobar["tablice"], nova=[])),
            dict(dobar, tablice=dict(dobar["tablice"], unos=[{"novi_stupac": 1}])),
            dict(dobar, tablice=dict(dobar["tablice"], unos=[{"id": 1}])),
            dict(dobar, tablice=dict(dobar["tablice"], unos=5)),
            dict(dobar, tablice=dict(dobar["tablice"], skupina=[])),
        )
        for n, data in enumerate(losi):
            with self.subTest(n=n):
                self.poruke.showerror.reset_mock()
                with open(self.json, "w", encoding="utf-8") as f:
                    json.dump(data, f)
                self.novi.import_json()
                self.poruke.showerror.assert_called_once()
                self.assertEqual(self.tablice(self.novi.db), prije)

    def test_neuspjelo_spremanje_ne_mijenja_nista(self):
        self.stari.export_json()
        prije = self.tablice(self.novi.db)
        with mock.patch.object(Store, "save", side_effect=OSError("disk pun")):
            self.novi.import_json()
        self.poruke.showerror.assert_called_once()
        self.assertEqual(self.tablice(self.novi.db), prije)


if __name__ == "__main__":
    unittest.main()
