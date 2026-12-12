"""Zakoni i pravilnici: učitavanje (PDF, DOCX, TXT) i pretraga teksta."""

import json
import os
import re
import tkinter as tk
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from datetime import date
from tkinter import filedialog, messagebox, ttk

from .config import BG, CARD, LAWS_FILE, SEL, TEXT
from .pomocne import find_hits, fold, parse_terms

try:  # potreban samo za učitavanje PDF datoteka; bez njega aplikacija i dalje radi
    import pypdf
except ImportError:
    pypdf = None


# Čita tekst iz datoteke: TXT/MD (običan tekst), DOCX (Word) ili PDF (preko pypdf).
# Ako je tip datoteke nepoznat, javlja grešku.
def extract_text(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".txt", ".md"):
        with open(path, "rb") as f:
            raw = f.read()
        for enc in ("utf-8-sig", "cp1250", "cp1252"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            text = raw.decode("utf-8", "replace")
    elif ext == ".docx":
        with zipfile.ZipFile(path) as z:
            root = ET.fromstring(z.read("word/document.xml"))
        ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        paras = []
        for p in root.iter(ns + "p"):
            parts = []
            for el in p.iter():
                if el.tag == ns + "t":
                    parts.append(el.text or "")
                elif el.tag in (ns + "tab", ns + "br"):
                    parts.append(" ")
            paras.append("".join(parts))
        text = "\n".join(paras)
    elif ext == ".pdf":
        if pypdf is None:
            raise ImportError("pypdf")
        text = "\n".join((pg.extract_text() or "") for pg in pypdf.PdfReader(path).pages)
    else:
        raise ValueError("Nepodržana vrsta datoteke. Koristite PDF, DOCX ili TXT.")
    # NFC: slovo sa kvačicom koje je u datoteci rastavljeno na "c" + kvačicu spaja se u jedno slovo (č),
    # da pretraga radi. Novi redovi se ujednačavaju.
    return unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", ""))


# Učitava listu spremljenih zakona i pravilnika (prazna lista ako datoteka ne postoji).
def load_laws():
    try:
        with open(LAWS_FILE, encoding="utf-8") as f:
            docs = json.load(f)
    except Exception:
        return []
    # samo ispravni zapisi; neispravna datoteka bi inače srušila prozor pri prikazu liste
    if not isinstance(docs, list):
        return []
    return [d for d in docs if isinstance(d, dict) and isinstance(d.get("name"), str) and isinstance(d.get("text"), str)]


# Prozor za učitavanje zakona/pravilnika (PDF, DOCX, TXT) i pretragu teksta u njima.
class LawsWindow(tk.Toplevel):
    """Separate window: import laws/regulations and search inside them."""

    # Učitava spremljene dokumente i gradi prozor.
    def __init__(self, master):
        super().__init__(master)
        self.title("Zakoni i pravilnici")
        self.geometry("1040x660")
        self.configure(bg=BG)
        self.docs = load_laws()
        self.results, self.terms, self.cache = [], [], {}
        self.query = tk.StringVar()
        self.only_sel = tk.BooleanVar(value=False)
        self.build()
        self.refresh_docs()

    # Čuva tekst svih dokumenata u pedagog_asistent_laws.json.
    # Upis ide preko privremene datoteke: ako se program prekine usred upisa, stara datoteka ostaje cijela.
    def save(self):
        tmp = LAWS_FILE + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.docs, f, ensure_ascii=False)
            os.replace(tmp, LAWS_FILE)
        except OSError as exc:
            messagebox.showerror("Zakoni i pravilnici", f"Promjene nije moguće spremiti.\n\n{exc}", parent=self)

    # Gradi izgled: gore pretraga, lijevo lista dokumenata, desno rezultati i tekst.
    def build(self):
        btn = self.master.btn
        tk.Label(self, text="Zakoni i pravilnici", bg=BG, fg=TEXT, font=("Segoe UI", 18, "bold")).pack(pady=(12, 4))
        # Gornja traka: polje za pretragu, gumb Search, "Only selected document"
        top = tk.Frame(self, bg=BG)
        top.pack(fill="x", padx=14, pady=4)
        e = tk.Entry(top, textvariable=self.query, relief="flat", font=("Segoe UI", 11))
        e.pack(side="left", fill="x", expand=True, padx=(0, 6), ipady=4)
        e.bind("<Return>", lambda ev: self.search())
        e.focus_set()
        btn(top, "Traži", self.search, "#fcdce1")
        tk.Checkbutton(
            top,
            text="Samo odabrani dokument",
            variable=self.only_sel,
            bg=BG,
            fg=TEXT,
            activebackground=BG,
            selectcolor=CARD,
        ).pack(side="left", padx=8)

        # Ispod: lijeva i desna strana
        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=14, pady=6)
        # Lijeva strana: lista dokumenata i gumbi za dodavanje/uklanjanje
        left = tk.Frame(body, bg=BG)
        left.pack(side="left", fill="y")
        tk.Label(left, text="Dokumenti", bg=BG, fg=TEXT, font=("Segoe UI", 10, "bold")).pack(anchor="w")
        self.lb = tk.Listbox(
            left,
            width=30,
            relief="flat",
            bg=CARD,
            fg=TEXT,
            selectbackground=SEL,
            selectforeground=TEXT,
            exportselection=False,
            activestyle="none",
            font=("Segoe UI", 10),
        )
        self.lb.pack(fill="y", expand=True, pady=4)
        self.lb.bind("<<ListboxSelect>>", self.on_doc)
        for text, cmd, color in (
            ("+ Dodaj datoteke…", self.add_files, "#cde9dc"),
            ("Ukloni odabrano", self.remove_doc, "#fcdce1"),
        ):
            row = tk.Frame(left, bg=BG)
            row.pack(pady=2)
            btn(row, text, cmd, color)

        # Desna strana: lista pronađenih mjesta (gore) i tekst dokumenta (dolje)
        right = tk.Frame(body, bg=BG)
        right.pack(side="left", fill="both", expand=True, padx=(10, 0))
        self.status = tk.Label(
            right,
            bg=BG,
            fg=TEXT,
            anchor="w",
            text="Dodajte dokumente pa pretražujte. Točnu frazu upišite pod navodnicima.",
        )
        self.status.pack(fill="x")
        self.res = ttk.Treeview(right, columns=("doc", "text"), show="headings", height=8, selectmode="browse")
        self.res.heading("doc", anchor="w", text="Dokument")
        self.res.heading("text", anchor="w", text="Pronađeni tekst")
        self.res.column("doc", width=200, anchor="w")
        self.res.column("text", width=560, anchor="w")
        self.res.pack(fill="x", pady=4)
        self.res.bind("<<TreeviewSelect>>", self.on_result)

        # Tekst dokumenta sa klizačem
        vf = tk.Frame(right)
        vf.pack(fill="both", expand=True)
        sb = tk.Scrollbar(vf)
        sb.pack(side="right", fill="y")
        self.view = tk.Text(
            vf,
            wrap="word",
            bg=CARD,
            fg=TEXT,
            relief="flat",
            padx=10,
            pady=8,
            font=("Segoe UI", 11),
            yscrollcommand=sb.set,
            state="disabled",
        )
        self.view.pack(fill="both", expand=True)
        sb.config(command=self.view.yview)
        self.view.tag_configure("hit", background="#ffe6bb")
        self.view.tag_configure("cur", background="#f3a6c8")

    # Ponovno puni listu dokumenata sa lijeve strane i briše stare rezultate.
    def refresh_docs(self):
        self.lb.delete(0, "end")
        for d in self.docs:
            self.lb.insert("end", d["name"])
        self.res.delete(*self.res.get_children())
        self.results = []

    # Vraća redni broj dokumenta označenog u listi (ili None).
    def sel_index(self):
        s = self.lb.curselection()
        return s[0] if s else None

    # Gumb "+ Dodaj datoteke…": bira datoteke, vadi iz njih tekst i čuva ga.
    # Datoteke koje se ne mogu pročitati se preskaču, a na kraju se prikaže popis problema.
    def add_files(self):
        paths = filedialog.askopenfilenames(
            parent=self,
            title="Odaberite zakone / pravilnike",
            filetypes=[("Dokumenti", "*.pdf *.docx *.txt *.md"), ("Sve datoteke", "*.*")],
        )
        if not paths:
            return
        problems = []
        for p in paths:
            name = os.path.basename(p)
            try:
                text = extract_text(p)
            except ImportError:
                problems.append(f"{name}: za PDF datoteke jednom instalirajte paket:  pip install pypdf")
                continue
            except Exception as ex:
                problems.append(f"{name}: {ex}")
                continue
            if not text.strip():
                problems.append(f"{name}: tekst nije pronađen (skenirani PDF ili slika ne mogu se pretraživati).")
                continue
            self.docs = [d for d in self.docs if d["name"] != name]
            self.docs.append({"name": name, "text": text, "added": date.today().isoformat()})
        self.docs.sort(key=lambda d: d["name"].lower())
        self.cache = {}
        self.save()
        self.refresh_docs()
        if problems:
            messagebox.showwarning("Neke datoteke su preskočene", "\n\n".join(problems), parent=self)

    # Briše označeni dokument iz aplikacije (izvorna datoteka na računalu ostaje).
    def remove_doc(self):
        i = self.sel_index()
        if i is None:
            return messagebox.showinfo("Uklanjanje", "Prvo odaberite dokument na popisu.", parent=self)
        if messagebox.askyesno("Uklanjanje", f"Ukloniti '{self.docs[i]['name']}' iz aplikacije?", parent=self):
            del self.docs[i]
            self.cache = {}
            self.save()
            self.refresh_docs()
            self.view.config(state="normal")
            self.view.delete("1.0", "end")
            self.view.config(state="disabled")

    # Vraća "uporedivu" verziju teksta dokumenta (bez kvačica). Pamti se da se ne računa svaki put.
    def folded(self, i):
        d = self.docs[i]
        key = (d["name"], len(d["text"]))
        if key not in self.cache:
            self.cache[key] = fold(d["text"])
        return self.cache[key]

    # Prikazuje tekst dokumenta i boji tražene riječi; ako je zadata pozicija, skače na nju.
    def show_doc(self, i, pos=None):
        text = self.docs[i]["text"]
        v = self.view
        v.config(state="normal")
        v.delete("1.0", "end")
        v.insert("1.0", text)
        # Žuto označi sve tražene riječi
        if self.terms:
            f = self.folded(i)
            for t in self.terms:
                for m in re.finditer(re.escape(t), f):
                    v.tag_add("hit", f"1.0+{m.start()}c", f"1.0+{m.end()}c")
        # Roze označi odabrano mjesto i pomjeri tekst do njega
        if pos is not None:
            v.tag_add("cur", f"1.0+{pos}c", f"1.0+{pos + len(self.terms[0])}c")
            v.yview(v.index(f"1.0+{pos}c linestart -3 lines"))
        else:
            v.yview("1.0")
        v.config(state="disabled")

    # Klik na dokument u listi: prikaži njegov tekst.
    def on_doc(self, _=None):
        i = self.sel_index()
        if i is not None:
            self.show_doc(i)

    # Klik na rezultat: otvori dokument na tom mjestu.
    def on_result(self, _=None):
        sel = self.res.selection()
        if sel:
            i, pos = self.results[int(sel[0])]
            self.show_doc(i, pos)

    # Pretraga: nalazi sva mjesta gdje su tražene riječi i puni listu rezultata (najviše 300).
    def search(self):
        terms = parse_terms(self.query.get())
        if not terms:
            return
        if not self.docs:
            return messagebox.showinfo("Pretraga", "Prvo dodajte dokument (+ Dodaj datoteke…).", parent=self)
        self.terms = terms
        sel = self.sel_index()
        indexes = [sel] if (self.only_sel.get() and sel is not None) else range(len(self.docs))
        self.res.delete(*self.res.get_children())
        self.results = []
        for i in indexes:
            text = self.docs[i]["text"]
            # Svako pronađeno mjesto postaje jedan red u rezultatima
            for pos in find_hits(self.folded(i), terms):
                if len(self.results) >= 300:
                    break
                # Kratak isječak teksta oko pronađenog mjesta
                snippet = " ".join(text[max(0, pos - 70) : pos + 160].split())
                self.res.insert(
                    "", "end", iid=str(len(self.results)), values=(self.docs[i]["name"], "… " + snippet + " …")
                )
                self.results.append((i, pos))
        n = len(self.results)
        self.status.config(
            text=f"Pronađeno rezultata: {n}"
            + (" (prikazano prvih 300)" if n >= 300 else "")
            + ". Kliknite rezultat da ga vidite u dokumentu."
        )
        if n:
            self.res.selection_set("0")
