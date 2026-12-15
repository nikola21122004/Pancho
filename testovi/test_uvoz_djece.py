"""Provjera uvoza djece iz Excela.  Pokretanje iz mape projekta:  python -m unittest discover testovi"""

import os
import sys
import tempfile
import unicodedata
import unittest
from datetime import date, datetime

# Prije uvoza modula: aplikacija pri učitavanju izrađuje svoju mapu, a test ne smije dirati stvarne podatke.
_mapa = tempfile.TemporaryDirectory()
for _v in ("HOME", "APPDATA", "XDG_DATA_HOME"):
    os.environ[_v] = _mapa.name
OVDJE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(OVDJE))

from openpyxl import Workbook  # noqa: E402

from pedagog import uvoz_djece as u  # noqa: E402
from pedagog.baza import Store  # noqa: E402

PRIMJER = os.path.join(OVDJE, "popis_djece.xlsx")


class UvozTest(unittest.TestCase):
    def setUp(self):
        self.db = Store.nova()
        self.addCleanup(self.db.close)
        objekt = self.db.objekti()[0]["id"]
        self.skupina = self.db.save_skupina(objekt, "Pčelice", "jaslice")
        self.druga = self.db.save_skupina(objekt, "Žabice", "vrtic")

    def datoteka(self, redci, prije=0, zaglavlje=("RB", "IME I PREZIME", "DATUM ROĐENJA", "NAPOMENE")):
        wb = Workbook()
        for _ in range(prije):
            wb.active.append(["Dječji vrtić"])
        for r in (zaglavlje, *redci):
            wb.active.append(r)
        putanja = os.path.join(_mapa.name, self.id() + ".xlsx")
        wb.save(putanja)
        return putanja

    def uvezi(self, putanja, skupina=None):
        skupina = skupina or self.skupina
        djeca = u.procitaj_excel(putanja).djeca
        u.ocijeni(djeca, self.db.djeca(skupina))
        self.db.uvezi_djecu([u.za_bazu(d, skupina) for d in djeca if u.ukljuceno(d)])
        return djeca

    def test_primjer(self):
        self.uvezi(PRIMJER)
        dobiveno = {(d["prezime"], d["ime"], d["datum_rodjenja"], d["napomene"]) for d in self.db.djeca(self.skupina)}
        self.assertEqual(
            dobiveno,
            {
                ("Čačić", "Đurđa", "2024-03-01", "2023./2024."),
                ("Šimunić", "Žana", "2023-11-15", "2023./2024., od Bublić/Čačković"),
                ("Žgombić", "Luka", "2023-06-07", "PP (Distoni), 2023./2024., od Bublić/Čačković"),
                ("Đurić", "Ćiril Ivan", "2024-02-29", ""),
                ("Horvat", "Kovač Nika", "2023-12-24", "2023./2024."),
            },
        )
        self.assertEqual(self.db.djeca(self.druga), [])

    def test_ponovni_uvoz_ne_stvara_duplikate(self):
        self.uvezi(PRIMJER)
        djeca = self.uvezi(PRIMJER)
        self.assertEqual({d["stanje"] for d in djeca}, {u.DUPLIKAT})
        self.assertEqual(len(self.db.djeca(self.skupina)), 5)
        self.uvezi(PRIMJER, self.druga)  # duplikat se gleda samo unutar iste skupine
        self.assertEqual(len(self.db.djeca(self.druga)), 5)

    def test_duplikat_i_nakon_ispravka_dvostrukog_prezimena(self):
        djeca = u.procitaj_excel(PRIMJER).djeca
        nika = next(d for d in djeca if d["prezime"] == "Horvat")
        nika.update(prezime="Horvat Kovač", ime="Nika")
        self.db.uvezi_djecu([u.za_bazu(d, self.skupina) for d in djeca])
        self.assertEqual({d["stanje"] for d in self.uvezi(PRIMJER)}, {u.DUPLIKAT})

    def test_isto_kao_rucni_unos(self):
        # ono što prozor „Novo dijete“ šalje kad se ostale kontrole ne diraju
        self.db.save_dijete(
            {
                "ime": "Đurđa",
                "prezime": "Čačić",
                "datum_rodjenja": "2024-03-01",
                "skupina_id": self.druga,
                "ima_rjesenje": False,
                "roditelji_rastavljeni": False,
                "skrbnistvo": "oba_roditelja",
                "napomene": "2023./2024.",
            },
            skrbnik={"ime": "", "prezime": "", "telefon": "", "email": "", "srodstvo": "majka"},
        )
        self.uvezi(PRIMJER)
        rucno = self.db.djeca(self.druga)[0]
        uvezeno = next(d for d in self.db.djeca(self.skupina) if d["prezime"] == "Čačić")
        for d in (rucno, uvezeno):
            del d["id"], d["skupina_id"]
        self.assertEqual(rucno, uvezeno)

    def test_sifrirano_spremanje_i_ponovno_otvaranje(self):
        from cryptography.fernet import Fernet

        self.uvezi(PRIMJER)
        kljuc, putanja = Fernet(Fernet.generate_key()), os.path.join(_mapa.name, "proba.pedb")
        self.db.save(kljuc, putanja)
        otvoreno = Store.otvori(kljuc, putanja)
        self.addCleanup(otvoreno.close)
        self.assertEqual(otvoreno.djeca(self.skupina), self.db.djeca(self.skupina))

    def test_greska_ponistava_cijeli_uvoz(self):
        dobro = {"ime": "Ana", "prezime": "Horvat", "datum_rodjenja": "", "skupina_id": self.skupina}
        for lose in (dict(dobro, ime=" "), dict(dobro, datum_rodjenja="31.02.2024"), dict(dobro, skupina_id=999)):
            with self.assertRaises(Exception):
                self.db.uvezi_djecu([dobro, lose])
            self.assertEqual(self.db.djeca(self.skupina), [])

    def test_datumi(self):
        for v in ("01.03.2024.", "01.03.2024", "1. 3. 2024.", "2024-03-01", datetime(2024, 3, 1), date(2024, 3, 1)):
            self.assertEqual(u.procitaj_datum(v), "2024-03-01", v)
        self.assertEqual(u.procitaj_datum(None), "")
        for v in ("31.02.2024.", "01.03.24.", "2024.", "ožujak", 45352):
            with self.assertRaises(ValueError, msg=v):
                u.procitaj_datum(v)

    def test_zaglavlje_i_stupci(self):
        # drugi redoslijed, velika/mala slova, razmaci, kvačice zapisane odvojeno (Mac), Excel datum, prazan redak
        nfd = unicodedata.normalize("NFD", "Čulić  Žana")
        p = self.datoteka(
            [["a ", datetime(2024, 3, 1), nfd], [], [None, "x", "Horvat Ana"], [7, None, None]],
            prije=3,
            zaglavlje=("Napomene", "datum  rođenja ", " Ime i  Prezime"),
        )
        a, b, c = u.procitaj_excel(p).djeca
        self.assertEqual(
            (a["redak"], a["prezime"], a["ime"], a["datum"], a["napomene"]), (5, "Čulić", "Žana", "01.03.2024.", "a ")
        )
        self.assertEqual((b["redak"], b["datum"]), (7, "x"))
        self.assertEqual((c["prezime"], c["napomene"]), ("", "7"))

    def test_stanja_redaka(self):
        p = self.datoteka(
            [
                [1, "Horvat Ana", "01.03.2024.", None],
                [2, "HORVAT ana", "1.3.2024", None],
                [3, "Horvat", "01.03.2024.", None],
                [4, "Babić Ivo", "31.02.2024.", None],
                [5, "Babić Ema", None, None],
                [6, None, None, None],
            ]
        )
        djeca = u.procitaj_excel(p).djeca
        u.ocijeni(djeca, [])
        self.assertEqual([d["stanje"] for d in djeca], [u.U_REDU, u.DVAPUT, u.BEZ_IMENA, u.LOS_DATUM, u.BEZ_DATUMA])
        self.assertEqual([u.ukljuceno(d) for d in djeca], [True, False, False, True, True])

    def test_neispravne_datoteke(self):
        with self.assertRaisesRegex(ValueError, "IME I PREZIME"):
            u.procitaj_excel(self.datoteka([], zaglavlje=("A", "B")))
        putanja = os.path.join(_mapa.name, "nije.xlsx")
        with open(putanja, "w") as f:
            f.write("nije Excel")
        with self.assertRaisesRegex(ValueError, "nije moguće pročitati"):
            u.procitaj_excel(putanja)

    def test_stara_baza_dobiva_napomene(self):
        did = self.db.save_dijete({"ime": "Ana", "prezime": "Horvat", "skupina_id": self.skupina})
        self.db.conn.execute("ALTER TABLE dijete DROP COLUMN napomene")
        prije = dict(self.db.conn.execute("SELECT * FROM dijete").fetchone())
        nova = Store.iz_bajtova(self.db.to_bytes())
        self.addCleanup(nova.close)
        self.assertEqual(nova.get_dijete(did), {**prije, "napomene": ""})
        ponovno = Store.iz_bajtova(nova.to_bytes())  # drugo otvaranje ne radi ništa
        self.addCleanup(ponovno.close)
        self.assertEqual(ponovno.get_dijete(did), nova.get_dijete(did))


if __name__ == "__main__":
    unittest.main()
