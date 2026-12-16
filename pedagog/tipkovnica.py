"""Ispravka greške biblioteke Tk na Windowsu: č, ć i đ upisuju se kao è, æ i ð.

Windows šalje Tk-u slovo kao bajt u kodnoj stranici rasporeda tipkovnice (hrvatski: cp1250), a Tk ga ponekad
pročita kao cp1252 (npr. ako je pri pokretanju bio uključen engleski raspored)."""

import sys

# Klase polja u koja se piše. Svaka u Tk-u ima svoju radnju za <Key>, koja upisuje znak %A.
KLASE = ("Entry", "Text", "Spinbox", "TEntry", "TCombobox", "TSpinbox")


def kodna_stranica():
    """Kodna stranica trenutnog rasporeda tipkovnice, npr. "cp1250" (samo Windows)."""
    import ctypes

    raspored = ctypes.windll.user32.GetKeyboardLayout
    raspored.restype = ctypes.c_void_p
    jezik = (raspored(0) or 0) & 0xFFFF
    cp = ctypes.c_uint32(0)
    # LOCALE_IDEFAULTANSICODEPAGE | LOCALE_RETURN_NUMBER
    if not ctypes.windll.kernel32.GetLocaleInfoW(jezik, 0x1004 | 0x20000000, ctypes.byref(cp), 2):
        return "cp1252"
    return f"cp{cp.value}"


def ispravi(znak, stranica):
    """Znak koji je Tk krivo pročitao kao cp1252 -> pravi znak. Ispravan znak ostaje isti: č, ć i đ u cp1252 ne
    postoje, a slova zajednička objema stranicama (š, ž, ö, é...) u njima imaju isti bajt."""
    try:
        return znak.encode("cp1252").decode(stranica)
    except (UnicodeError, LookupError):
        return znak


def krivo_upisano(tekst):
    """Kako bi tekst izgledao upisan uz tu grešku (za lozinke postavljene prije ispravke)."""
    return tekst.translate(str.maketrans("čćđČĆĐ", "èæðÈÆÐ"))


def ispravi_unos(root, stranica=kodna_stranica):
    """Svakom polju za unos podmeće ispravljeni znak. Poziva se jednom, prije prvog prozora."""
    if sys.platform != "win32":
        return

    def znak(z):
        return z if z.isascii() else ispravi(z, stranica())

    naredba = root.register(znak)
    for klasa in KLASE:
        radnja = str(root.tk.call("bind", klasa, "<Key>"))
        if "%A" in radnja and naredba not in radnja:
            root.tk.call("bind", klasa, "<Key>", radnja.replace("%A", f"[{naredba} %A]"))
