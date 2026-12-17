"""Provjera vrtića i skupine u unosu te uloga stručnog tima.  Pokretanje:  python -m unittest discover testovi"""

import os
import sys
import tempfile
import tkinter as tk
import unittest
from datetime import date
from unittest import mock

# Prije uvoza modula: aplikacija pri učitavanju izrađuje svoju mapu, a test ne smije dirati stvarne podatke.
_mapa = tempfile.TemporaryDirectory()
for _v in ("HOME", "APPDATA", "XDG_DATA_HOME"):
    os.environ[_v] = _mapa.name
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pedagog import stil, unos, vrtic  # noqa: E402
from pedagog.baza import ULOGE_TIMA, Store  # noqa: E402
from pedagog.izvjestaji import entry_meta, status_text  # noqa: E402
from pedagog.unos import UnosMixin, vrtic_i_skupina  # noqa: E402


def svi(w):
    for c in w.winfo_children():
        yield c
        yield from svi(c)


class BazaTest(unittest.TestCase):
    def setUp(self):
        self.db = Store.nova()
        self.addCleanup(self.db.close)

    def test_skupina_prema_imenu(self):
        djeca = [
            ("Ana Čačić", "Rakovac", "Pčelice"),
            ("Iva Horvat", "Turanj", "Leptirići"),
            ("Luka Babić", "Rakovac", "Pčelice"),
            ("Luka Babić", "Turanj", "Leptirići"),
        ]
        for osobe in ("Ana Čačić", "cacic ana", "Marija Čačić, Ana Čačić, "):
            self.assertEqual(vrtic_i_skupina(osobe, djeca), ("Rakovac", "Pčelice", ""))
        self.assertEqual(vrtic_i_skupina("Ana Čačić, Iva Horvat", djeca)[:2], ("Rakovac, Turanj", "Pčelice, Leptirići"))
        self.assertEqual(vrtic_i_skupina("", djeca), ("", "", ""))
        for osobe in ("Luka Babić", "Nepoznat Netko"):  # dvoje istog imena, odnosno nijedno
            v, s, poruka = vrtic_i_skupina(osobe, djeca)
            self.assertEqual((v, s), ("", ""))
            self.assertTrue(poruka)

    def test_stara_baza(self):
        c = self.db.conn
        eid = self.db.save_entry({"title": "U", "date": "2026-12-01", "time": "09:00", "grade": "7", "section": "2"})
        c.executescript("""
            ALTER TABLE unos DROP COLUMN vrtic;
            ALTER TABLE unos DROP COLUMN skupina;
            DELETE FROM status WHERE naziv='Đak';
            ALTER TABLE status DROP COLUMN skolski;
            DROP TABLE clan_strucnog_tima;
            CREATE TABLE clan_strucnog_tima (
                id INTEGER PRIMARY KEY, ime TEXT NOT NULL, prezime TEXT NOT NULL,
                uloga TEXT NOT NULL CHECK (uloga IN ('mentorica','ravnateljica','zdravstveni_djelatnik')),
                aktivan INTEGER NOT NULL DEFAULT 1 CHECK (aktivan IN (0,1)));
            INSERT INTO clan_strucnog_tima VALUES (5,'Žana','Šimić','ravnateljica',0);
        """)
        db = Store.iz_bajtova(self.db.to_bytes())
        self.addCleanup(db.close)
        self.assertEqual([tuple(m.values()) for m in db.strucni_tim()], [(5, "Žana", "Šimić", "ravnateljica", 0)])
        self.assertEqual(status_text(db.get_entry(eid)), "(7-2)")
        self.assertEqual(db.skolski_statusi(), {"Đak"})
        self.assertTrue(db.statuses()["Đak"])
        db.save_clan_tima("Ivo", "Ivić", "domar_vozac")
        db.save_clan_tima("Eva", "Ević", "Logopedinja")
        opet = Store.iz_bajtova(db.to_bytes())
        self.addCleanup(opet.close)
        self.assertEqual(opet._tablice().count("clan_strucnog_tima"), 1)
        self.assertNotIn("clan_strucnog_tima_staro", opet._tablice())
        self.assertEqual(opet.uloge_tima(), {**ULOGE_TIMA, "Logopedinja": "Logopedinja"})
        self.assertEqual(opet.tabela("Stručni tim", {"uloga": "Logopedinja"})[0], [["Ević Eva", "Logopedinja"]])
        self.assertIn(["Ivić Ivo", "Domar - vozač"], opet.tabela("Stručni tim")[0])


