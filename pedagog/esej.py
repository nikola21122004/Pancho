"""Ogledni esej: polje za tekst s oblikovanjem te izvoz u PDF i Word.

Svaki znak u polju ima točno jednu Tk oznaku "s:" + stil. Stil je kratak zapis, npr. "bi14": slova b (podebljano),
i (kurziv), u (podcrtano), h (podnaslov), zatim veličina slova ako nije zadana. Prazan stil je običan tekst.
U bazi je tekst spremljen zasebno, a uz njega popis [od, do, stil] (mjesta su brojevi znakova)."""

import re
import tkinter as tk
import zipfile
from xml.sax.saxutils import escape

from . import stil as stil_prozora

VELICINE = (10, 11, 12, 14, 16, 18, 20, 24)
VELICINA, VELICINA_PODNASLOVA = 12, 16
KORAK_MS = 700  # toliko se pisanja najviše poništi jednim Ctrl+Z
NAJVISE_KORAKA = 200


# ----------------------------------------------------------------------
# Stil
# ----------------------------------------------------------------------
def rastavi(stil):
    """"bi14" -> ({"b", "i"}, 14); bez veličine je drugi član None."""
    slova, broj = re.fullmatch(r"([biuh]*)(\d*)", stil).groups()
    return set(slova), int(broj) if broj else None


def sastavi(slova, velicina):
    return "".join(x for x in "biuh" if x in slova) + (str(velicina) if velicina else "")


def izgled(stil):
    """(podebljano, kurziv, podcrtano, veličina) kako se stil prikazuje."""
    slova, v = rastavi(stil)
    return bool(slova & {"b", "h"}), "i" in slova, "u" in slova, v or (VELICINA_PODNASLOVA if "h" in slova else VELICINA)


def dijelovi(tekst, oblik):
    """Tekst i popis [od, do, stil] -> [(dio teksta, stil), ...]."""
    out, mjesto = [], 0
    for od, do, stil in oblik:
        if od > mjesto:
            out.append((tekst[mjesto:od], ""))
        out.append((tekst[od:do], stil))
        mjesto = do
    out.append((tekst[mjesto:], ""))
    return [d for d in out if d[0]]


def odlomci(tekst, oblik):
    """Za izvoz: svaki redak teksta je odlomak -> [[(dio, stil), ...], ...]."""
    out = [[]]
    for dio, stil in dijelovi(tekst, oblik):
        prvi, *ostali = dio.split("\n")
        if prvi:
            out[-1].append((prvi, stil))
        out += [[(x, stil)] if x else [] for x in ostali]
    return out


