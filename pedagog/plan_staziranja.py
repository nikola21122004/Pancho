"""Početni plan i program stažiranja: faze, grupe i zadaci koji se jednom upisuju u bazu.

Kasnije izmjene rade se u aplikaciji; promjena ove datoteke ne utječe na postojeće dnevnike."""

# (oznaka, naziv, od, do, ((grupa, (zadaci…)), …))
PLAN_STAZIRANJA = (
    (
        "I. faza",
        "Upoznavanje ustanove, djelokruga rada pedagoga i odgojno-obrazovne prakse",
        "2026-12-04",
        "2027-03-03",
        (
            (
                "Početni koraci",
                (
                    "Imenovati Povjerenstvo za stažiranje",
                    "Izraditi Plan i program pripravničkog staža i predložiti ga Odgojiteljskom vijeću (najkasnije 15 dana od zasnivanja radnog odnosa)",
                    "Prijaviti stažiranje (tiskanica RPOO-1, najkasnije 15 dana od početka rada)",
                    "Obaviti uvodni razgovor o obvezama, pravima i tijeku stažiranja",
                    "Konzultativni rad s mentoricom; upoznavanje s ustrojstvom, organizacijom, djelatnicima i programima Vrtića",
                    "Upoznavanje s djelokrugom rada stručnog suradnika pedagoga",
                    "Prorada dokumenata: Ustav RH, Zakon o predškolskom odgoju i obrazovanju, Nacionalni kurikulum za RPOO, Programsko usmjerenje, Državni pedagoški standard, zakonski i podzakonski akti, opći akti ustanove, stručna literatura",
                    "Upućivanje na vođenje dnevnika stažiranja i mape profesionalnog razvoja",
                ),
            ),
            (
                "Pripravnica",
                (
                    "Upoznaje organizaciju, ustrojstvo, programe rada i temeljne dokumente Vrtića",
                    "Upoznaje zakonske i podzakonske propise te kurikularne dokumente",
                    "Upoznaje ulogu, zadaće i područja rada stručnog suradnika pedagoga",
                    "Upoznaje Godišnji plan i program rada Vrtića te kurikulum Vrtića",
                    "Hospitira u jasličkim i vrtićkim skupinama, promatra i analizira odgojno-obrazovni proces",
                    "Upoznaje načine praćenja, dokumentiranja i vrednovanja odgojno-obrazovnog rada",
                    "Upoznaje oblike stručne podrške odgojiteljima, djeci i roditeljima",
                    "Upoznaje rad stručnih aktiva, Odgojiteljskog vijeća i suradnju s vanjskim ustanovama",
                    "Prati stručnu literaturu i periodiku",
                    "Vodi bilješke u dnevniku stažiranja i izrađuje mapu profesionalnog razvoja",
                ),
            ),
        ),
    ),
    (
        "II. faza",
        "Upoznavanje i uključivanje u stručne poslove pedagoga",
        "2027-03-04",
        "2027-06-03",
        (
            (
                "Pripravnica",
                (
                    "Neposredno promatranje djece u skupinama (razvojne potrebe, interesi, mogućnosti)",
                    "Upoznaje načine stručne podrške odgojiteljima u planiranju, ostvarivanju i vrednovanju",
                    "Sudjeluje u individualnim konzultacijama s odgojiteljima",
                    "Sudjeluje u praćenju i analizi prostorno-materijalnog okruženja skupina",
                    "Sudjeluje u praćenju djece s posebnim odgojno-obrazovnim potrebama i izradi IOK-a",
                    "Sudjeluje u razgovorima s roditeljima uz prisutnost mentora",
                    "Upoznaje planiranje i provedbu roditeljskih sastanaka i radionica",
                    "Sudjeluje u pripremi stručnih aktiva i Odgojiteljskih vijeća",
                    "Upoznaje suradnju s vanjskim ustanovama i stručnjacima",
                    "Kontinuirano prati stručnu literaturu i periodiku",
                    "Sudjeluje u stručnom usavršavanju u Vrtiću i izvan njega",
                    "Vodi dnevnik stažiranja i mapu profesionalnog razvoja",
                ),
            ),
            (
                "Povjerenstvo",
                (
                    "Konzultativni rad s pripravnicom po završetku 1. faze",
                    "Prorada konkretnih pitanja i situacija iz rada pedagoga",
                    "Usmjeravanje u praćenju, dokumentiranju i analizi prakse",
                    "Upoznavanje s načinima stručne podrške odgojiteljima, roditeljima i djeci",
                    "Poticanje povezivanja teorije i prakse te refleksije",
                    "Upućivanje na literaturu i teme stručnog ispita",
                ),
            ),
        ),
    ),
    (
        "III. faza",
        "Samostalno obavljanje stručnih poslova uz mentorstvo",
        "2027-06-04",
        "2027-11-03",
        (
            (
                "Pripravnica",
                (
                    "Samostalno planira, organizira i provodi stručne poslove prema Godišnjem planu",
                    "Provodi praćenje i analizu prakse te predlaže smjernice za unapređivanje",
                    "Provodi stručne razgovore s odgojiteljima",
                    "Samostalno sudjeluje u postupcima upisa i inicijalnim razgovorima",
                    "Sudjeluje u procjeni potreba djece i predlaže oblike stručne podrške",
                    "Planira i provodi individualni rad s djecom",
                    "Samostalno priprema i provodi suradnju s roditeljima (razgovori, sastanci, radionice)",
                    "Priprema i vodi stručne sastanke i aktive",
                    "Samostalno ostvaruje suradnju s vanjskim ustanovama",
                    "Kontinuirano se stručno usavršava",
                    "Vodi dnevnik stažiranja i mapu profesionalnog razvoja",
                ),
            ),
            (
                "Povjerenstvo",
                (
                    "Konzultativni rad s pripravnicom po završetku 2. faze",
                    "Praćenje napredovanja i osposobljenosti za samostalan rad",
                    "Praćenje i vrednovanje kvalitete provedenih aktivnosti",
                    "Povratne informacije i usmjeravanje daljnjeg razvoja",
                    "Poticanje povezivanja teorije i prakse te samostalnog usavršavanja",
                    "Praćenje vođenja dnevnika stažiranja i mape profesionalnog razvoja",
                ),
            ),
        ),
    ),
    (
        "IV. faza",
        "Priprema za stručni ispit",
        "2027-11-04",
        "2027-12-03",
        (
            (
                "Pripravnica",
                (
                    "Sistematizira stečena znanja i iskustva",
                    "Analizira vlastiti profesionalni razvoj i područja za usavršavanje",
                    "Dovršava dnevnik stažiranja i mapu profesionalnog razvoja",
                    "Priprema pisani rad i istraživački odnosno praktični rad",
                    "Proučava literaturu i propise iz programa stručnog ispita",
                    "Priprema se za pisani i usmeni dio ispita i predstavljanje rada",
                ),
            ),
            (
                "Povjerenstvo",
                (
                    "Završni konzultativni rad po završetku 3. faze",
                    "Završna evaluacija programa stažiranja",
                    "Procjena osposobljenosti za samostalan rad",
                    "Povratne informacije o rezultatima i daljnjem razvoju",
                    "Izvješće o rezultatima pripravničkog staža",
                    "Prijava za stručni ispit (najkasnije 30 dana prije ispitnog roka)",
                    "Podrška u pripremi za stručni ispit",
                ),
            ),
        ),
    ),
)
