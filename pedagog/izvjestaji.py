"""Izvješća: tekst na zaslonu, PDF, i prozor Person report."""

import os
import re
import tkinter as tk
from datetime import date, datetime
from tkinter import filedialog, messagebox, ttk

from .config import BG, CARD, TEXT
from .pomocne import broj_unosa, fmt_date, fold, hr_datum, open_file, split_people
from .unos import people_names


# Kratak tekst za stupac Status u tablici, npr. "Dijete (Rakovac – Pčelice)" ili "Roditelj".
# Razred i odjeljenje imaju đaci i stari unosi, npr. "Đak (7-2)".
def status_text(e):
    cls = " – ".join(x for x in (e.get("kindergarten", ""), e.get("group", "")) if x)
    cls = cls or "-".join(x for x in (e.get("grade", ""), e.get("section", "")) if x)
    return (e.get("status", "") + (f" ({cls})" if cls else "")).strip()


# Pravi liniju sa detaljima unosa, npr. "People: Marko, Ana · Status: Parent · Type: Meeting".
def entry_meta(e):
    bits = []
    people = split_people(e.get("person", ""))
    if people:
        bits.append(("Osobe: " if len(people) > 1 else "Osoba: ") + ", ".join(people))
    if e.get("status"):
        bits.append("Status: " + e["status"])
    if e.get("kindergarten"):
        bits.append("Vrtić: " + e["kindergarten"])
    if e.get("group"):
        bits.append("Skupina: " + e["group"])
    if e.get("grade"):
        bits.append("Razred: " + e["grade"])
    if e.get("section"):
        bits.append("Odjeljenje: " + e["section"])
    if e.get("type"):
        bits.append("Tip: " + e["type"])
    return " · ".join(bits)


# Pravi završni red izvješća: ukupan broj unosa.
def report_footer(entries):
    return "Ukupno: " + broj_unosa(len(entries))


# Sastavlja podatke za izvješće jednog dana (naslov, zaglavlje, unosi, zbir).
def day_report_data(day, entries):
    entries = sorted(entries, key=lambda e: e["time"])
    items = [
        {"when": e["time"], "title": e["title"], "meta": entry_meta(e), "notes": e.get("notes", "")} for e in entries
    ]
    return "Dnevno izvješće o radu", [hr_datum(day)], items, report_footer(entries)


# Spominje li se osoba u unosu? Gleda se svako ime iz polja Osobe posebno
# (unos sa više ljudi se nađe preko bilo kojeg od njih), a zatim naziv i bilješke.
# Moraju se naći sve upisane riječi, a kvačice se ignorišu.
def person_matches(e, terms):
    for name in split_people(e.get("person", "")):
        f = fold(name)
        if all(t in f for t in terms):
            return True
    hay = fold(" ".join([e["title"], e.get("notes", "")]))
    return all(t in hay for t in terms)


# Sastavlja podatke za izvješće po osobi: svi unosi te osobe u odabranom periodu.
def person_report_data(name, start, end, entries):
    terms = [fold(w) for w in name.split()]
    lo, hi = start or "0000-00-00", end or "9999-99-99"
    found = sorted(
        (e for e in entries if person_matches(e, terms) and lo <= e["date"] <= hi), key=lambda e: (e["date"], e["time"])
    )
    items = [
        {
            "when": f'{fmt_date(e["date"])} {e["time"]}',
            "title": e["title"],
            "meta": entry_meta(e),
            "notes": e.get("notes", ""),
        }
        for e in found
    ]
    if start or end:
        period = f"{fmt_date(start) if start else 'od početka'} – {fmt_date(end) if end else 'do danas'}"
    else:
        period = "svi datumi"
    return "Izvješće o osobi", [f"Osoba: {name}", f"Razdoblje: {period}"], items, report_footer(found)


# Pretvara podatke izvješća u običan tekst koji se prikazuje na zaslonu.
def report_text(title, header, items, footer):
    """The plain text shown on screen (same content as the PDF)."""
    out = [title, ""] + header + [""]
    for it in items:
        out.append(f'{it["when"]}   {it["title"]}')
        out.append("      " + it["meta"])
        if it["notes"]:
            out.append("      Bilješke: " + it["notes"].replace("\n", "\n             "))
        out.append("")
    if not items:
        out += ["Nema unosa.", ""]
    out.append(footer)
    return "\n".join(out)


