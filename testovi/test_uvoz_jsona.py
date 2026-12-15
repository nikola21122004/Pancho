"""Provjera uvoza starog JSON dnevnika iz izbornika Ostalo.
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


def unos(naslov, datum="2026-10-05", tip="Meeting", status="Student"):
    return {"title": naslov, "date": datum, "time": "08:00", "type": tip, "status": status, "minutes": "", "grade": "3"}


class Prozor(p.PodaciMixin):
    """Glavni prozor bez Tk-a: samo ono što uvoz koristi."""

    def __init__(self):
        self.db, self.fernet = Store.nova(), Fernet(Fernet.generate_key())
        self.settings = {"auto_backup": False}

    def refresh(self):
        pass

    def log_activity(self, _radnja):
        pass


class UvozJsonaTest(unittest.TestCase):
    def setUp(self):
        mapa = tempfile.TemporaryDirectory()
        self.addCleanup(mapa.cleanup)
        self.mapa = mapa.name
        self.json, self.baza = os.path.join(self.mapa, "stari.json"), os.path.join(self.mapa, "baza.pedb")
        self.poruke = mock.Mock()
        self.poruke.askyesno.return_value = True
        dijalog = mock.Mock()
        dijalog.askopenfilename.return_value = self.json
        for ime, zamjena in (("DB_FILE", self.baza), ("messagebox", self.poruke), ("filedialog", dijalog)):
            z = mock.patch.object(p, ime, zamjena)
            z.start()
            self.addCleanup(z.stop)
        self.app = Prozor()
        self.addCleanup(self.app.db.close)
        self.app.db.save_entry(dict(unos("Postojeći"), type="Sastanak", status="Dijete"))
        self.app.db.add_type("Sastanak", "#123456")
        objekt = self.app.db.objekti()[0]["id"]
        self.skupina = self.app.db.save_skupina(objekt, "Pčelice", "vrtic")
        self.app.db.save_dijete({"ime": "Ana", "prezime": "Horvat", "skupina_id": self.skupina})
        self.app.save()

    def uvezi(self, data, kodiranje="utf-8"):
        with open(self.json, "w", encoding=kodiranje) as f:
            f.write(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False))
        with open(self.json, "rb") as f:
            prije = f.read()
        self.app.import_json()
        with open(self.json, "rb") as f:
            self.assertEqual(f.read(), prije)

    def naslovi(self):
        s_diska = Store.otvori(self.app.fernet, self.baza)
        self.addCleanup(s_diska.close)
        self.assertEqual(s_diska.entries(), self.app.db.entries())
        return sorted(e["title"] for e in s_diska.entries())

    def test_dodaje_i_cuva_postojece(self):
        self.uvezi(
            {
                "types": {"Meeting": "#ffffff", "Moj tip": "#abcdef"},
                "statuses": {"Student": True, "Mentorica": False},
                "entries": [unos("Prvi"), unos("Drugi", tip="Moj tip", status="Mentorica")],
                "trash": [{"entry": unos("Izbrisan"), "deleted": "2026-12-01 10:00"}],
                "reminders": [{"title": "R", "date": "2026-10-06", "time": "09:00", "done": True}],
                "contacts": [{"name": "Žana"}],
            },
            "utf-8-sig",
        )
        self.poruke.showerror.assert_not_called()
        self.assertEqual(self.naslovi(), ["Drugi", "Postojeći", "Prvi"])
        db = self.app.db
        self.assertEqual([t["entry"]["title"] for t in db.trash()], ["Izbrisan"])
        self.assertTrue(db.reminders()[0]["done"])
        self.assertEqual(db.contacts()[0]["name"], "Žana")
        self.assertEqual((db.types()["Sastanak"], db.types()["Moj tip"]), ("#123456", "#abcdef"))
        self.assertIn("Mentorica", db.statuses())
        self.assertEqual(len(db.djeca(self.skupina)), 1)
        self.assertEqual(len([x for x in os.listdir(self.mapa) if ".before_import_" in x]), 1)

    def test_ponovni_uvoz_ne_pravi_duplikate(self):
        data = {"entries": [unos("Prvi"), unos("Isti"), unos("Isti")]}
        self.uvezi(data)
        self.assertEqual(self.naslovi(), ["Isti", "Isti", "Postojeći", "Prvi"])
        self.app.db.delete_entry(next(e["id"] for e in self.app.db.entries() if e["title"] == "Prvi"))
        self.app.save()
        self.uvezi(data)  # izbrisani unos je u košu i ne vraća se
        self.assertEqual(self.naslovi(), ["Isti", "Isti", "Postojeći"])

    def test_datum_bez_nula_se_ureduje(self):
        self.uvezi({"entries": [unos("Prvi", "2026-1-5")]})
        self.assertEqual(self.app.db.entries()[0]["date"], "2026-01-05")

    def test_odustajanje_i_neispravne_datoteke_ne_mijenjaju_nista(self):
        self.poruke.askyesno.return_value = False
        self.uvezi({"entries": [unos("Prvi")]})
        self.poruke.askyesno.return_value = True
        lose = ("{", "[]", "{}", {"entries": [1]}, {"entries": [], "types": []}, {"entries": [], "reminders": 5})
        lose += tuple({"entries": [unos("Dobar"), unos("Loš", d)]} for d in ("", "5.10.2026.", "2026-13-01"))
        lose += ({"entries": [unos("Dobar")], "contacts": None},)
        for data in lose:
            with self.subTest(data=data):
                self.poruke.showerror.reset_mock()
                self.uvezi(data)
                self.assertEqual(self.naslovi(), ["Postojeći"])
                if data != {"entries": [], "types": []}:
                    self.poruke.showerror.assert_called_once()

    def test_neuspjelo_spremanje_se_javlja(self):
        with mock.patch.object(Store, "save", side_effect=OSError("disk pun")):
            self.uvezi({"entries": [unos("Prvi")]})
        self.poruke.showerror.assert_called_once()
        self.poruke.showinfo.assert_not_called()


if __name__ == "__main__":
    unittest.main()
