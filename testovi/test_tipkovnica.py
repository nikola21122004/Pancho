"""Provjera upisa slova č, ć, đ, š, ž.  Pokretanje iz mape projekta:  python -m unittest discover testovi"""

import os
import sys
import tempfile
import time
import tkinter as tk
import unittest
from tkinter import ttk
from unittest import mock

# Prije uvoza modula: aplikacija pri učitavanju izrađuje svoju mapu, a test ne smije dirati stvarne podatke.
_mapa = tempfile.TemporaryDirectory()
for _v in ("HOME", "APPDATA", "XDG_DATA_HOME"):
    os.environ[_v] = _mapa.name
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pedagog import sigurnost as s  # noqa: E402
from pedagog import tipkovnica as t  # noqa: E402

SLOVA = "čćđšžČĆĐŠŽ"


class ZnakoviTest(unittest.TestCase):
    def test_ispravi(self):
        krivo = SLOVA.encode("cp1250").decode("cp1252")
        self.assertEqual(krivo, "èæðšžÈÆÐŠŽ")
        self.assertEqual("".join(t.ispravi(z, "cp1250") for z in krivo), SLOVA)
        for tekst, stranica in ((SLOVA + "öüéß€§×÷", "cp1250"), ("èæðñ", "cp1252"), ("č", "cp0"), ("", "cp1250")):
            self.assertEqual("".join(t.ispravi(z, stranica) for z in tekst), tekst)
        self.assertEqual(t.krivo_upisano(SLOVA), krivo)

    def test_lozinka_spremljena_s_krivim_slovima(self):
        kljuc = s.Fernet.generate_key()
        for spremljena in ("Èokolada123", "Čokolada123"):
            racun = s._wrap_for_password(kljuc, spremljena)
            self.assertTrue(s.verify_password(racun, "Čokolada123"))
            self.assertFalse(s.verify_password(racun, "Cokolada123"))
        self.assertTrue(s.isto_ime("đurđa", "Ðurða"))


class PoljaTest(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError:
            self.skipTest("nema zaslona")
        self.addCleanup(self.root.destroy)
        self.addCleanup(self.root.update)

    def test_sva_polja_dobivaju_ispravku(self):
        with mock.patch.object(t.sys, "platform", "win32"):
            t.ispravi_unos(self.root, lambda: "cp1250")
            prije = [str(self.root.tk.call("bind", k, "<Key>")) for k in t.KLASE]
        for klasa, radnja in zip(t.KLASE, prije):
            self.assertRegex(radnja, r"\[\S+ %A\]", klasa)
        # Znakovi s posebnim značenjem u Tcl-u moraju proći neizmijenjeni.
        naredba = prije[0].split("[")[1].split()[0]
        for z in ("a", "[", "]", "{", "}", "$", "\\", '"', " ", ""):
            self.assertEqual(self.root.tk.call(naredba, z), z)
        self.assertEqual(self.root.tk.call(naredba, "è"), "č")

    @unittest.skipUnless(sys.platform == "win32", "prava tipkovnica samo na Windowsu")
    def test_hrvatska_tipkovnica(self):
        """Šalje slova kao Windows, uz grešku Tk-a izazvanu namjerno (kodna stranica 1252)."""
        import ctypes

        u = ctypes.windll.user32
        u.LoadKeyboardLayoutW.restype = ctypes.c_void_p
        u.ActivateKeyboardLayout.argtypes = (ctypes.c_void_p, ctypes.c_uint)
        u.SendMessageW.argtypes = u.PostMessageW.argtypes = (
            ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t,
        )  # fmt: skip
        hrvatski = u.LoadKeyboardLayoutW("0000041A", 1)
        stranice = set()

        def upisi(polje, kvar=True):
            polje.pack()
            self.root.update()
            polje.focus_force()
            self.root.update()
            u.ActivateKeyboardLayout(hrvatski, 0)  # tek sada: promjena fokusa vraća zadani raspored
            self.root.update()
            if kvar:
                u.SendMessageW(polje.winfo_id(), 0x0051, 0, 0)  # WM_INPUTLANGCHANGE, ANSI_CHARSET -> Tk čita cp1252
            for slovo in "čćđšž":
                # Tipka bez svojeg znaka i odmah za njom znak, kao što ih Windows šalje. Znak se ne dobiva iz
                # rasporeda jer ga računalo na kojem se test izvodi ne mora imati instaliranog.
                u.PostMessageW(polje.winfo_id(), 0x0100, 0xE8, 1)  # WM_KEYDOWN
                u.PostMessageW(polje.winfo_id(), 0x0102, ord(slovo), 1)  # WM_CHAR
                u.PostMessageW(polje.winfo_id(), 0x0101, 0xE8, 1 | 0xC0000000)  # WM_KEYUP
                for _ in range(5):
                    self.root.update()
                    time.sleep(0.01)
            stranice.add(t.kodna_stranica())
            return polje.get("1.0", "end-1c") if isinstance(polje, tk.Text) else polje.get()

        nalaz = {"bez kvara": upisi(tk.Entry(self.root), kvar=False), "kvar": upisi(tk.Entry(self.root))}
        t.ispravi_unos(self.root)
        for vrsta in (tk.Entry, tk.Text, ttk.Entry, ttk.Combobox):
            nalaz[vrsta.__module__ + "." + vrsta.__name__] = upisi(vrsta(self.root))
        opis = f"{ascii(nalaz)}, {stranice}, ACP {ctypes.windll.kernel32.GetACP()}, "
        opis += f"Tk {self.root.tk.call('info', 'patchlevel')}"
        self.assertEqual(stranice, {"cp1250"}, opis)
        self.assertEqual(nalaz.pop("bez kvara"), "čćđšž", opis)
        self.assertEqual(nalaz.pop("kvar"), "èæðšž", "greška Tk-a nije izazvana: " + opis)
        self.assertEqual(set(nalaz.values()), {"čćđšž"}, opis)


if __name__ == "__main__":
    unittest.main()