class ProzorTest(unittest.TestCase):
    def setUp(self):
        class App(UnosMixin, tk.Tk):
            def popup(self, naslov):
                self.zadnji = tk.Toplevel(self)
                return self.zadnji

            def btn(self, parent, text, cmd, color=None, side="left"):
                b = tk.Button(parent, text=text, command=cmd)
                b.pack(side=side)

            def save(self):
                pass

            refresh = save

        try:
            self.app = App()
        except tk.TclError as exc:
            self.skipTest(f"nema zaslona: {exc}")
        self.addCleanup(self.app.destroy)
        self.app.withdraw()
        self.app.cur = date(2026, 12, 17)
        self.db = self.app.db = Store.nova()
        self.addCleanup(self.db.close)
        for modul in (unos, vrtic):
            z = mock.patch.object(modul, "messagebox")
            z.start()
            self.addCleanup(z.stop)
        self.sid = self.db.save_skupina(1, "Pčelice", "vrtic")
        self.did = self.db.save_dijete({"ime": "Ana", "prezime": "Čačić", "skupina_id": self.sid})

    def otvori(self, eid=None):
        self.app.entry_dialog(eid)
        w = self.app.zadnji
        polja = [x for x in svi(w) if type(x) is tk.Entry]
        # redom izrade: naziv, osobe, datum, vrijeme, vrtić, skupina, razred, odjeljenje
        return w, dict(zip(("naziv", "osobe", "datum", "vrijeme", "vrtic", "skupina", "razred", "odj"), polja))

    def upisi(self, polje, tekst):
        polje.delete(0, "end")
        polje.insert(0, tekst)

    def status(self, w, naziv):
        cb = next(x for x in svi(w) if x.winfo_class() == "TCombobox" and "(nema)" in x.cget("values"))
        cb.set(naziv)
        cb.event_generate("<<ComboboxSelected>>")
        w.update()

    def klik(self, w, tekst):
        next(x for x in svi(w) if x.winfo_class() == "Button" and x.cget("text") == tekst).invoke()

    def test_unos(self):
        w, p = self.otvori()
        self.upisi(p["naziv"], "Razgovor")
        self.assertFalse(p["vrtic"].master.winfo_manager())
        self.upisi(p["osobe"], "Ana Čačić")
        self.status(w, "Dijete")
        self.assertTrue(p["vrtic"].master.winfo_manager())
        self.assertEqual((p["vrtic"].get(), p["skupina"].get()), ("Rakovac", "Pčelice"))
        self.klik(w, "Gotovo")
        e = self.db.entries()[0]
        self.assertEqual(status_text(e), "Dijete (Rakovac – Pčelice)")
        self.assertIn("Vrtić: Rakovac · Skupina: Pčelice", entry_meta(e))

        # dijete prijeđe u drugu skupinu: stari unos zadržava staru
        druga = self.db.save_skupina(2, "Leptirići", "vrtic")
        self.db.save_dijete({"ime": "Ana", "prezime": "Čačić", "skupina_id": druga}, self.did)
        w, p = self.otvori(e["id"])
        self.assertEqual(p["skupina"].get(), "Pčelice")
        self.klik(w, "Gotovo")
        self.assertEqual(self.db.entries()[0], e)

        w, p = self.otvori(e["id"])
        self.status(w, "Roditelj")
        self.klik(w, "Gotovo")
        self.assertEqual(status_text(self.db.entries()[0]), "Roditelj")

    def test_rucni_upis_i_stari_razred(self):
        eid = self.db.save_entry(
            {"title": "U", "date": "2026-12-01", "time": "09:00", "status": "Dijete", "grade": "7", "section": "2"}
        )
        w, p = self.otvori(eid)
        self.upisi(p["vrtic"], "Švarča")
        self.upisi(p["osobe"], "Netko Nepoznat")
        self.assertEqual(p["vrtic"].get(), "Švarča")
        self.klik(w, "Gotovo")
        e = self.db.get_entry(eid)
        self.assertEqual((e["kindergarten"], e["grade"], e["section"]), ("Švarča", "7", "2"))

    def test_dak(self):
        w, p = self.otvori()
        self.upisi(p["naziv"], "Razgovor")
        self.upisi(p["osobe"], "Ana Čačić")
        self.status(w, "Dijete")
        self.assertFalse(p["razred"].master.winfo_manager())
        self.status(w, "Đak")
        self.assertFalse(p["vrtic"].master.winfo_manager())
        self.assertTrue(p["razred"].master.winfo_manager())
        self.upisi(p["razred"], "7")
        self.upisi(p["odj"], "2")
        self.klik(w, "Gotovo")
        e = self.db.entries()[0]
        self.assertEqual((status_text(e), e["kindergarten"], e["group"]), ("Đak (7-2)", "", ""))

        w, p = self.otvori(e["id"])
        self.assertEqual((p["razred"].get(), p["odj"].get()), ("7", "2"))
        self.status(w, "Dijete")
        self.klik(w, "Gotovo")
        e = self.db.entries()[0]
        self.assertEqual((status_text(e), e["grade"]), ("Dijete (Rakovac – Pčelice)", ""))

    def test_novi_skolski_status(self):
        self.app.status_dialog(lambda naziv: None)
        w = self.app.zadnji
        next(x for x in svi(w) if type(x) is tk.Entry).insert(0, "Srednjoškolac")
        next(x for x in svi(w) if x.winfo_class() == "Radiobutton" and "razred" in x.cget("text")).invoke()
        self.klik(w, "Dodaj status")
        self.assertEqual(self.db.skolski_statusi(), {"Đak", "Srednjoškolac"})

    def test_linija_za_pisanje_se_vidi(self):
        """I kad sustav ima tamni izgled, kursor i slova moraju se razlikovati od pozadine polja."""
        stil.polja_za_unos(self.app)
        w, _p = self.otvori()
        polja = [x for x in svi(w) if type(x) in (tk.Entry, tk.Text)]
        self.assertGreater(len(polja), 6)
        for x in polja:
            pozadina = sum(x.winfo_rgb(x.cget("background")))
            for boja in ("insertbackground", "foreground"):
                self.assertGreater(pozadina - sum(x.winfo_rgb(x.cget(boja))), 65535)
            self.assertEqual(int(x.cget("insertwidth")), 2)

    def test_napomene_djeteta(self):
        tekst = "Prvi red čćžšđ\n" * 30
        did = self.db.uvezi_djecu(
            [{"ime": "Iva", "prezime": "Horvat", "skupina_id": self.sid, "napomene": tekst}]
        )[0]
        prozor = vrtic.VrticWindow(self.app)
        prozor.show_group(1, self.sid)
        prozor.kid_dialog(did)
        d = [x for x in prozor.winfo_children() if isinstance(x, tk.Toplevel)][-1]
        d.update()
        polje = next(x for x in svi(d) if x.winfo_class() == "Text")
        self.assertEqual(polje.get("1.0", "end-1c"), tekst)
        self.assertGreater(polje.winfo_height(), d.winfo_height() // 2)
        polje.insert("1.0", "Novo. ")
        self.klik(d, "Spremi")
        self.assertEqual(self.db.get_dijete(did)["napomene"], "Novo. " + tekst)

    def dodaj_clana(self, prozor, uloga):
        prozor.team_dialog()
        d = [x for x in prozor.winfo_children() if isinstance(x, tk.Toplevel)][-1]
        ime, prezime, cb = [x for x in svi(d) if x.winfo_class() in ("TEntry", "TCombobox")]
        ime.insert(0, "Ivo")
        prezime.insert(0, "Ivić")
        ponudjeno = cb.cget("values")
        cb.delete(0, "end")
        cb.insert(0, uloga)
        self.klik(d, "Spremi")
        return ponudjeno

    def test_nova_uloga(self):
        prozor = vrtic.VrticWindow(self.app)
        ponudjeno = self.dodaj_clana(prozor, "  Logopedinja ")
        for naziv in ("Računovodstvo", "Tajnik", "Domar - vozač", "Stručni referent za zaštitu na radu"):
            self.assertIn(naziv, ponudjeno)
        self.assertIn("Logopedinja", self.dodaj_clana(prozor, "racunovodstvo"))
        self.assertEqual(sorted(m["uloga"] for m in self.db.strucni_tim()), ["Logopedinja", "racunovodstvo"])
        prikaz = [prozor.team_tree.item(i, "values")[1] for i in prozor.team_tree.get_children()]
        self.assertEqual(sorted(prikaz), ["Logopedinja", "Računovodstvo"])


if __name__ == "__main__":
    unittest.main()