# Font: traži font koji ima slova č, ć, š, ž, đ (prvo Arial, pa slični fontovi na Windowsu/Macu).
# Standardni PDF font (Helvetica) nema Č, Ć i Đ – pokvarila bi se u "kvadratiće" – pa se ne koristi.
# Ako nijedan font nije nađen, javlja se jasna greška umjesto pogrešnog PDF-a.
def registriraj_fontove():
    """Registrira obični, podebljani i kurzivni font za PDF; vraća nazive (obični, podebljani)."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    win = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    mac = "/System/Library/Fonts/Supplemental"
    lin = "/usr/share/fonts/truetype"
    # (mapa, obični, podebljani, kurziv, podebljani kurziv)
    candidates = [
        (win, "arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"),
        (win, "segoeui.ttf", "segoeuib.ttf", "segoeuii.ttf", "segoeuiz.ttf"),
        (win, "calibri.ttf", "calibrib.ttf", "calibrii.ttf", "calibriz.ttf"),
        (win, "tahoma.ttf", "tahomabd.ttf", "", ""),
        (win, "verdana.ttf", "verdanab.ttf", "verdanai.ttf", "verdanaz.ttf"),
        (mac, "Arial.ttf", "Arial Bold.ttf", "Arial Italic.ttf", "Arial Bold Italic.ttf"),
        (lin + "/dejavu", "DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans-Oblique.ttf", "DejaVuSans-BoldOblique.ttf"),
        (lin + "/liberation", *(f"LiberationSans-{x}.ttf" for x in ("Regular", "Bold", "Italic", "BoldItalic"))),
    ]
    font, bold = "RptFont", "RptFontBold"
    for mapa, reg, bld, kurziv, oboje in candidates:
        try:
            pdfmetrics.registerFont(TTFont(font, os.path.join(mapa, reg)))
            pdfmetrics.registerFont(TTFont(bold, os.path.join(mapa, bld)))
        except Exception:
            continue
        italic, bold_italic = "RptFontItalic", "RptFontBoldItalic"
        try:
            pdfmetrics.registerFont(TTFont(italic, os.path.join(mapa, kurziv)))
            pdfmetrics.registerFont(TTFont(bold_italic, os.path.join(mapa, oboje)))
        except Exception:
            italic, bold_italic = font, bold  # bez kurziva, ali tekst je cijeli
        pdfmetrics.registerFontFamily(font, normal=font, bold=bold, italic=italic, boldItalic=bold_italic)
        return font, bold
    raise RuntimeError(
        "Na ovom računalu nije pronađen font sa slovima Č, Ć, Ž, Š, Đ (Arial se obično instalira uz Windows)."
    )


# Pravi PDF izvješće: samo crni tekst na bijeloj pozadini. Potrebno: pip install reportlab
def build_pdf(path, title, header, items, footer):
    """Plain black-on-white text report. Needs: pip install reportlab"""
    from xml.sax.saxutils import escape

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    font, bold = registriraj_fontove()

    # Stilovi teksta – sve je crno, bez boja.
    k = colors.black
    st_title = ParagraphStyle("t", fontName=bold, fontSize=18, leading=22, textColor=k, spaceAfter=6)
    st_head = ParagraphStyle("h", fontName=font, fontSize=11, leading=15, textColor=k)
    st_cell = ParagraphStyle("c", fontName=font, fontSize=10, leading=14, textColor=k)
    st_bold = ParagraphStyle("b", parent=st_cell, fontName=bold)

    def para(text, style):
        return Paragraph(escape(text).replace("\n", "<br/>"), style)

    # Sastavljanje stranice: naslov, zaglavlje, pa tablica sa unosima.
    story = [para(title, st_title)] + [para(h, st_head) for h in header] + [Spacer(1, 12)]
    rows = []
    for it in items:
        body = [para(it["title"], st_bold), para(it["meta"], st_cell)]
        if it["notes"]:
            body.append(para("Bilješke: " + it["notes"], st_cell))
        rows.append([para(it["when"], st_cell), body])
    if rows:
        table = Table(rows, colWidths=[38 * mm, 136 * mm])
        table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOTTOMPADDING", (0, 0), (-1, -1), 10)]))
        story.append(table)
    else:
        story.append(para("Nema unosa.", st_cell))
    story += [Spacer(1, 8), para(footer, st_bold)]
    # Pravljenje PDF datoteke (A4, margine 18 mm).
    SimpleDocTemplate(
        path, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=18 * mm, bottomMargin=18 * mm, title=title
    ).build(story)


# Prozor u kojem upišete osobu i period, vidite sve unose sa tom osobom i čuvate ih kao PDF.
class PersonReportWindow(tk.Toplevel):
    """Every entry involving one person, within a date range, as a plain-text report."""

    # Gradi prozor: polje za ime, datumi "From"/"To", gumbi i prostor za izvješće.
    # Ako je ime zadano (npr. dvoklik na studenta), upisuje se u polje i izvješće se odmah prikaže.
    def __init__(self, app, name=""):
        super().__init__(app)
        self.app = app
        self.title("Izvješće o osobi")
        self.geometry("780x640")
        self.configure(bg=BG)
        entries = app.db.entries()
        names = people_names(app.db)
        self.name = tk.StringVar(value=name)
        self.start = tk.StringVar(value=min((x["date"] for x in entries), default=""))
        self.end = tk.StringVar(value=date.today().isoformat())
        self.report = None

        tk.Label(self, text="Izvješće o osobi", bg=BG, fg=TEXT, font=("Segoe UI", 18, "bold")).pack(pady=(12, 4))
        # Polja: osoba, datum od, datum do
        form = tk.Frame(self, bg=BG)
        form.pack(padx=14, pady=4)
        tk.Label(form, text="Osoba", bg=BG, fg=TEXT).grid(row=0, column=0, sticky="w", pady=4)
        cb = ttk.Combobox(form, textvariable=self.name, values=names, width=36)
        cb.grid(row=0, column=1, columnspan=3, sticky="w", pady=4)
        cb.focus_set()
        cb.bind("<Return>", lambda ev: self.show())
        tk.Label(form, text="Od (GGGG-MM-DD)", bg=BG, fg=TEXT).grid(row=1, column=0, sticky="w", pady=4)
        tk.Entry(form, textvariable=self.start, width=13, relief="flat").grid(row=1, column=1, padx=(0, 16))
        tk.Label(form, text="Do", bg=BG, fg=TEXT).grid(row=1, column=2, sticky="e", padx=(0, 6))
        tk.Entry(form, textvariable=self.end, width=13, relief="flat").grid(row=1, column=3)
        # Gumbi Show i Save as PDF
        row = tk.Frame(self, bg=BG)
        row.pack(pady=6)
        app.btn(row, "Prikaži", self.show, "#cde9dc")
        app.btn(row, "Spremi kao PDF", self.save_pdf, "#ffe6bb")
        tk.Label(
            self,
            bg=BG,
            fg=TEXT,
            text="Prazan datum znači bez ograničenja. Osoba se traži u polju Osobe, a i u tekstu unosa.",
        ).pack()
        # Prostor u kojem se prikazuje izvješće (običan tekst)
        vf = tk.Frame(self)
        vf.pack(fill="both", expand=True, padx=14, pady=10)
        sb = tk.Scrollbar(vf)
        sb.pack(side="right", fill="y")
        self.out = tk.Text(
            vf,
            wrap="word",
            bg=CARD,
            fg="black",
            relief="flat",
            padx=12,
            pady=10,
            font="TkFixedFont",
            yscrollcommand=sb.set,
            state="disabled",
        )
        self.out.pack(fill="both", expand=True)
        sb.config(command=self.out.yview)
        if name:
            self.show()

    # Provjerava unos i prikazuje izvješće na zaslonu. Vraća False ako nešto nije u redu.
    def show(self):
        name = self.name.get().strip()
        if not name:
            messagebox.showinfo("Izvješće o osobi", "Upišite ime osobe.", parent=self)
            return False
        start, end = self.start.get().strip(), self.end.get().strip()
        try:
            for d in (start, end):
                if d:
                    datetime.strptime(d, "%Y-%m-%d")
        except ValueError:
            messagebox.showerror("Pogreška", "Datume upišite kao GGGG-MM-DD ili ih ostavite praznima.", parent=self)
            return False
        self.report = person_report_data(name, start, end, self.app.db.entries())
        self.out.config(state="normal")
        self.out.delete("1.0", "end")
        self.out.insert("1.0", report_text(*self.report))
        self.out.config(state="disabled")
        return True

    # Prikazuje izvješće, pita gdje da se sačuva i pravi PDF.
    def save_pdf(self):
        if not self.show():
            return
        title, header, items, footer = self.report
        if not items:
            return messagebox.showinfo("Nema što spremiti", "Za tu osobu u tom razdoblju nema unosa.", parent=self)
        safe = re.sub(r"[^\w\-]+", "_", self.name.get().strip())
        path = filedialog.asksaveasfilename(
            parent=self,
            defaultextension=".pdf",
            filetypes=[("PDF", "*.pdf")],
            initialfile=f"Report_{safe}.pdf",
            title="Spremi izvješće o osobi",
        )
        if not path:
            return
        try:
            build_pdf(path, title, header, items, footer)
        except ImportError:
            return messagebox.showerror(
                "Nedostaje paket", "Jednom pokrenite u terminalu:\n\npip install reportlab", parent=self
            )
        except Exception as ex:
            return messagebox.showerror("PDF nije moguće spremiti", str(ex), parent=self)
        if messagebox.askyesno("Spremljeno", "Izvješće je spremljeno. Otvoriti ga sada?", parent=self):
            open_file(path)
