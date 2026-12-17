# Pregled koda i ispravke (12. 12. 2026.)

Polazna verzija komitana je prije bilo kakve izmjene (commit `7600de9`, „Početna verzija prije pregleda koda“).
Svih 17 modula pročitano je red po red. Ispod je svaka promjena: gdje, što je bilo krivo i što je napravljeno.

## Ozbiljni bagovi (gubitak podataka ili sigurnost)

| # | Datoteka | Problem | Ispravka |
|---|---|---|---|
| 1 | `migracija.py` – `otvori_dnevnik` | Ako stari nešifrirani `school_log.json` nije bio čitljiv, greška se tiho progutala i krenulo se s praznim dnevnikom; pri prvom spremanju `ukloni_stare_fajlove()` je taj JSON **obrisala**, a s njim i sve stare podatke. | Nečitljiva datoteka preimenuje se u `school_log.json.neucitan.bak` i ostaje sačuvana. |
| 2 | `podaci.py` – `_maybe_auto_backup` | Stare kopije brisale su se po vremenu izmjene, ali `shutil.copy2` čuva vrijeme izvorne datoteke. Kopije sigurnosne datoteke i zakona (koje se rijetko mijenjaju) zato su izgledale najstarije i brisale se prve, pa su nakon nekog vremena ostajale kopije dnevnika bez sigurnosne datoteke. | Kopije se grupiraju po vremenskoj oznaci u imenu (`GGGGMMDD_HHMMSS_`); čuva se zadnjih 30 kompletnih kopija. |
| 3 | `sigurnost.py` – `setup_or_login` | Pogrešno korisničko ime nije se brojalo u neuspjele pokušaje, pa se blokada nakon N pokušaja mogla zaobići. | Pogrešno ime i pogrešna lozinka broje se jednako. |
| 4 | `config.py`, `sesija.py`, `sigurnost.py`, `podaci.py` | `int(settings[...])`: ako je u datoteci postavki neispravna vrijednost, `_security_tick` bi pao i **automatsko zaključavanje bi prestalo raditi** bez ikakve poruke; isto bi srušilo prijavu i automatske kopije. | Nova funkcija `int_setting()` vraća zadanu vrijednost kad je postavka neispravna. |
| 5 | `baza.py` + `vrtic.py` – spremanje djeteta | Dijete i primarni skrbnik spremali su se u dvije odvojene transakcije. Ako bi skrbnik pao, dijete je ostajalo spremljeno, a ponovni klik na „Spremi“ pravio je **duplikat** djeteta. | `Store.save_dijete(..., skrbnik=...)` sprema oboje u jednoj transakciji: ili sve, ili ništa. |
| 6 | `baza.py` + `vrtic.py` – rješenje | Kad bi se djetetu skinula kvačica „ima rješenje“, asistent uz dijete ostajao je dodijeljen (stanje koje okidač u bazi inače zabranjuje). | Dodjela se uklanja, a korisnica prije toga dobiva pitanje za potvrdu. |
| 7 | `zakoni.py` – `save` | Datoteka se pisala izravno; prekid usred upisa ostavljao je oštećen JSON, koji se zatim učitavao kao prazna lista i sljedeće spremanje bi obrisalo sve zakone. Greška pri pisanju nije se prikazivala. | Atomski upis (`.tmp` + `os.replace`) i poruka o grešci. |
| 8 | `aplikacija.py` | Neuhvaćena greška u bilo kojoj radnji (npr. pun disk pri spremanju) samo se ispisivala u konzolu, pa je korisnica mislila da je sve spremljeno. | `App.report_callback_exception` prikazuje poruku i bilježi grešku u evidenciju aktivnosti. |

## Funkcionalni bagovi

| # | Datoteka | Problem | Ispravka |
|---|---|---|---|
| 9 | `aplikacija.py` – `move` | U prikazu „Mjesec“ strelice su pomicale za 30 dana: s 31. 1. išlo se na 2. 3., pa se veljača preskakala. | Pomak za pravi kalendarski mjesec (31. 1. → 28. 2.). |
| 10 | `aplikacija.py` – `refresh` | Pretraga je polja spajala bez razmaka, pa su se nalazili lažni pogoci preko granice dvaju polja. | Polja se spajaju s razmakom. |
| 11 | `podsjetnici.py` – `check_reminders` | Vrijeme se uspoređivalo kao tekst; „9:00“ iz starih podataka bilo je „kasnije“ od „10:00“. | Uspoređuje se pravo vrijeme (`datetime`); neispravni zapisi se preskaču. |
| 12 | `pomocne.py` – `fmt_date` | Neispravan datum (npr. prazan podsjetnik iz starog JSON-a) rušio je prozor podsjetnika, koša i izvješća. | Vraća se izvorni tekst umjesto greške. |
| 13 | `vrtic.py` – `refresh_objekti` | Nakon preimenovanja objekta naslov „Skupine – …“ ostajao je sa starim nazivom. | Skupine se uvijek osvježe. |
| 14 | `vrtic.py` – `team_dialog` | Greška baze pri spremanju člana stručnog tima nije bila uhvaćena. | Prikazuje se razumljiva poruka. |
| 15 | `unos.py` – `status_dialog` | Zatvaranje prozora „Novi status“ na X nije vraćalo modalnost prozoru za unos. | `WM_DELETE_WINDOW` poziva isto zatvaranje kao gumb. |
| 16 | `zakoni.py` – `load_laws` | Neispravan sadržaj datoteke (npr. nije lista) rušio je prozor. | Učitavaju se samo ispravni zapisi. |
| 17 | `sesija.py` – `show_activity` | Isto za datoteku evidencije aktivnosti. | Provjera tipa. |
| 18 | `podaci.py` – `backup_data` | Greška pri izradi mape ili kopiranju nije bila uhvaćena; kopija nije uključivala nespremljeno stanje. | Prvo se spremi, greške se prikazuju. |

