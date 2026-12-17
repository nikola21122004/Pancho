# Pancho

Desktop aplikacija za stručnu suradnicu (pedagoginju) u vrtiću: dnevnik rada, podsjetnici, kontakti,
evidencija objekata, skupina, djece i osoblja te pretraga zakona i pravilnika. Svi osobni podaci čuvaju se
**lokalno i šifrirano**. Aplikacija ne šalje ništa na internet.

## Pokretanje

Potreban je **Python 3.11 ili noviji** (zbog `sqlite3` serialize/deserialize).

```bash
pip install cryptography          # obavezno (šifriranje)
pip install openpyxl              # uvoz djece iz Excela
pip install reportlab pypdf       # po izboru: PDF izvješća i učitavanje PDF zakona
python ped.py
```

Pri prvom pokretanju izrađuje se račun (korisničko ime + lozinka od najmanje 8 znakova) i prikazuje se
**ključ za oporavak**. Prikazuje se samo jednom: bez njega i bez lozinke dnevnik se ne može otvoriti.

## Što aplikacija radi

| Dio | Opis |
|---|---|
| Dnevnik | Unosi po danu, tjednu, mjesecu ili svi; tip (boja), osobe, status, bilješke; pretraga. Uz dijete se vrtić i skupina upisuju sami, a uz đaka se upisuju razred i odjeljenje |
| Koš za smeće | Izbrisani unosi, stručni aktivi, ogledni eseji i planovi istraživačkog rada ostaju 30 dana, zatim se trajno uklanjaju |
| Podsjetnici | Iskočni prozor u zadano vrijeme (aplikacija mora biti otvorena), odgoda 10 min |
| Kontakti | Imenik s pretragom |
| Vrtić | Objekti → skupine → djeca (primarni skrbnik, rješenje, napomene) i odgojitelji/asistenti; stručni tim (uloga se bira s popisa ili upiše nova) |
| Uvoz djece iz Excela | Cijela skupina odjednom iz `.xlsx` popisa, s pregledom prije uvoza ([upute](#uvoz-djece-iz-excela)) |
| Plan i program stažiranja | Četiri faze sa zadacima i rokovima, statistika, istraživački rad, stručni aktivi, esej i literatura ([upute](#plan-i-program-stažiranja)) |
| Baza podataka | Tablični pregled svih podataka s filterima, pretragom i sortiranjem |
| Izvješća | Dnevno izvješće i izvješće o osobi, kao tekst ili PDF |
| Zakoni i pravilnici | Uvoz PDF/DOCX/TXT i pretraga bez obzira na kvačice (č = c) |
| Sigurnost | Zaključavanje nakon neaktivnosti, blokada nakon neuspjelih prijava, promjena lozinke, ključ za oporavak |
| Kopije | Automatska kopija (zadano svakih 60 min, čuva se zadnjih 30), ručna kopija, vraćanje, izvoz/uvoz |
| Nešifrirani izvoz | Ostalo → Nešifrirani izvoz (JSON): svi podaci u datoteci koja se otvara bez lozinke ([upute](#nešifrirani-izvoz)) |
| Uvoz iz JSON-a | Ostalo → Uvoz iz JSON-a: vraća nešifrirani izvoz (zamjenjuje sve) ili dodaje unose iz `school_log.json` starije verzije (postojeće ne dira) |

Prečaci: `F1` u aplikaciji prikazuje sve (npr. `Ctrl/Cmd+N` novi unos, `Ctrl/Cmd+S` PDF izvješće).

## Uvoz djece iz Excela

Umjesto upisivanja djece jedno po jedno, cijeli popis skupine može se uvesti iz Excel datoteke (`.xlsx`).

**Kako treba izgledati tablica.** Aplikacija sama pronalazi redak zaglavlja u kojem piše IME I PREZIME, pa
tablica ne mora početi u prvom retku ni u prvom stupcu.

| Stupac | Što se uvozi |
|---|---|
| IME I PREZIME | Prvo prezime, zatim ime (npr. „Horvat Ana“). Prva riječ je prezime, ostatak je ime. |
| DATUM ROĐENJA | Datum kao tekst (`01.03.2024.` ili `01.03.2024`) ili pravi Excel datum |
| NAPOMENE | Slobodan tekst, sprema se točno kako piše |

Ostali stupci (npr. RB) i prazni redci se preskaču.

**Postupak**

1. Otvorite **Vrtić** i na kartici **Djeca** kliknite **Uvezi djecu iz Excela**.
2. Odaberite vrtić, zatim skupinu.
3. Kliknite **Odaberi datoteku** i odaberite popis.
4. Pregledajte djecu. Klikom na kućicu redak se uključuje ili isključuje, a dvoklikom na podatak možete ga
   ispraviti. Posebno provjerite djecu s dvostrukim prezimenom, jer se druga riječ prezimena učita kao ime.
5. Kliknite **Uvezi**. Na kraju se prikazuje koliko je djece uvezeno, koliko preskočeno i zašto.

**Što znače boje u pregledu**

| Boja | Značenje |
|---|---|
| Crvena | Datum nije ispravan. Ispravite ga ili isključite redak, inače uvoz nije moguć. |
| Žuta | Duplikat: isto dijete (ime, prezime i datum rođenja) već je u skupini ili se ponavlja u datoteci. Ne uvozi se osim ako ga sami uključite. |
| Ljubičasta | Nedostaje ime ili prezime. Redak se preskače dok ga ne dopunite. |

Dijete bez upisanog datuma rođenja može se uvesti, kao i pri ručnom unosu. Roditelji, skrbništvo i rješenje
nisu u Excelu, pa dobivaju početne vrijednosti. Uredite ih dvoklikom na dijete. Uvoz se sprema u cijelosti ili
nikako: ako se dogodi greška, nijedno dijete nije dodano.

## Plan i program stažiranja

Otvara se gumbom **Plan i program stažiranja** na dnu glavnog prozora. Lijevo birate što želite vidjeti, a
desno je sadržaj. Uz statistiku i svaku fazu piše postotak gotovih zadataka.

**Faze.** Četiri faze i njihovi zadaci već su upisani.

- Kliknite kućicu kad je zadatak gotov. Tekst se precrta, a u stupac *Završeno* upiše se današnji datum.
  Klikom na datum možete ga promijeniti. Kad kvačicu skinete, datum se briše.
- Klik na stupac *Rok* otvara kalendar. Ako je rok prošao, a zadatak nije gotov, rok je označen žuto.
- Odaberite zadatak pa kliknite **Uredi** ili **Izbriši**. Cijeli tekst odabranog zadatka piše ispod tablice.
  Novi dodajete gumbom **Dodaj zadatak**. Izbrisani zadatak ne ide u koš.
- Naziv i datume faze mijenjate gumbom **Uredi fazu**.

**Statistika.** Napredak po fazama i ukupno te dva popisa: *Prošao rok* i *Uskoro* (rok u sljedećih 14 dana).
Klik na zadatak otvara njegovu fazu.

**Stručne obveze**

| Stavka | Što sadrži |
|---|---|
| Istraživački rad | Vrsta (istraživački ili praktični rad), tema i planovi s provedbama i vrednovanjima |
| Stručni aktiv | Više aktiva, svaki s temom, datumom te poljima Planiranje, Provedba i Vrednovanje. Izbrisani aktiv ide u koš za smeće. |
| Ogledni esej | Više eseja, svaki s temom i tekstom: podebljano, kurziv, podcrtano, podnaslovi, veličina slova i broj riječi. Sprema se sam svakih 30 sekundi, a može se izvesti u PDF ili Word. Izbrisani esej ide u koš za smeće. |
| Stručna literatura | Naslov, autor i godina, s pretragom. Klik na naslov stupca sortira popis. |

**Istraživački rad.** Unosi su povezani: plan → provedba → vrednovanje.

1. Kliknite **Dodaj plan** i upišite naslov i tekst. Planova može biti više, a uz svaki piše npr. „2 provedbe,
   1 vrednovanje“.
2. Odaberite plan lijevo. Desno se prikazuje plan, a ispod njega uvučeno njegove provedbe i vrednovanja.
3. Na planu kliknite **Dodaj provedbu**, a na provedbi **Dodaj vrednovanje**. Svaka provedba može imati jedno
   vrednovanje.

Datum i vrijeme unosa bilježe se sami. Izbrisani plan ide u koš zajedno sa svojim provedbama i vrednovanjima i
tako se i vraća. Pojedinačno izbrisana provedba ili vrednovanje ne ide u koš.

**Spremanje.** Tekst aktiva i eseja sprema se i kad prijeđete na drugu stavku, zatvorite prozor ili se aplikacija
sama zaključa. U ovom prozoru `Ctrl/Cmd+S` odmah sprema tekst.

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

## Zaboravljena lozinka

- **Imate ključ za oporavak:** na prijavi kliknite *Zaboravili ste lozinku?* i postavite novu.
- **Znate lozinku, a nemate ključ:** prijavite se pa Ostalo → **Novi ključ za oporavak**.
- **Nemate ni jedno ni drugo:** na prijavi kliknite **Nemam ni lozinku ni ključ**. Stari dnevnik se ne može otvoriti, ali
  se ne briše: sklanja se u podmapu `StariRacun_…` (uz upute u `PROCITAJ.txt`), a vi izrađujete novi račun. Ako imate
  [nešifrirani izvoz](#nešifrirani-izvoz), podatke vratite preko Ostalo → Uvoz iz JSON-a.

## Nešifrirani izvoz

Šifrirana kopija ne vrijedi ništa bez lozinke ili ključa za oporavak i sigurnosne datoteke. Zato postoji i izvoz koji
se može vratiti na bilo kojem računalu i računu.

1. **Izvoz:** Ostalo → **Nešifrirani izvoz (JSON)**, odaberite gdje se sprema (npr. USB). Aplikacija datoteku odmah
   pročita natrag i usporedi s bazom, pa tek onda javlja uspjeh.
2. **Vraćanje:** na drugom računalu izradite račun, zatim Ostalo → **Uvoz iz JSON-a**. Trenutni podaci se **zamjenjuju**,
   a prije toga se sprema njihova kopija (`school_log.pedb.before_import_….bak`).

Izvozi se cijela baza (i koš). Zakoni, postavke i evidencija aktivnosti ne izvoze se.

**Datoteka nije zaštićena:** tko god dođe do nje, može pročitati osobne podatke djece. Držite je na sigurnom mjestu,
ne šaljite je e-mailom i izbrišite stare izvoze koji više ne trebaju.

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
  uvoz_djece.py         uvoz djece iz Excela (čitanje, pregled, spremanje)
  stil.py               zajednički izgled prozora (fontovi, polja, tablice, dijalozi)
  staziranje.py         plan i program stažiranja (prozor)
  esej.py               polje s oblikovanjem teksta i izvoz eseja (PDF, Word)
  plan_staziranja.py    početne faze i zadaci
  kalendar.py           odabir datuma
  pregled.py            tablični pregled baze
  izvjestaji.py         tekstualna i PDF izvješća
  zakoni.py             uvoz i pretraga zakona
  pomocne.py            pomoćne funkcije (tekst, datumi, otvaranje datoteka)
  tipkovnica.py         ispravka upisa č, ć, đ na Windowsu
testovi/
  test_uvoz_djece.py    provjera uvoza (python -m unittest discover testovi)
  test_staziranje.py    provjera plana stažiranja
  test_prijava.py       provjera prijave
  test_tipkovnica.py    provjera upisa č, ć, đ
  test_nesifrirani_izvoz.py  provjera nešifriranog izvoza i vraćanja
  test_esej.py          provjera oglednih eseja
  test_unos_i_tim.py    provjera vrtića i skupine u unosu te uloga stručnog tima
  popis_djece.xlsx      primjer popisa s izmišljenom djecom
```

## Razvoj

- Windows `.exe` izrađuje GitHub nakon svakog slanja izmjena koda na `main` (ili ručno: Actions → Windows exe →
  Run workflow). Preuzimanje: Actions → zadnje pokretanje → Artifacts → `Pancho-Windows`.
- Kod ručne izrade: prije izrade .exe datoteke PyInstallerom paket `openpyxl` mora biti instaliran u istom Pythonu
  (`python -m pip install openpyxl`). PyInstaller ga tada uključuje sam, bez dodatnih opcija. Ako nije
  instaliran, build prolazi bez greške, ali uvoz iz Excela u aplikaciji neće raditi.
- Nema vanjskih ovisnosti osim gore navedenih; sučelje je Tkinter.
- Popis pregledanih i ispravljenih bagova: [PROMJENE.md](PROMJENE.md).
- Podaci (`*.pedb`, ključevi) su u `.gitignore` i nikad se ne komitiraju.
