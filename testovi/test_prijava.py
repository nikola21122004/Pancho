"""Provjera prijave: vraćanje sigurnosne datoteke iz kopije i sam prozor za prijavu.
Pokretanje iz mape projekta:  python -m unittest discover testovi"""

import json
import os
import sys
import tempfile
import tkinter as tk
import unittest
from unittest import mock

# Prije uvoza modula: aplikacija pri učitavanju izrađuje svoju mapu, a test ne smije dirati stvarne podatke.
_mapa = tempfile.TemporaryDirectory()
for _v in ("HOME", "APPDATA", "XDG_DATA_HOME"):
    os.environ[_v] = _mapa.name
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cryptography.fernet import Fernet  # noqa: E402

from pedagog import sigurnost as s  # noqa: E402

LOZINKA = "Čokolada123"


class Osnova(unittest.TestCase):
    def setUp(self):
        mapa = tempfile.TemporaryDirectory()
        self.addCleanup(mapa.cleanup)
        self.mapa = mapa.name
        self.datoteka = os.path.join(self.mapa, "sigurnost.json")
        self.baza, self.kopije = os.path.join(self.mapa, "baza.pedb"), os.path.join(self.mapa, "AutoBackup")
        self.poruke = mock.Mock()
        for ime, v in (
            ("SECURITY_FILE", self.datoteka),
            ("DB_FILE", self.baza),
            ("AUTO_BACKUP_DIR", self.kopije),
            ("messagebox", self.poruke),
        ):
            z = mock.patch.object(s, ime, v)
            z.start()
            self.addCleanup(z.stop)
        self.kljuc = Fernet.generate_key()
        self.racun = {"version": 2, "username": "Ana", **s._wrap_for_password(self.kljuc, LOZINKA)}

    def upisi(self, putanja, sadrzaj):
        os.makedirs(os.path.dirname(putanja), exist_ok=True)
        with open(putanja, "w", encoding="utf-8") as f:
            f.write(sadrzaj if isinstance(sadrzaj, str) else json.dumps(sadrzaj))

    def kopija(self, vrijeme, sadrzaj):
        self.upisi(os.path.join(self.kopije, vrijeme + "_sigurnost.json"), sadrzaj)


class SigurnosnaDatotekaTest(Osnova):
    def test_prvo_pokretanje_i_ispravna_datoteka(self):
        self.assertFalse(s.osiguraj_sigurnosnu_datoteku())
        self.upisi(self.datoteka, self.racun)
        self.kopija("20260101_000000", dict(self.racun, username="Staro"))
        self.assertFalse(s.osiguraj_sigurnosnu_datoteku())
        self.assertEqual(s._read_security(), self.racun)

    def test_vraca_najnoviju_ispravnu_kopiju(self):
        self.kopija("20260101_000000", dict(self.racun, username="Staro"))
        self.kopija("20260201_000000", self.racun)
        self.kopija("20260301_000000", "{")
        for losa in (None, "", "{", "[]", {"username": "Ana"}):
            with self.subTest(losa=losa):
                self.upisi(self.baza, "x")
                if losa is None:
                    self.assertFalse(os.path.exists(self.datoteka))
                else:
                    self.upisi(self.datoteka, losa)
                self.assertTrue(s.osiguraj_sigurnosnu_datoteku())
                self.assertEqual(s._read_security(), self.racun)
        self.assertTrue([x for x in os.listdir(self.mapa) if ".osteceno_" in x])

    def test_bez_kopije_se_ne_nudi_novi_racun(self):
        self.upisi(self.baza, "x")
        with self.assertRaisesRegex(RuntimeError, "nedostaje"):
            s.osiguraj_sigurnosnu_datoteku()
        self.upisi(self.datoteka, "{")
        with self.assertRaisesRegex(RuntimeError, "oštećena"):
            s.osiguraj_sigurnosnu_datoteku()
        with open(self.datoteka, encoding="utf-8") as f:
            self.assertEqual(f.read(), "{")

    def test_kljuc_za_oporavak_s_krivo_prepisanim_znakovima(self):
        self.assertEqual(s._clean_recovery_key("abco-b234"), s._clean_recovery_key(" ABC0 8234 "))


class ProzorTest(Osnova):
    def setUp(self):
        super().setUp()
        try:
            self.root = tk.Tk()
        except tk.TclError:
            self.skipTest("nema zaslona")
        self.root.withdraw()
        self.addCleanup(self.root.destroy)

    def prijava(self, koraci):
        """Otvara pravi prozor; `koraci(polja, gumbi)` glumi korisnicu."""

        def cekaj(_roditelj, w):
            koraci(
                [c for c in w.winfo_children() if type(c) is tk.Entry],
                {c["text"]: c for c in w.winfo_children() if isinstance(c, (tk.Button, tk.Checkbutton))},
            )
            if w.winfo_exists():
                w.destroy()

        with mock.patch.object(tk.Misc, "wait_window", cekaj):
            return s.setup_or_login(self.root)

    def test_prijava_s_upisanim_imenom(self):
        self.upisi(self.datoteka, self.racun)

        def koraci(polja, gumbi):
            self.assertEqual(polja[0].get(), "Ana")
            polja[0].delete(0, "end")
            polja[0].insert(0, " ana ")
            polja[1].insert(0, LOZINKA)
            self.assertEqual(polja[1]["show"], "•")
            gumbi["Prikaži lozinku"].invoke()
            self.assertEqual(polja[1]["show"], "")
            gumbi["Prijava"].invoke()

        _, ime, kljuc = self.prijava(koraci)
        self.assertEqual((ime, kljuc), ("Ana", self.kljuc))
        self.poruke.showerror.assert_not_called()

    def test_pogresna_lozinka_i_blokada(self):
        self.upisi(self.datoteka, self.racun)

        def koraci(polja, gumbi):
            polja[1].insert(0, "kriva")
            for _ in range(5):
                gumbi["Prijava"].invoke()
            polja[1].delete(0, "end")
            polja[1].insert(0, LOZINKA)
            gumbi["Prijava"].invoke()

        self.assertEqual(self.prijava(koraci), (None, None, None))
        tekstovi = [p.args[1] for p in self.poruke.showerror.call_args_list]
        self.assertIn("blokade: 4", tekstovi[0])
        self.assertIn("blokirana", tekstovi[4])
        self.poruke.showwarning.assert_called_once()

    def test_novi_racun_pa_prijava(self):
        def izrada(polja, gumbi):
            polja[1].insert(0, LOZINKA)
            polja[2].insert(0, LOZINKA)
            gumbi["Prikaži lozinku"].invoke()
            self.assertEqual((polja[1]["show"], polja[2]["show"]), ("", ""))
            gumbi["Izradi račun"].invoke()

        def prijava(polja, gumbi):
            polja[1].insert(0, LOZINKA)
            gumbi["Prijava"].invoke()

        with mock.patch.object(s, "show_recovery_key_dialog") as prikaz:
            prvi = self.prijava(izrada)
        self.assertEqual(s.unwrap_with_recovery(s._read_security(), prikaz.call_args.args[1]), prvi[2])
        self.assertEqual(self.prijava(prijava)[2], prvi[2])


if __name__ == "__main__":
    unittest.main()