## Sitnice

- `pomocne.open_file`: `subprocess.Popen` umjesto `run` (ne blokira prozor dok se PDF otvara).
- `izvjestaji.entry_meta`: ne ispisuje prazno „Tip: “.
- `unos.py`, `aplikacija.py`: poruke o greškama vezane uz svoj prozor (`parent=`), na macOS-u inače mogu završiti iza modalnog prozora.
- `sigurnost.py`: gumbi „Continue“/„Copy“ prevedeni u „Nastavi“/„Kopiraj“; Enter radi iz svakog polja prijave.
- `aplikacija.pick_date`: gumb „Go“ → „Idi“, Enter potvrđuje.

## Pregledano, nije mijenjano

- `sesija.lock_now`: na prvi pogled izgledalo je da se `winfo_exists()` zove nakon `destroy()`, ali `return` unutar `try` taj red preskače, pa je kod ispravan.
- Brojač neuspjelih prijava živi samo dok je prozor prijave otvoren (ponovno pokretanje ga poništava). To je ograničenje dizajna; trajni brojač tražio bi spremanje na disk.
- Zakoni se čuvaju nešifrirani. To je namjerno, jer su to javni dokumenti.
- `Store.update_reminder` bez polja dao bi neispravan SQL, ali se nikad ne poziva bez polja.

## Provjera

- `python -m py_compile` za sve module: prolazi.
- Izolirani test (s `HOME` u privremenoj mapi, bez diranja stvarnih podataka): šifrirano spremanje i učitavanje, atomsko spremanje djeteta i skrbnika, uklanjanje asistenta bez rješenja, migracija ispravnog i neispravnog JSON-a, brisanje starih automatskih kopija (svaka od 30 preostalih ima sigurnosnu datoteku) i mjesečna navigacija. Sve prolazi.
- Sučelje (Tkinter prozori) nije automatski testirano. Preporuka: jednom ručno proći prijavu, unos, Vrtić i podsjetnike.

## Nadogradnja sa starijih verzija (15. 12. 2026.)

- `migracija.py` – `preuzmi_iz_korisnickog_foldera` (prije `premjesti_…`): stari podaci se **kopiraju**, a originali ostaju. Prije su se brisali, pa starija verzija više nije nalazila svoj dnevnik.
- `migracija.py` – `ukloni_kopiju_jsona` (prije `ukloni_stare_fajlove`): stari `school_log.ped` se više ne preimenuje, a `school_log.json` se ne briše. Prije se JSON trajno brisao i kad nije bio prenesen, jer je nova baza već postojala.
- Ako uz novu verziju već postoji drugi račun bez ijednog dnevnika, sklanja se u `.drugi_racun_….bak`, a stari šifrirani dnevnik preuzima se zajedno sa svojom sigurnosnom datotekom. Prije je javljao da je „zaključan ili oštećen”.
- Ako nova baza već postoji, stari dnevnik iz korisničkog foldera ne dira se i **ne prenosi se sam**.
- Stari `school_log.json` nije šifriran i ostaje na disku: izbrišite ga ručno kad provjerite da je sve preneseno.
- Testovi: `testovi/test_migracija.py`.

## Uvoz starog dnevnika (JSON)

- Nova stavka **Ostalo → Uvoz starog dnevnika (JSON)**: dodaje unose, podsjetnike i kontakte iz `school_log.json` starije verzije. Postojeći podaci ostaju, a ono što već postoji (i u košu) preskače se.
- Prije uvoza prikazuje se broj novih unosa i traži potvrda, a trenutna baza se kopira u `school_log.pedb.before_import_….bak`.
- Testovi: `testovi/test_uvoz_jsona.py`.

## Nešifrirani izvoz (16. 12. 2026.)

