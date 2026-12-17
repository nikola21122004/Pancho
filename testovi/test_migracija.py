"""Provjera nadogradnje sa starih verzija: stari dnevnik se prenosi, a originali ostaju netaknuti.
Pokretanje iz mape projekta:  python -m unittest discover testovi"""

import base64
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

from pedagog import migracija as m  # noqa: E402
from pedagog import sigurnost as s  # noqa: E402
from pedagog.baza import Store  # noqa: E402

LOZINKA = "lozinka123"
SIGURNOST = "pedagog_asistent_security.json"
DNEVNIK = {
    "types": {"Meeting": "#ffffff"},
    "entries": [{"title": "Čakovec", "date": "2026-10-01", "time": "10:00", "type": "Meeting", "person": "Žana"}],
}


class NadogradnjaTest(unittest.TestCase):
    def setUp(self):
        mapa = tempfile.TemporaryDirectory()
        self.addCleanup(mapa.cleanup)
        self.home, self.app = os.path.join(mapa.name, "home"), os.path.join(mapa.name, "app")
        os.mkdir(self.home)
        os.mkdir(self.app)
        putanje = {
            "DB_FILE": "school_log.pedb",
            "SECURITY_FILE": SIGURNOST,
            "LAWS_FILE": "laws.json",
            "SETTINGS_FILE": "settings.json",
            "ACTIVITY_FILE": "activity.json",
            "AUTO_BACKUP_DIR": "AutoBackup",
            "STARI_ENKRIPTOVANI": "school_log.ped",
            "STARI_JSON": "school_log.json",
        }
        zamjene = [mock.patch.object(m, k, os.path.join(self.app, v)) for k, v in putanje.items()]
        zamjene.append(mock.patch.object(m.os.path, "expanduser", lambda _p: self.home))
        for z in zamjene:
            z.start()
            self.addCleanup(z.stop)

    def racun(self, mapa):
        kljuc = Fernet.generate_key()
        with open(os.path.join(mapa, SIGURNOST), "w", encoding="utf-8") as f:
            json.dump({"version": 2, "username": "a", **s._wrap_for_password(kljuc, LOZINKA)}, f)
        return Fernet(kljuc)

    def sifrirani(self, mapa):
        sadrzaj = self.racun(mapa).encrypt(json.dumps(DNEVNIK).encode("utf-8"))
        with open(os.path.join(mapa, "school_log.ped"), "wb") as f:
            f.write(sadrzaj)

    def json_dnevnik(self, mapa):
        with open(os.path.join(mapa, "school_log.json"), "w", encoding="utf-8") as f:
            json.dump(DNEVNIK, f)

    @staticmethod
    def stanje(mapa):
        out = {}
        for ime in os.listdir(mapa):
            with open(os.path.join(mapa, ime), "rb") as f:
                out[ime] = f.read()
        return out

    def pokreni(self):
        """Isto što i pokretanje programa, prijava i prvo spremanje. Vraća broj unosa."""
        m.preuzmi_iz_korisnickog_foldera()
        if not os.path.exists(m.SECURITY_FILE):
            self.racun(self.app)
        with open(m.SECURITY_FILE, encoding="utf-8") as f:
            sec = json.load(f)
        izveden = s._password_key(LOZINKA, base64.b64decode(sec["salt"]))
        fernet = Fernet(Fernet(izveden).decrypt(sec["wrapped_data_key"].encode("ascii")))
        db = m.otvori_dnevnik(fernet)
        self.addCleanup(db.close)
        db.save(fernet, m.DB_FILE)
        m.ukloni_kopiju_jsona()
        return len(db.entries())

    def provjeri(self, mapa, unosa):
        prije = self.stanje(mapa)
        self.assertEqual(self.pokreni(), unosa)
        self.assertEqual(self.pokreni(), unosa)  # i pri drugom pokretanju
        poslije = self.stanje(mapa)
        self.assertEqual({k: poslije.get(k) for k in prije}, prije)

    def test_json_iz_korisnickog_foldera(self):
        self.json_dnevnik(self.home)
        self.provjeri(self.home, 1)
        self.assertNotIn("school_log.json", os.listdir(self.app))  # nema druge nešifrirane kopije

    def test_sifrirani_iz_korisnickog_foldera(self):
        self.sifrirani(self.home)
        self.provjeri(self.home, 1)

    def test_sifrirani_iz_foldera_aplikacije(self):
        self.sifrirani(self.app)
        self.provjeri(self.app, 1)

    def test_drugi_racun_bez_dnevnika_ne_smeta(self):
        self.racun(self.app)
        drugi = self.stanje(self.app)[SIGURNOST]
        self.sifrirani(self.home)
        self.provjeri(self.home, 1)
        self.assertIn(drugi, self.stanje(self.app).values())  # sklonjen, ne izbrisan

    def test_postojeca_baza_ne_brise_stari_dnevnik(self):
        for priprema in (self.json_dnevnik, self.sifrirani):
            with self.subTest(priprema.__name__):
                prazna = Store.nova()
                self.addCleanup(prazna.close)
                prazna.save(self.racun(self.app), m.DB_FILE)
                priprema(self.home)
                self.provjeri(self.home, 0)

    def test_svako_polje_starog_dnevnika(self):
        """Oblik stvarnog starog dnevnika (izmišljeni podaci): engleski i vlastiti nazivi zajedno, bez koša i
        kontakata, navodnici, novi redovi, pogrešno zapisano slovo đ (ð) i vrlo duga bilješka."""

        def unos(naslov, vrijeme, tip, status="", osobe="", razred="", odjeljenje="", biljeske=""):
            return {
                "title": naslov,
                "date": "2026-10-05",
                "time": vrijeme,
                "minutes": "",
                "person": osobe,
                "status": status,
                "grade": razred,
                "section": odjeljenje,
                "type": tip,
                "notes": biljeske,
            }

        stari = {
            "types": {"Meeting": "#f0d9ef", "Student support": "#cde9dc", "Sastanak": "#aabbcc", "Dogaðaj": "#b5c2db"},
            "entries": [
                unos("Savjetodavni rad", "08:00", "Student support", "Student", "Žana Č., Ðuro Š.", "8. i 7.", "A", "č" * 12000),
                unos("Razgovor", "09:00", "Meeting", "Teacher", biljeske="„citat” \"navod\" 'x'\n\n\tdrugi red – €"),
                unos("Dogovor", "10:00", "Sastanak", "Odgojitelj"),
                unos("Priredba", "11:00", "Dogaðaj", "Djelatnik škole"),
                unos("Bez statusa", "12:00", "Meeting"),
            ],
            "reminders": [],
            "statuses": {"Student": True, "Teacher": False, "Odgojitelj": False, "Djelatnik škole": False},
        }
        with open(os.path.join(self.home, "school_log.json"), "w", encoding="utf-8") as f:
            json.dump(stari, f, ensure_ascii=False, indent=2)
        m.preuzmi_iz_korisnickog_foldera()
        fernet = self.racun(self.app)
        prvi = m.otvori_dnevnik(fernet)
        self.addCleanup(prvi.close)
        prvi.save(fernet, m.DB_FILE)
        db = m.otvori_dnevnik(fernet)  # ponovno s diska, iz šifrirane baze
        self.addCleanup(db.close)

        ocekivano = []
        for e in stari["entries"]:
            e = {k: v for k, v in e.items() if k != "minutes"}
            e["type"] = m.PRIJEVOD_TIPOVA.get(e["type"], e["type"])
            e["status"] = m.PRIJEVOD_STATUSA.get(e["status"], e["status"])
            ocekivano.append({**e, "kindergarten": "", "group": ""})  # stari dnevnik ih nema
        self.assertEqual([{k: v for k, v in e.items() if k != "id"} for e in db.entries()], ocekivano)
        self.assertLessEqual({e["type"] for e in ocekivano}, set(db.types()))
        self.assertNotIn("Meeting", db.types())  # spojen s tipom Sastanak, koji je već postojao
        self.assertEqual(db.types()["Sastanak"], "#aabbcc")
        self.assertTrue(db.statuses()["Dijete"])  # i dalje za djecu, inače bi izmjena unosa obrisala razred

    def test_neuspjelo_kopiranje_se_ponistava(self):
        self.racun(self.app)
        self.sifrirani(self.home)
        prije = self.stanje(self.app), self.stanje(self.home)
        with mock.patch.object(m.shutil, "copy2", side_effect=OSError("disk pun")):
            m.preuzmi_iz_korisnickog_foldera()
        self.assertEqual((self.stanje(self.app), self.stanje(self.home)), prije)


if __name__ == "__main__":
    unittest.main()