# ----------------------------------------------------------------------
# Polje za pisanje
# ----------------------------------------------------------------------
class OblikovanoPolje(tk.Text):
    """Text s oblikovanjem. Nakon pomaka kursora i promjene stila javlja događaj <<Stil>>."""

    # Svako upisivanje (tipkovnica, lijepljenje) ide kroz Tcl naredbu polja, pa se ovdje novom tekstu dodaje
    # trenutni stil. Tk inače novi tekst na kraju podebljanog dijela ne bi podebljao.
    _POSREDNIK = """
        rename %(w)s %(w)s_pravi
        proc %(w)s {args} {
            set upis [expr {[lindex $args 0] eq "insert" && [llength $args] == 3}]
            if {$upis} { lappend args $::stil_pisanja(%(w)s) }
            set r [uplevel 1 [linsert $args 0 %(w)s_pravi]]
            if {$upis} {
                event generate %(w)s <<Upisano>>
            } elseif {[lindex $args 0] eq "delete" || [lrange $args 0 2] eq "mark set insert"} {
                event generate %(w)s <<Pomak>>
            }
            return $r
        }
    """

    def __init__(self, parent, **kw):
        super().__init__(parent, **{"exportselection": False, "undo": False, **kw})
        self._gotove, self._ucitava = set(), False
        self._koraci, self._korak, self._tajmer = [], 0, None
        self.stil = ""
        self._postavi_stil("")
        self.tk.eval(self._POSREDNIK % {"w": self._w})
        self.bind("<<Upisano>>", self._na_upis)
        self.bind("<<Pomak>>", self._na_pomak)
        self.bind("<<Undo>>", lambda e: self.vrati(-1))
        self.bind("<<Redo>>", lambda e: self.vrati(1))
        self.postavi("", [])

    def destroy(self):
        if self._tajmer is not None:
            self.after_cancel(self._tajmer)
            self._tajmer = None
        ime = self._w
        super().destroy()
        self.tk.eval(f"catch {{rename {ime} {{}}}}; unset -nocomplain ::stil_pisanja({ime})")

    # ------------------------------------------------------------------ stil
    def _oznaka(self, stil):
        oznaka = "s:" + stil
        if stil not in self._gotove:
            b, i, u, v = izgled(stil)
            font = (stil_prozora.FONT_TEKST[0], v, *(["bold"] if b else []), *(["italic"] if i else []))
            razmak = 8 if "h" in rastavi(stil)[0] else 0
            self.tag_configure(oznaka, font=font, underline=u, spacing1=razmak, spacing3=razmak // 2)
            self.tag_raise("sel")
            self._gotove.add(stil)
        return oznaka

    def _postavi_stil(self, stil):
        self.stil = stil
        self.tk.globalsetvar(f"stil_pisanja({self._w})", self._oznaka(stil))
        self.event_generate("<<Stil>>")

    def _stil_na(self, mjesto):
        return next((t[2:] for t in self.tag_names(mjesto) if t.startswith("s:")), "")

    def _na_upis(self, _e):
        # iza podnaslova (Enter) piše se običan tekst
        if "h" in rastavi(self.stil)[0] and self.get("insert-1c") == "\n":
            self._postavi_stil("")
        self._zakazi()

    def _na_pomak(self, _e):
        if self._ucitava:
            return
        # kao u Wordu: piše se stilom znaka ispred kursora, a na početku retka stilom prvog znaka
        pocetak = self.compare("insert", "==", "insert linestart")
        prazan = pocetak and self.compare("insert", "==", "insert lineend")
        self._postavi_stil("" if prazan else self._stil_na("insert" if pocetak else "insert-1c"))
        self._zakazi()

    def _rasponi(self, od, do):
        """Dijelovi s istim stilom između dva mjesta: (od, do, stil)."""
        out, mjesto = [], self.index(od)
        while self.compare(mjesto, "<", do):
            stil = self._stil_na(mjesto)
            r = self.tag_prevrange("s:" + stil, f"{mjesto}+1c")
            kraj = r[1] if r and self.compare(r[1], ">", mjesto) else self.index(f"{mjesto}+1c")
            if self.compare(kraj, ">", do):
                kraj = self.index(do)
            out.append((mjesto, kraj, stil))
            mjesto = kraj
        return out

    def _primijeni(self, promjena, redci=False):
        """Mijenja stil označenog teksta (ili cijelih redaka), a bez označenog teksta stil daljnjeg pisanja."""
        self._zabiljezi()
        oznaceno = self.tag_ranges("sel")
        od, do = (str(x) for x in oznaceno[:2]) if oznaceno else ("insert", "insert")
        if redci:
            if oznaceno and self.compare(do, "==", f"{do} linestart"):
                do = self.index(f"{do}-1c")  # označen je cijeli redak: sljedeći ne pripada izboru
            od, do = self.index(f"{od} linestart"), self.index(f"{do} lineend")
        if self.compare(do, ">", "end-1c"):
            do = self.index("end-1c")
        for a, b, stil in self._rasponi(od, do):
            self.tag_remove("s:" + stil, a, b)
            self.tag_add(self._oznaka(promjena(stil)), a, b)
        self._postavi_stil(promjena(self.stil))
        self._zabiljezi()

    def ima(self, slovo):
        """Je li označeni tekst (cijeli) ili mjesto kursora podebljano, kurziv..."""
        oznaceno = self.tag_ranges("sel")
        stilovi = [s for _a, _b, s in self._rasponi(*map(str, oznaceno[:2]))] if oznaceno else [self.stil]
        return all(slovo in rastavi(s)[0] for s in stilovi)

    def prebaci(self, slovo):
        """Uključuje ili isključuje b, i, u ili h (podnaslov vrijedi za cijeli redak)."""
        ukljuci = not self.ima(slovo)

        def promjena(stil):
            slova, v = rastavi(stil)
            return sastavi(slova | {slovo} if ukljuci else slova - {slovo}, v)

        self._primijeni(promjena, redci=slovo == "h")

    def velicina(self, v):
        def promjena(stil):
            slova, _v = rastavi(stil)
            return sastavi(slova, None if v == izgled(sastavi(slova, None))[3] else v)

        self._primijeni(promjena)

    def ocisti(self):
        self._primijeni(lambda _s: "")

    # ------------------------------------------------------------------ sadržaj
    def uzmi(self):
        """(tekst, [[od, do, stil], ...])"""
        tekst, oblik, stil, mjesto = [], [], "", 0
        for vrsta, x, _gdje in self.dump("1.0", "end-1c", text=True, tag=True):
            if vrsta == "text":
                if stil and oblik and oblik[-1][1:] == [mjesto, stil]:
                    oblik[-1][1] += len(x)
                elif stil:
                    oblik.append([mjesto, mjesto + len(x), stil])
                tekst.append(x)
                mjesto += len(x)
            elif x.startswith("s:"):
                if vrsta == "tagon":
                    stil = x[2:]
                elif x[2:] == stil:
                    stil = ""
        return "".join(tekst), oblik

    def _upisi(self, tekst, oblik):
        self._ucitava = True
        self.delete("1.0", "end")
        for dio, stil in dijelovi(tekst, oblik):
            self.insert("end", dio, self._oznaka(stil))
        self._ucitava = False

    def postavi(self, tekst, oblik):
        """Učitava drugi tekst; poništavanje kreće ispočetka."""
        self._upisi(tekst, oblik)
        self.mark_set("insert", "1.0")
        self._koraci, self._korak = [(self.uzmi(), "1.0")], 0

    # ------------------------------------------------------------------ poništavanje
    # Tk pri poništavanju vraća samo tekst, bez oblikovanja, pa se ovdje pamte cijela stanja.
    def _zakazi(self):
        if self._tajmer is None:
            self._tajmer = self.after(KORAK_MS, self._zabiljezi)

    def _zabiljezi(self):
        if self._tajmer is not None:
            self.after_cancel(self._tajmer)
            self._tajmer = None
        stanje = self.uzmi()
        if stanje != self._koraci[self._korak][0]:
            self._koraci[self._korak + 1 :] = [(stanje, self.index("insert"))]
            self._koraci = self._koraci[-NAJVISE_KORAKA:]
            self._korak = len(self._koraci) - 1

    def vrati(self, smjer):
        self._zabiljezi()
        if 0 <= self._korak + smjer < len(self._koraci):
            self._korak += smjer
            (tekst, oblik), kursor = self._koraci[self._korak]
            self._upisi(tekst, oblik)
            self.mark_set("insert", kursor)
            self.see("insert")
        return "break"


# ----------------------------------------------------------------------
# Izvoz
# ----------------------------------------------------------------------
def _bez_kontrolnih(tekst):
    """Znakovi koji u XML-u nisu dopušteni (npr. zalijepljeni iz drugog programa) pokvarili bi dokument."""
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", tekst)


def _je_podnaslov(odlomak):
    return bool(odlomak) and "h" in rastavi(odlomak[0][1])[0]


def u_pdf(putanja, tema, tekst, oblik):
    """Potrebno: pip install reportlab"""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    from .izvjestaji import registriraj_fontove

    font, bold = registriraj_fontove()

    def dio_u_xml(dio, stil):
        b, i, u, v = izgled(stil)
        x = escape(_bez_kontrolnih(dio)).replace("\t", "\u00a0" * 4)
        for ukljuceno, oznaka in ((b, "b"), (i, "i"), (u, "u")):
            x = f"<{oznaka}>{x}</{oznaka}>" if ukljuceno else x
        return f'<font size="{v}">{x}</font>'

    prica = []
    if tema:
        naslov = ParagraphStyle("naslov", fontName=bold, fontSize=20, leading=25, spaceAfter=14)
        prica.append(Paragraph(escape(_bez_kontrolnih(tema)), naslov))
    for o in odlomci(tekst, oblik):
        if not "".join(d for d, _s in o).strip():
            prica.append(Spacer(1, VELICINA))
            continue
        v = max(izgled(s)[3] for _d, s in o)
        podnaslov = _je_podnaslov(o)
        stil = ParagraphStyle(
            "odlomak", fontName=font, fontSize=v, leading=v * 1.4, spaceBefore=8 if podnaslov else 0, spaceAfter=4,
            keepWithNext=podnaslov,
        )  # fmt: skip
        prica.append(Paragraph("".join(dio_u_xml(*d) for d in o), stil))
    rub = 25 * mm
    SimpleDocTemplate(
        putanja, pagesize=A4, leftMargin=rub, rightMargin=rub, topMargin=rub, bottomMargin=rub, title=tema
    ).build(prica or [Spacer(1, 1)])


_W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
_XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_PAKET = "http://schemas.openxmlformats.org/package/2006"
_VEZE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_VRSTA = "application/vnd.openxmlformats-officedocument.wordprocessingml"


def u_word(putanja, tema, tekst, oblik):
    """Word dokument bez dodatnih paketa: .docx je zip s nekoliko XML datoteka."""

    def dio_u_xml(dio, stil):
        b, i, u, v = izgled(stil)
        osobine = ("<w:b/>" if b else "") + ("<w:i/>" if i else "") + f'<w:sz w:val="{2 * v}"/>'
        osobine += '<w:u w:val="single"/>' if u else ""
        komadi = [f'<w:t xml:space="preserve">{escape(x)}</w:t>' if x else "" for x in _bez_kontrolnih(dio).split("\t")]
        return f"<w:r><w:rPr>{osobine}</w:rPr>{'<w:tab/>'.join(komadi)}</w:r>"

    def odlomak(sadrzaj, stil=""):
        osobine = f'<w:pPr><w:pStyle w:val="{stil}"/></w:pPr>' if stil else ""
        return f"<w:p>{osobine}{sadrzaj}</w:p>"

    tijelo = ""
    if tema:
        tijelo += odlomak(f'<w:r><w:t xml:space="preserve">{escape(_bez_kontrolnih(tema))}</w:t></w:r>', "Title")
    for o in odlomci(tekst, oblik):
        tijelo += odlomak("".join(dio_u_xml(*d) for d in o), "Heading1" if _je_podnaslov(o) else "")

    def stil(kljuc, naziv, osobine, odl="", zadani=False):
        temelj = "" if zadani else '<w:basedOn w:val="Normal"/><w:next w:val="Normal"/>'
        oznaka = 'w:type="paragraph"' + (' w:default="1"' if zadani else "")
        return (
            f'<w:style {oznaka} w:styleId="{kljuc}">'
            f'<w:name w:val="{naziv}"/>{temelj}<w:qFormat/><w:pPr>{odl}</w:pPr><w:rPr>{osobine}</w:rPr></w:style>'
        )

    font = '<w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:eastAsia="Arial" w:cs="Arial"/>'
    stilovi = (
        stil("Normal", "Normal", f'{font}<w:sz w:val="{2 * VELICINA}"/><w:lang w:val="hr-HR"/>',
             '<w:spacing w:after="80" w:line="300" w:lineRule="auto"/>', zadani=True)
        + stil("Title", "Title", '<w:b/><w:sz w:val="40"/>', '<w:spacing w:after="280"/>')
        + stil("Heading1", "heading 1", f'<w:b/><w:sz w:val="{2 * VELICINA_PODNASLOVA}"/>',
               '<w:keepNext/><w:spacing w:before="200" w:after="80"/><w:outlineLvl w:val="0"/>')
    )  # fmt: skip
    stranica = (
        '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1418" w:right="1418" w:bottom="1418" '
        'w:left="1418" w:header="708" w:footer="708" w:gutter="0"/></w:sectPr>'
    )
    datoteke = {
        "[Content_Types].xml": f'<Types xmlns="{_PAKET}/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        f'<Override PartName="/word/document.xml" ContentType="{_VRSTA}.document.main+xml"/>'
        f'<Override PartName="/word/styles.xml" ContentType="{_VRSTA}.styles+xml"/></Types>',
        "_rels/.rels": f'<Relationships xmlns="{_PAKET}/relationships">'
        f'<Relationship Id="rId1" Type="{_VEZE}/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/_rels/document.xml.rels": f'<Relationships xmlns="{_PAKET}/relationships">'
        f'<Relationship Id="rId1" Type="{_VEZE}/styles" Target="styles.xml"/></Relationships>',
        "word/document.xml": f"<w:document {_W}><w:body>{tijelo}{stranica}</w:body></w:document>",
        "word/styles.xml": f"<w:styles {_W}>{stilovi}</w:styles>",
    }
    with zipfile.ZipFile(putanja, "w", zipfile.ZIP_DEFLATED) as z:
        for ime, xml in datoteke.items():
            z.writestr(ime, _XML + xml)