- Nova stavka **Ostalo → Nešifrirani izvoz (JSON)**: cijela baza u čitljivoj datoteci koja se može vratiti bez stare lozinke. Prije potvrde uspjeha datoteka se pročita natrag i usporedi s bazom.
- **Uvoz starog dnevnika (JSON)** sada se zove **Uvoz iz JSON-a** i sam prepoznaje datoteku: izvoz cijele aplikacije zamjenjuje bazu (uz kopiju prije toga), a stari `school_log.json` i dalje se dodaje postojećim podacima.
- Testovi: `testovi/test_nesifrirani_izvoz.py`.

## Prijava (16. 12. 2026.)

- `sigurnost.py` – oštećena sigurnosna datoteka rušila je aplikaciju bez poruke. Sada se vraća zadnja ispravna iz `AutoBackup/` (oštećena se čuva kao `.osteceno_….bak`), a ako kopije nema, piše što treba napraviti.
- `sigurnost.py` – ako je sigurnosna datoteka nedostajala, a dnevnik postojao, nudila se izrada novog računa, kojim se postojeći dnevnik ne može otvoriti. Sada se i tada vraća kopija.
- `sesija.py` – greška pri ponovnoj prijavi nakon zaključavanja ostavljala je aplikaciju skrivenu. Sada se prikazuje poruka i aplikacija se zatvara.
- Prozor za prijavu: korisničko ime je već upisano i velika/mala slova u njemu nisu važna, dodano je „Prikaži lozinku”, a poruka o grešci kaže što provjeriti i koliko je pokušaja ostalo.
- U ključu za oporavak `0` i `8` čitaju se kao `O` i `B` (ta se dva znaka u ključu nikad ne pojavljuju).
- Novi gumb na prijavi **Nemam ni lozinku ni ključ**: objašnjava mogućnosti, sklanja stari račun u podmapu `StariRacun_…` (ništa se ne briše; ako premještanje ne uspije, sve se vraća) i otvara izradu novog računa.
- Testovi: `testovi/test_prijava.py`.

## Novo ime: Pancho (16. 12. 2026.)

- Aplikacija se zove **Pancho**: prozori, `Pancho.exe` i nazivi izvezenih datoteka.
- Mapa s podacima (`PedagogAsistent`) i datoteke u njoj namjerno zadržavaju staro ime, da se postojeći dnevnik i dalje nalazi. Stariji izvozi i kopije otvaraju se kao i prije.

## Slova č, ć, đ na Windowsu (16. 12. 2026.)

- `tipkovnica.py` (novo) – biblioteka Tk na Windowsu ponekad krivo pročita tipkovnicu, pa se umjesto č, ć, đ upiše è, æ, ð. Znak se sada ispravlja prije upisa u svako polje.
- `sigurnost.py` – lozinka s č, ć, đ postavljena uz tu grešku i dalje vrijedi: pri prijavi se proba i krivo upisani oblik.
- Tekst koji je već krivo spremljen ne mijenja se sam.
- Testovi: `testovi/test_tipkovnica.py` (na Windowsu šalje slova poljima kao sam Windows, uz namjerno izazvanu grešku).

## Vrtić i skupina u unosu, uloge stručnog tima (17. 12. 2026.)

- `unos.py` – uz status za djecu više se ne upisuju razred i odjeljenje. Vrtić i skupina popunjavaju se sami prema imenu djeteta, a mogu se ispraviti. Uz unos ostaje skupina iz vremena unosa, i kad dijete poslije prijeđe u drugu.
- Novi status **Đak**: uz njega se upisuju razred i odjeljenje. I uz vlastiti status može se odabrati što se upisuje.
- Razred i odjeljenje iz starih unosa ostaju sačuvani i vide se u popisu i izvješćima.
- Stručni tim: nove uloge Računovodstvo, Tajnik, Domar - vozač i Stručni referent za zaštitu na radu. U polje Uloga može se upisati i nova.
- Uredi dijete: polje Napomene je veliko, s klizačem, na desnoj strani prozora (prije tri retka na dnu).
- `baza.py` – postojeća baza se pri otvaranju sama prilagođava; članovi tima i unosi ostaju isti.
- Testovi: `testovi/test_unos_i_tim.py`.

## Ogledni esej (17. 12. 2026.)

- Može biti više eseja (Dodaj esej, Izbriši). Izbrisani ide u koš za smeće. Postojeći esej ostaje na popisu.
- `esej.py` (novo) – podebljano, kurziv, podcrtano, podnaslov i veličina slova (i `Ctrl/Cmd+B`, `I`, `U`). Poništavanje (`Ctrl/Cmd+Z`) vraća i oblikovanje.
- Gumb Spremi te izvoz u PDF i Word. Za Word nije potreban dodatni paket.
- `baza.py` – stara tablica dopuštala je samo jedan esej; pri otvaranju se sama prilagođava.
- Testovi: `testovi/test_esej.py`.

## Treptajuća linija pri pisanju (17. 12. 2026.)

- `stil.py` – uz tamni izgled na Macu linija koja pokazuje gdje se piše bila je bijela na bijelom polju. Sada je u svim poljima crna i šira, a polja su svijetla bez obzira na postavke sustava.
