"""Provjera oglednih eseja: baza, oblikovanje i izvoz.  Pokretanje:  python -m unittest discover testovi"""

import os
import sys
import tempfile
import tkinter as tk
import unittest
import zipfile
from unittest import mock
from xml.dom import minidom

# Prije uvoza modula: aplikacija pri učitavanju izrađuje svoju mapu, a test ne smije dirati stvarne podatke.
_mapa = tempfile.TemporaryDirectory()
for _v in ("HOME", "APPDATA", "XDG_DATA_HOME"):
    os.environ[_v] = _mapa.name
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pedagog import esej, staziranje  # noqa: E402
from pedagog.baza import Store  # noqa: E402

TEKST = "Uvod čćžšđ\nObičan <tekst> & podebljano\n\n\tKraj"
OBLIK = [[0, 10, "h"], [19, 24, "i"], [28, 38, "bu18"]]


class BazaTest(unittest.TestCase):
    def test_stari_esej(self):
        for tema, ocekivano in (("Igra", [("Igra", "tekst č", [], "2026-12-01 08:00")]), ("", [])):
            db = Store.nova()
            self.addCleanup(db.close)
            db.conn.executescript("""DROP TABLE esej;
                CREATE TABLE esej (id INTEGER PRIMARY KEY CHECK (id = 1), tema TEXT NOT NULL DEFAULT '',
                                   tekst TEXT NOT NULL DEFAULT '', izmjena TEXT);""")
            red = (tema, "tekst č", "2026-12-01 08:00") if tema else ("", "", None)
            db.conn.execute("INSERT INTO esej VALUES (1,?,?,?)", red)
            db = Store.iz_bajtova(db.to_bytes())
            self.addCleanup(db.close)
            self.assertEqual([(e["tema"], e["tekst"], e["oblik"], e["izmjena"]) for e in db.eseji()], ocekivano)
            db.save_esej(db.add_esej(), "Drugi", TEKST, OBLIK)
            opet = Store.iz_bajtova(db.to_bytes())
            self.addCleanup(opet.close)
            self.assertEqual(opet.eseji(), db.eseji())
            self.assertEqual(opet.eseji()[-1]["oblik"], OBLIK)

    def test_kos(self):
        db = Store.nova()
        self.addCleanup(db.close)
        a, b = db.add_esej(), db.add_esej()
        db.save_esej(a, "Igra", "x")
        db.delete_esej(a)
        self.assertEqual([e["id"] for e in db.eseji()], [b])
        self.assertEqual(db.trash()[0]["entry"]["title"], "Ogledni esej: Igra")
        db.restore_staz("esej", a)
        self.assertEqual([e["id"] for e in db.eseji()], [a, b])


class IzvozTest(unittest.TestCase):
    def setUp(self):
        mapa = tempfile.TemporaryDirectory()
        self.addCleanup(mapa.cleanup)
        self.put = os.path.join(mapa.name, "esej")

    def test_odlomci(self):
        self.assertEqual(
            esej.odlomci(TEKST, OBLIK),
            [
                [("Uvod čćžšđ", "h")],
                [("Običan <", ""), ("tekst", "i"), ("> & ", ""), ("podebljano", "bu18")],
                [],
                [("\tKraj", "")],
            ],
        )

    def test_word(self):
        from pedagog.zakoni import extract_text  # isti čitač kao za zakone

        esej.u_word(self.put + ".docx", "Tema & č\x0b", TEKST, OBLIK)
        with zipfile.ZipFile(self.put + ".docx") as z:
            for ime in z.namelist():
                minidom.parseString(z.read(ime))
            xml = z.read("word/document.xml").decode("utf-8")
        self.assertIn('<w:pStyle w:val="Heading1"/>', xml)
        self.assertIn('<w:b/><w:sz w:val="36"/><w:u w:val="single"/>', xml)
        self.assertIn("podebljano", extract_text(self.put + ".docx"))

    def test_pdf(self):
        try:
            import reportlab  # noqa: F401
        except ImportError:
            self.skipTest("nema paketa reportlab")
        try:
            esej.u_pdf(self.put + ".pdf", "Tema & č", TEKST + "\n" + "riječ " * 3000, OBLIK)
        except RuntimeError as exc:
            self.skipTest(str(exc))
        with open(self.put + ".pdf", "rb") as f:
            self.assertTrue(f.read().startswith(b"%PDF"))


class App(tk.Tk):
    locked = False

    def btn(self, parent, text, cmd, color=None, side="left"):
        b = tk.Button(parent, text=text, command=cmd)
        if side:
            b.pack(side=side)
        return b

    def save(self):
        pass

    def log_activity(self, radnja):
        raise AssertionError(radnja)

    def refresh_trash_window(self):
        pass


