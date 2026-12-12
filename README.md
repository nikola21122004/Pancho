# Pedagog asistent

Desktop aplikacija za stručnu suradnicu (pedagoginju) u vrtiću: dnevnik rada, podsjetnici, kontakti,
evidencija objekata, skupina, djece i osoblja te pretraga zakona i pravilnika. Svi osobni podaci čuvaju se
**lokalno i šifrirano**. Aplikacija ne šalje ništa na internet.

## Pokretanje

Potreban je **Python 3.11 ili noviji** (zbog `sqlite3` serialize/deserialize).

```bash
pip install cryptography          # obavezno (šifriranje)
pip install reportlab pypdf       # po izboru: PDF izvješća i učitavanje PDF zakona
python ped.py
```

Pri prvom pokretanju izrađuje se račun (korisničko ime + lozinka od najmanje 8 znakova) i prikazuje se
**ključ za oporavak**. Prikazuje se samo jednom: bez njega i bez lozinke dnevnik se ne može otvoriti.

## Što aplikacija radi

| Dio | Opis |
|---|---|
| Dnevnik | Unosi po danu, tjednu, mjesecu ili svi; tip (boja), osobe, status, bilješke; pretraga |
| Koš za smeće | Izbrisani unosi ostaju 30 dana, zatim se trajno uklanjaju |
| Podsjetnici | Iskočni prozor u zadano vrijeme (aplikacija mora biti otvorena), odgoda 10 min |
| Kontakti | Imenik s pretragom |
| Vrtić | Objekti → skupine → djeca (primarni skrbnik, rješenje) i odgojitelji/asistenti; stručni tim |
| Baza podataka | Tablični pregled svih podataka s filterima, pretragom i sortiranjem |
| Izvješća | Dnevno izvješće i izvješće o osobi, kao tekst ili PDF |
| Zakoni i pravilnici | Uvoz PDF/DOCX/TXT i pretraga bez obzira na kvačice (č = c) |
| Sigurnost | Zaključavanje nakon neaktivnosti, blokada nakon neuspjelih prijava, promjena lozinke, ključ za oporavak |
| Kopije | Automatska kopija (zadano svakih 60 min, čuva se zadnjih 30), ručna kopija, vraćanje, izvoz/uvoz |

Prečaci: `F1` u aplikaciji prikazuje sve (npr. `Ctrl/Cmd+N` novi unos, `Ctrl/Cmd+S` PDF izvješće).

## Gdje su podaci

| Sustav | Mapa |
|---|---|
| macOS | `~/Library/Application Support/PedagogAsistent` |
| Windows | `%APPDATA%\PedagogAsistent` |
| Linux | `~/.local/share/PedagogAsistent` |

| Datoteka | Sadržaj |
|---|---|
| `school_log.pedb` | Cijela SQLite baza, šifrirana (Fernet) |
| `pedagog_asistent_security.json` | Ključ podataka zaključan lozinkom i ključem za oporavak (scrypt). **Bez nje se dnevnik ne može otvoriti.** |
| `pedagog_asistent_laws.json` | Tekst učitanih zakona (nije šifriran, javni dokumenti) |
| `pedagog_asistent_settings.json` | Postavke |
| `pedagog_asistent_activity.json` | Evidencija aktivnosti (samo vrijeme i vrsta radnje, nikad sadržaj) |
| `AutoBackup/` | Automatske kopije |

Kopija dnevnika vrijedi samo zajedno sa sigurnosnom datotekom iz istog vremena (ili s trenutnom, jer se
ključ podataka ne mijenja pri promjeni lozinke).

## Kako je šifriranje izvedeno

1. Pri izradi računa nastaje nasumični **ključ podataka** (Fernet).
2. Iz lozinke se scryptom izvodi ključ koji zaključava ključ podataka; isto se radi i s ključem za oporavak.
3. Baza živi u memoriji (`sqlite3 :memory:`), a na disk se uvijek zapisuje cijela, šifrirana, atomski
   (`.tmp` + `os.replace`).
4. Promjena lozinke samo ponovno zaključa ključ podataka; dnevnik se ne šifrira ponovno.
5. Pri zaključavanju se podaci i ključ uklanjaju iz memorije i ponovno učitavaju nakon prijave.

## Struktura koda

```
ped.py                  ulazna točka
pedagog/
  aplikacija.py         glavni prozor (App) – spaja sve mixine
  config.py             putanje, boje, zadane vrijednosti, prečaci, postavke
  baza.py               SQLite shema i klasa Store (sav rad s bazom)
  migracija.py          prijelaz sa starog JSON formata i engleskih naziva
  sigurnost.py          prijava, lozinka, ključ za oporavak, šifriranje
  sesija.py             zaključavanje, promjena lozinke, postavke, evidencija aktivnosti
  podaci.py             spremanje, automatske i ručne kopije, uvoz/izvoz
  unos.py               dijalozi za unos, tip i status; autokompletiranje imena
  podsjetnici.py        popis podsjetnika i iskočni prozori
  kanta.py              koš za smeće
  kontakti.py           imenik
  vrtic.py              objekti, skupine, djeca, osoblje, stručni tim
  pregled.py            tablični pregled baze
  izvjestaji.py         tekstualna i PDF izvješća
  zakoni.py             uvoz i pretraga zakona
  pomocne.py            pomoćne funkcije (tekst, datumi, otvaranje datoteka)
```

## Razvoj

- Nema vanjskih ovisnosti osim gore navedenih; sučelje je Tkinter.
- Popis pregledanih i ispravljenih bagova: [PROMJENE.md](PROMJENE.md).
- Podaci (`*.pedb`, ključevi) su u `.gitignore` i nikad se ne komitiraju.
