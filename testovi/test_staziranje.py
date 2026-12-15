"""Provjera plana i programa stažiranja (baza i koš).  Pokretanje:  python -m unittest discover testovi"""

import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from unittest import mock

# Prije uvoza modula: aplikacija pri učitavanju izrađuje svoju mapu, a test ne smije dirati stvarne podatke.
_mapa = tempfile.TemporaryDirectory()
for _v in ("HOME", "APPDATA", "XDG_DATA_HOME"):
    os.environ[_v] = _mapa.name
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pedagog import baza, staziranje  # noqa: E402
from pedagog.baza import Store  # noqa: E402

TABLICE = (  # redom kojim se smiju brisati (strani ključevi)
    "zadatak", "faza", "vrednovanje", "provedba", "plan", "istrazivacki_rad", "strucni_aktiv", "esej", "literatura",
)  # fmt: skip


class StaziranjeTest(unittest.TestCase):
    def setUp(self):
        self.db = Store.nova()
        self.addCleanup(self.db.close)
        self.faza = self.db.faze()[0]["id"]

    def ponovno_otvori(self):
        db = Store.iz_bajtova(self.db.to_bytes())
        self.addCleanup(db.close)
        return db

    def test_pocetni_plan(self):
        self.assertEqual([f["oznaka"] for f in self.db.faze()], ["I. faza", "II. faza", "III. faza", "IV. faza"])
        self.assertEqual([f["ukupno"] for f in self.db.faze()], [18, 18, 17, 13])
        self.assertEqual(
            [(f["datum_od"], f["datum_do"]) for f in self.db.faze()],
            [
                ("2026-12-04", "2027-03-03"),
                ("2027-03-04", "2027-06-03"),
                ("2027-06-04", "2027-11-03"),
                ("2027-11-04", "2027-12-03"),
            ],
        )
        grupe = list(dict.fromkeys(z["grupa"] for z in self.db.zadaci(self.faza)))
        self.assertEqual(grupe, ["Početni koraci", "Pripravnica"])

    def test_ponovno_otvaranje_ne_mijenja_plan(self):
        prvi, drugi, treci = self.db.zadaci(self.faza)[:3]
        self.db.delete_zadatak(prvi["id"])
        self.db.save_zadatak(self.faza, "Čć", "Žšđ ČĆŽŠĐ", "2027-01-10", drugi["id"])
        self.db.oznaci_zadatak(treci["id"], True)
        self.db.save_faza(self.faza, "Novi naziv", "2026-12-05", "2027-03-01")
        db = self.ponovno_otvori()
        self.assertEqual(db.faze(), self.db.faze())
        for f in db.faze():
            self.assertEqual(db.zadaci(f["id"]), self.db.zadaci(f["id"]))
        self.assertEqual(sum(f["ukupno"] for f in db.faze()), 65)  # obrisani se ne vraća

    def test_dnevnik_iz_prethodne_verzije(self):
        """Stara baza nema nijednu novu tablicu: dobiva ih, a svi postojeći podaci ostaju isti."""
        self.db.save_entry({"title": "Šetnja", "date": "2026-12-01", "time": "09:00", "notes": "čćžšđ"})
        izbrisan = self.db.save_entry({"title": "Stari unos", "date": "2026-12-01", "time": "10:00"})
        self.db.delete_entry(izbrisan)
        sid = self.db.save_skupina(1, "Pčelice", "jaslice")
        self.db.save_dijete({"ime": "Žana", "prezime": "Šimić", "skupina_id": sid, "napomene": "n"})
        self.db.save_contact({"name": "Đuro"})
        self.db.save_reminder({"title": "P", "date": "2026-12-20", "time": "08:00"})
        with self.db.conn:
            for t in TABLICE:
                self.db.conn.execute(f"DROP TABLE {t}")
        stare = [
            r[0]
            for r in self.db.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
            if r[0] not in TABLICE
        ]
        sadrzaj = lambda db: {t: [tuple(r) for r in db.conn.execute(f"SELECT * FROM {t}")] for t in stare}  # noqa: E731
        prije = sadrzaj(self.db)
        db = self.ponovno_otvori()
        self.assertEqual(sadrzaj(db), prije)
        self.assertEqual(sum(f["ukupno"] for f in db.faze()), 66)

    def test_kvacica(self):
        zid = self.db.zadaci(self.faza)[0]["id"]
        self.db.set_zavrseno(zid, "2026-12-01")  # nedovršen zadatak nema datum završetka
        self.assertIsNone(self.db.get_zadatak(zid)["zavrseno"])
        self.db.oznaci_zadatak(zid, True)
        self.assertEqual(self.db.get_zadatak(zid)["zavrseno"], date.today().isoformat())
        self.db.set_zavrseno(zid, "2026-12-01")
        self.assertEqual(self.db.get_zadatak(zid)["zavrseno"], "2026-12-01")
        self.assertEqual(self.db.faze()[0]["gotovih"], 1)
        self.db.oznaci_zadatak(zid, False)
        self.assertEqual((self.db.get_zadatak(zid)["gotovo"], self.db.get_zadatak(zid)["zavrseno"]), (0, None))

    def test_rokovi(self):
        danas = date(2027, 1, 15)
        z = [x["id"] for x in self.db.zadaci(self.faza)]
        for zid, dana in zip(z, (-1, 0, 14, 15, -5)):
            self.db.set_rok(zid, (danas + timedelta(days=dana)).isoformat())
        self.db.oznaci_zadatak(z[4], True)  # gotov zadatak se ne prijavljuje
        prosli, uskoro = self.db.rokovi(danas)
        self.assertEqual([x["id"] for x in prosli], [z[0]])
        self.assertEqual([x["id"] for x in uskoro], [z[1], z[2]])

    def test_vrijeme_izmjene(self):
        d = {"tema": "Igra", "datum": "2027-02-01", "planiranje": "čćžšđ\nČĆŽŠĐ ", "provedba": "", "vrednovanje": ""}
        aid = self.db.add_aktiv()
        with mock.patch.object(baza, "_now", return_value="2026-12-15 10:00"):
            self.db.save_aktiv(aid, d)
        with mock.patch.object(baza, "_now", return_value="2026-12-16 11:30"):
            self.db.save_aktiv(aid, dict(d, provedba="x"))
        a = self.db.aktivi()[0]
        self.assertEqual({k: a[k] for k in d}, dict(d, provedba="x"))
        self.assertEqual(
            (a["planiranje_izmjena"], a["provedba_izmjena"], a["vrednovanje_izmjena"]),
            ("2026-12-15 10:00", "2026-12-16 11:30", None),
        )
        self.assertEqual(staziranje.hr_vrijeme(a["provedba_izmjena"]), "16.12.2026. 11:30")

    def test_aktiv_u_kosu(self):
        unos = self.db.save_entry({"title": "U", "date": "2026-12-01", "time": "09:00"})
        self.db.delete_entry(unos)
        a, b = self.db.add_aktiv(), self.db.add_aktiv()
        self.db.delete_aktiv(a)
        self.db.delete_aktiv(b)
        self.assertEqual({(t["vrsta"], t["id"]) for t in self.db.trash()}, {("unos", unos), ("aktiv", a), ("aktiv", b)})
        self.db.restore_staz("aktiv", a)
        self.db.purge_staz("aktiv", a)  # aktivan se ne može trajno obrisati
        self.assertEqual([x["id"] for x in self.db.aktivi()], [a])
        self.db.conn.execute("UPDATE strucni_aktiv SET obrisano_u='2020-01-01 00:00' WHERE id=?", (b,))
        self.assertEqual(self.db.purge_old_trash(30), 1)
        self.assertEqual([t["vrsta"] for t in self.db.trash()], ["unos"])

    def test_plan_provedba_vrednovanje(self):
        with mock.patch.object(baza, "_now", return_value="2026-12-15 10:00"):
            a = self.db.save_plan("Čitanje", "Plan čćžšđ\n")
            b = self.db.save_plan("Igra", "")
            p1 = self.db.save_provedba(a, "druga", "2027-02-01")
            p2 = self.db.save_provedba(a, "prva", "2027-01-01")
            v = self.db.save_vrednovanje(p1, "ČĆŽŠĐ")
        stanja = {p["id"]: staziranje.stanje_plana(p["provedbi"], p["vrednovanja"]) for p in self.db.planovi()}
        self.assertEqual(stanja, {a: "2 provedbe, 1 vrednovanje", b: "0 provedbi, 0 vrednovanja"})
        plan = self.db.get_plan(a)
        self.assertEqual((plan["tekst"], plan["uneseno"]), ("Plan čćžšđ\n", "2026-12-15 10:00"))
        self.assertEqual([r["id"] for r in plan["provedbe"]], [p2, p1])  # po datumu provedbe
        self.assertIsNone(plan["provedbe"][0]["vrednovanje"])
        self.assertEqual(plan["provedbe"][1]["vrednovanje"]["tekst"], "ČĆŽŠĐ")
        with self.assertRaises(Exception):
            self.db.save_vrednovanje(p1, "drugo za istu provedbu")
        with self.assertRaises(Exception):
            self.db.save_provedba(999, "bez plana", "")
        self.db.save_provedba(a, "izmijenjena", "", p2)
        self.db.save_vrednovanje(p1, "novo", v)
        plan = self.ponovno_otvori().get_plan(a)
        self.assertEqual([(r["tekst"], r["datum"]) for r in plan["provedbe"]], [("druga", "2027-02-01"), ("izmijenjena", None)])
        self.assertEqual(plan["provedbe"][1]["uneseno"], "2026-12-15 10:00")  # izmjena ne mijenja vrijeme unosa

        self.db.delete_plan(a)
        self.assertEqual([p["id"] for p in self.db.planovi()], [b])
        self.assertEqual(self.db.trash()[0]["entry"]["title"], "Plan istraživačkog rada: Čitanje")
        self.db.restore_staz("plan", a)
        self.assertEqual(self.db.get_plan(a)["provedbe"], plan["provedbe"])
        self.db.delete_plan(a)
        self.db.empty_trash()
        for t in ("provedba", "vrednovanje"):
            self.assertEqual(self.db.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0], 0)

    def prva_verzija(self, **polja):
        """Baza s prvom verzijom tablice istrazivacki_rad (tri odvojena polja)."""
        with self.db.conn:
            for t in ("vrednovanje", "provedba", "plan", "istrazivacki_rad"):
                self.db.conn.execute(f"DROP TABLE {t}")
            stupci = ", ".join(f"{p} TEXT NOT NULL DEFAULT '', {p}_izmjena TEXT" for p in baza.TRI_POLJA)
            self.db.conn.execute(
                f"CREATE TABLE istrazivacki_rad (id INTEGER PRIMARY KEY, vrsta TEXT NOT NULL, tema TEXT NOT NULL, {stupci})"
            )
            d = {"id": 1, "vrsta": "prakticni", "tema": "", **polja}
            self.db.conn.execute(
                f"INSERT INTO istrazivacki_rad({','.join(d)}) VALUES ({','.join('?' * len(d))})", list(d.values())
            )
        db = Store.iz_bajtova(self.ponovno_otvori().to_bytes())  # dvaput: prijenos se ne smije ponoviti
        self.addCleanup(db.close)
        self.assertEqual(db.istrazivacki_rad(), {"id": 1, "vrsta": "prakticni", "tema": d["tema"]})
        return [db.get_plan(p["id"]) for p in db.planovi()]

    def test_prijenos_starog_istrazivackog_rada(self):
        (p,) = self.prva_verzija(
            tema="Igra", planiranje=" Plan č\n", planiranje_izmjena="2026-12-01 08:00", provedba="Prov ć", vrednovanje="Vred ž"
        )
        self.assertEqual((p["naslov"], p["tekst"], p["uneseno"]), ("Igra", " Plan č\n", "2026-12-01 08:00"))
        (r,) = p["provedbe"]
        self.assertEqual((r["tekst"], r["datum"], r["vrednovanje"]["tekst"]), ("Prov ć", None, "Vred ž"))

    def test_prijenos_samo_vrednovanja(self):
        (p,) = self.prva_verzija(vrednovanje="samo ovo")
        self.assertEqual((p["naslov"], p["provedbe"][0]["vrednovanje"]["tekst"]), ("Prvi plan", "samo ovo"))

    def test_prijenos_praznih_polja(self):
        self.assertEqual(self.prva_verzija(tema="Tema"), [])

    def test_stanje_plana(self):
        self.assertEqual(
            [staziranje.stanje_plana(*x) for x in ((1, 2), (5, 11), (12, 21), (22, 0))],
            [
                "1 provedba, 2 vrednovanja",
                "5 provedbi, 11 vrednovanja",
                "12 provedbi, 21 vrednovanje",
                "22 provedbe, 0 vrednovanja",
            ],
        )

    def test_postotak(self):
        self.assertEqual([staziranje.postotak(*x) for x in ((0, 0), (199, 200), (200, 200))], [0, 99, 100])


if __name__ == "__main__":
    unittest.main()