class PoljeTest(unittest.TestCase):
    def setUp(self):
        try:
            self.app = App()
        except tk.TclError as exc:
            self.skipTest(f"nema zaslona: {exc}")
        self.addCleanup(self.app.destroy)
        self.app.withdraw()

    def polje(self, tekst="", oblik=()):
        p = esej.OblikovanoPolje(self.app)
        p.pack()
        p.postavi(tekst, oblik)
        return p

    def tipkaj(self, p, tekst):
        p.tk.call("tk::TextInsert", p._w, tekst)  # isto što radi tipkovnica

    def test_ucitavanje(self):
        self.assertEqual(self.polje(TEKST, OBLIK).uzmi(), (TEKST, OBLIK))
        s_emojijem = ("a😀b", [[2, 3, "b"]])
        self.assertEqual(self.polje(*s_emojijem).uzmi(), s_emojijem)

    def test_pisanje_stilom(self):
        p = self.polje()
        self.tipkaj(p, "a")
        p.prebaci("b")
        self.tipkaj(p, "b")
        self.tipkaj(p, "c")
        p.prebaci("b")
        self.tipkaj(p, "d")
        self.assertEqual(p.uzmi(), ("abcd", [[1, 3, "b"]]))
        p.mark_set("insert", "1.2")  # usred podebljanog
        self.tipkaj(p, "X")
        self.assertEqual(p.uzmi(), ("abXcd", [[1, 4, "b"]]))

    def test_oznaceni_tekst(self):
        p = self.polje("jedan dva tri", [[0, 5, "i"]])
        p.tag_add("sel", "1.3", "1.9")
        p.prebaci("b")  # djelomično: prvo podeblja sve
        self.assertEqual(p.uzmi()[1], [[0, 3, "i"], [3, 5, "bi"], [5, 9, "b"]])
        self.assertTrue(p.ima("b"))
        p.velicina(18)
        p.prebaci("b")
        self.assertEqual(p.uzmi()[1], [[0, 3, "i"], [3, 5, "i18"], [5, 9, "18"]])
        p.velicina(12)  # zadana veličina se ne zapisuje
        self.assertEqual(p.uzmi()[1], [[0, 5, "i"]])
        p.tag_add("sel", "1.0", "end")
        p.ocisti()
        self.assertEqual(p.uzmi(), ("jedan dva tri", []))

    def test_podnaslov(self):
        p = self.polje("Uvod\ntekst")
        p.mark_set("insert", "1.2")
        p.prebaci("h")
        self.assertEqual(p.uzmi()[1], [[0, 4, "h"]])
        p.mark_set("insert", "1.end")
        self.tipkaj(p, "\n")
        self.tipkaj(p, "novo")
        tekst, oblik = p.uzmi()
        self.assertEqual(tekst, "Uvod\nnovo\ntekst")
        self.assertEqual([x[2] for x in esej.odlomci(tekst, oblik)[1] if len(x) > 2], [])
        self.assertEqual(esej.odlomci(tekst, oblik)[1], [("novo", "")])

    def test_ponistavanje(self):
        p = self.polje("abc")
        p.tag_add("sel", "1.0", "1.2")
        p.prebaci("b")
        p.delete("1.0", "end")
        p.event_generate("<<Undo>>")
        self.assertEqual(p.uzmi(), ("abc", [[0, 2, "b"]]))
        p.vrati(-1)
        p.vrati(-1)
        self.assertEqual(p.uzmi(), ("abc", []))
        p.vrati(1)
        self.assertEqual(p.uzmi(), ("abc", [[0, 2, "b"]]))

    def test_stranica(self):
        self.app.db = db = Store.nova()
        self.addCleanup(db.close)
        db.save_esej(db.add_esej(), "Prvi", TEKST, OBLIK)
        w = staziranje.StaziranjeWindow(self.app)
        w.otvori("esej")
        s = w.stranica
        self.app.update()
        self.assertEqual(s.vrijednosti(), ("Prvi", TEKST, OBLIK))
        s.dodaj()
        s.tema.set("Drugi")
        s._oblikuj("b")
        self.assertTrue(s.ukljuceno["b"].get())
        self.tipkaj(s.tekst, "Novi tekst")
        prvi, drugi = (e["id"] for e in db.eseji())
        s.tree.selection_set(str(prvi))  # prelazak na drugi esej sprema ovaj
        self.app.update()
        self.assertEqual(s.vrijednosti()[0], "Prvi")
        self.assertEqual([(e["tema"], e["tekst"], e["oblik"]) for e in db.eseji()],
                         [("Prvi", TEKST, OBLIK), ("Drugi", "Novi tekst", [[0, 10, "b"]])])  # fmt: skip
        put = os.path.join(_mapa.name, "izvoz.docx")
        with mock.patch.object(staziranje, "filedialog") as d, mock.patch.object(staziranje, "open_file") as otvori:
            d.asksaveasfilename.return_value = put
            s.izvezi("docx")
        otvori.assert_called_once_with(put)
        with mock.patch.object(staziranje, "messagebox") as m:
            m.askyesno.return_value = True
            s.obrisi()
            self.assertEqual(s.eid, drugi)
            s.obrisi()
        self.assertIsNone(s.eid)
        db.restore_staz("esej", prvi)
        w.osvjezi()
        self.assertEqual(s.vrijednosti(), ("Prvi", TEKST, OBLIK))
        s.tema.set("Izmijenjen")
        w.destroy()  # zatvaranje sprema
        self.assertEqual(db.eseji()[0]["tema"], "Izmijenjen")


if __name__ == "__main__":
    unittest.main()
