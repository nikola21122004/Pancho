"""Prijava, lozinka, ključ za oporavak i šifriranje (Fernet + scrypt)."""

import base64
import hashlib
import json
import os
import re
import secrets
import shutil
import sys
import tkinter as tk
from datetime import datetime
from tkinter import messagebox

from .config import (
    AUTO_BACKUP_DIR,
    BG,
    CARD,
    DB_FILE,
    MIN_PASSWORD_LEN,
    SECURITY_FILE,
    TEXT,
    int_setting,
    read_app_settings,
)

# Za šifriranje je potreban paket:  pip install cryptography
try:
    from cryptography.fernet import Fernet
except ImportError:
    Fernet = None


def _password_key(password, salt):
    """Spori password-derived key (scrypt), pogodan za zaštitu lokalne aplikacije."""
    raw = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return base64.urlsafe_b64encode(raw)


def _require_crypto():
    if Fernet is None:
        raise RuntimeError("Nedostaje sigurnosni paket. Pokrenite: pip install cryptography")


def _read_security():
    if not os.path.exists(SECURITY_FILE):
        return None
    with open(SECURITY_FILE, encoding="utf-8") as f:
        return json.load(f)


def _ispravna_sigurnost(putanja):
    """Je li datoteka čitljiva i ima li sve što je potrebno za prijavu."""
    try:
        with open(putanja, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and all(
        isinstance(data.get(k), str) for k in ("username", "salt", "password_verifier", "wrapped_data_key")
    )


def osiguraj_sigurnosnu_datoteku():
    """Poziva se prije prijave. Ako je sigurnosna datoteka oštećena, ili je nema a dnevnik postoji, vraća zadnju
    ispravnu iz automatskih kopija (ključ podataka se ne mijenja, pa ona otvara dnevnik). Vraća True ako je vraćena.

    Novi račun se tada ne smije ponuditi: dobio bi novi ključ, a postojeći dnevnik se njime ne može otvoriti."""
    postoji = os.path.exists(SECURITY_FILE)
    if postoji:
        try:
            with open(SECURITY_FILE, "rb"):
                pass
        except OSError as exc:  # npr. antivirus drži datoteku: nije oštećena, pa se ne dira
            raise RuntimeError(f"Podatke za prijavu trenutno nije moguće pročitati. Pokušajte ponovno.\n\n{exc}") from None
        if _ispravna_sigurnost(SECURITY_FILE):
            return False
    elif not os.path.exists(DB_FILE):
        return False  # prvo pokretanje
    ime = os.path.basename(SECURITY_FILE)
    try:
        kopije = sorted((x for x in os.listdir(AUTO_BACKUP_DIR) if x.endswith("_" + ime)), reverse=True)
    except OSError:
        kopije = []
    for kopija in kopije:  # vremenska oznaka je na početku imena, pa je prva najnovija
        putanja = os.path.join(AUTO_BACKUP_DIR, kopija)
        if not _ispravna_sigurnost(putanja):
            continue
        try:
            if postoji:
                shutil.copy2(SECURITY_FILE, f"{SECURITY_FILE}.osteceno_{datetime.now():%Y%m%d_%H%M%S}.bak")
            shutil.copy2(putanja, SECURITY_FILE + ".tmp")
            os.replace(SECURITY_FILE + ".tmp", SECURITY_FILE)
        except OSError as exc:
            raise RuntimeError(f"Podatke za prijavu nije moguće vratiti iz kopije.\n\n{exc}") from None
        return True
    raise RuntimeError(
        f"Datoteka s podacima za prijavu {'je oštećena' if postoji else 'nedostaje'}, a ispravne automatske kopije nema.\n\n"
        f"Vaš dnevnik nije izbrisan. Iz ručne sigurnosne kopije vratite datoteku\n{ime}\nu mapu\n"
        f"{os.path.dirname(SECURITY_FILE)}\npa ponovno pokrenite aplikaciju."
    )


def isto_ime(a, b):
    """Ime je samo oznaka lokalnog računa (podatke štiti lozinka), pa velika i mala slova nisu važna."""
    return (a or "").strip().casefold() == (b or "").strip().casefold()


def _write_security(obj):
    tmp = SECURITY_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2)
    os.replace(tmp, SECURITY_FILE)
    if sys.platform != "win32":
        try:
            os.chmod(SECURITY_FILE, 0o600)
        except OSError:
            pass


def _b64(raw):
    return base64.b64encode(raw).decode("ascii")


def new_recovery_key():
    """Ključ za oporavak: 160 nasumičnih bitova, ispisan kao XXXX-XXXX-... (32 znaka)."""
    raw = base64.b32encode(secrets.token_bytes(20)).decode("ascii")
    return "-".join(raw[i : i + 4] for i in range(0, len(raw), 4))


def _clean_recovery_key(text):
    # 0 i 8 se u ključu nikad ne pojavljuju: prepisani su krivo umjesto O i B
    return re.sub(r"[^A-Z2-7]", "", (text or "").upper().replace("0", "O").replace("8", "B"))


def _wrap_for_password(data_key, password):
    """Zaključa ključ za podatke lozinkom (novi salt svaki put)."""
    salt = secrets.token_bytes(16)
    derived = _password_key(password, salt)
    return {
        "salt": _b64(salt),
        "password_verifier": hashlib.sha256(derived).hexdigest(),
        "wrapped_data_key": Fernet(derived).encrypt(data_key).decode("ascii"),
    }


def _wrap_for_recovery(data_key, recovery_key):
    """Zaključa isti ključ za podatke i ključem za oporavak."""
    salt = secrets.token_bytes(16)
    derived = _password_key(_clean_recovery_key(recovery_key), salt)
    return {"recovery_salt": _b64(salt), "recovery_wrapped_key": Fernet(derived).encrypt(data_key).decode("ascii")}


def verify_password(security, password):
    try:
        derived = _password_key(password, base64.b64decode(security["salt"]))
        return secrets.compare_digest(hashlib.sha256(derived).hexdigest(), security.get("password_verifier", ""))
    except Exception:
        return False


def unwrap_with_recovery(security, recovery_key):
    """Vraća ključ za podatke ili baca grešku ako je ključ za oporavak pogrešan."""
    derived = _password_key(_clean_recovery_key(recovery_key), base64.b64decode(security["recovery_salt"]))
    return Fernet(derived).decrypt(security["recovery_wrapped_key"].encode("ascii"))


def security_with_new_password(security, data_key, new_password):
    """Nova lozinka: dnevnik se ne šifruje ponovno, samo se ključ zaključa novom lozinkom."""
    new = dict(security)
    new.update(_wrap_for_password(data_key, new_password))
    new["version"] = 2
    return new


def security_with_new_recovery(security, data_key, recovery_key):
    new = dict(security)
    new.update(_wrap_for_recovery(data_key, recovery_key))
    new["version"] = 2
    return new


def show_recovery_key_dialog(parent, key):
    """Prikazuje ključ za oporavak. Ne može se zatvoriti dok korisnik ne potvrdi da ga je spremio."""
    d = tk.Toplevel(parent)
    d.title("Ključ za oporavak")
    d.configure(bg=BG, padx=28, pady=22)
    d.resizable(False, False)
    d.transient(parent)
    d.protocol("WM_DELETE_WINDOW", lambda: None)
    tk.Label(d, text="Ključ za oporavak", bg=BG, fg=TEXT, font=("Segoe UI", 16, "bold")).grid(
        row=0, column=0, columnspan=2, pady=(0, 10)
    )
    tk.Label(
        d,
        text=(
            "Ako zaboravite lozinku, ovo je JEDINI način da otvorite dnevnik. Prikazuje se samo jednom.\n"
            "Zapišite ga ili ga čuvajte izvan ovog računala (npr. na USB stick). "
            "Svatko tko ima ovaj ključ može otvoriti vaš dnevnik."
        ),
        bg=BG,
        fg="#806b79",
        wraplength=430,
        justify="left",
    ).grid(row=1, column=0, columnspan=2, pady=(0, 12))
    e = tk.Entry(d, width=40, font=("Consolas", 13, "bold"), justify="center", relief="flat")
    e.insert(0, key)
    e.config(state="readonly")
    e.grid(row=2, column=0, columnspan=2, pady=(0, 10), ipady=6)
    confirmed = tk.BooleanVar(value=False)
    done = tk.Button(
        d,
        text="Nastavi",
        state="disabled",
        bg="#cde9dc",
        fg=TEXT,
        bd=0,
        font=("Segoe UI", 10, "bold"),
        padx=18,
        pady=7,
        command=d.destroy,
    )

    def copy_key():
        d.clipboard_clear()
        d.clipboard_append(key)
        copy_btn.config(text="Kopirano")

    copy_btn = tk.Button(d, text="Kopiraj", command=copy_key, bg=CARD, fg=TEXT, bd=0, padx=14, pady=6)
    copy_btn.grid(row=3, column=0, columnspan=2, pady=(0, 10))
    tk.Checkbutton(
        d,
        text="Ključ sam spremila na sigurno mjesto",
        variable=confirmed,
        bg=BG,
        fg=TEXT,
        command=lambda: done.config(state="normal" if confirmed.get() else "disabled"),
    ).grid(row=4, column=0, columnspan=2, pady=(0, 10))
    done.grid(row=5, column=0, columnspan=2)
    d.grab_set()
    parent.wait_window(d)


def recovery_reset_dialog(parent, security):
    """Zaboravljena lozinka: ključ za oporavak + nova lozinka. Vraća ključ za podatke ili None."""
    out = {"data_key": None}
    d = tk.Toplevel(parent)
    d.title("Oporavak računa")
    d.configure(bg=BG, padx=26, pady=22)
    d.resizable(False, False)
    d.transient(parent)
    tk.Label(d, text="Oporavak računa", bg=BG, fg=TEXT, font=("Segoe UI", 16, "bold")).grid(
        row=0, column=0, columnspan=2, pady=(0, 12)
    )
    fields = [("Ključ za oporavak", False), ("Nova lozinka", True), ("Potvrdite novu lozinku", True)]
    vars_ = []
    for i, (label, secret) in enumerate(fields, start=1):
        tk.Label(d, text=label, bg=BG, fg=TEXT).grid(row=i, column=0, sticky="w", pady=5, padx=(0, 10))
        var = tk.StringVar()
        vars_.append(var)
        tk.Entry(d, textvariable=var, width=36, show="•" if secret else "", relief="flat").grid(row=i, column=1, pady=5)

    def ok():
        key, pw, rep_pw = (v.get() for v in vars_)
        if len(pw) < MIN_PASSWORD_LEN:
            return messagebox.showerror(
                "Oporavak", f"Nova lozinka mora imati najmanje {MIN_PASSWORD_LEN} znakova.", parent=d
            )
        if pw != rep_pw:
            return messagebox.showerror("Oporavak", "Lozinke se ne podudaraju.", parent=d)
        try:
            data_key = unwrap_with_recovery(security, key)
        except Exception:
            return messagebox.showerror("Oporavak", "Ključ za oporavak nije ispravan.", parent=d)
        try:
            _write_security(security_with_new_password(security, data_key, pw))
        except OSError as exc:
            return messagebox.showerror("Oporavak", f"Novu lozinku nije moguće spremiti.\n\n{exc}", parent=d)
        out["data_key"] = data_key
        d.destroy()

    tk.Button(
        d,
        text="Postavi novu lozinku",
        command=ok,
        bg="#cde9dc",
        fg=TEXT,
        bd=0,
        font=("Segoe UI", 10, "bold"),
        padx=18,
        pady=7,
    ).grid(row=4, column=0, columnspan=2, pady=(12, 0))
    d.grab_set()
    parent.wait_window(d)
    return out["data_key"]


def setup_or_login(parent):
    """Prikaže login/setup. Vraća (Fernet, korisničko ime, ključ za podatke); Fernet je None ako je prijava otkazana."""
    _require_crypto()
    if osiguraj_sigurnosnu_datoteku():
        messagebox.showwarning(
            "Prijava",
            "Podaci za prijavu bili su oštećeni ili su nedostajali, pa su vraćeni iz automatske kopije.\n\n"
            "Ako ste nedavno mijenjali lozinku, možda vrijedi prethodna.",
            parent=parent,
        )
    security = _read_security()
    result = {"fernet": None, "username": None, "data_key": None}
    w = tk.Toplevel(parent)
    w.title("Pedagog asistent – prijava")
    w.configure(bg=BG, padx=28, pady=24)
    w.resizable(False, False)
    w.protocol("WM_DELETE_WINDOW", lambda: (result.update(fernet=None), w.destroy()))
    w.grab_set()

    first_run = security is None
    failed_attempts = {"count": 0, "blocked_until": 0.0}
    title = "Izrada računa" if first_run else "Prijava u Pedagog asistent"
    tk.Label(w, text=title, bg=BG, fg=TEXT, font=("Segoe UI", 17, "bold")).grid(
        row=0, column=0, columnspan=2, pady=(0, 16)
    )
    tk.Label(w, text="Korisničko ime", bg=BG, fg=TEXT).grid(row=1, column=0, sticky="w", pady=5)
    username = tk.StringVar(value="admin" if first_run else security["username"])
    tk.Entry(w, textvariable=username, width=30, relief="flat").grid(row=1, column=1, pady=5)
    tk.Label(w, text="Lozinka", bg=BG, fg=TEXT).grid(row=2, column=0, sticky="w", pady=5)
    password = tk.StringVar()
    pe = tk.Entry(w, textvariable=password, width=30, show="•", relief="flat")
    pe.grid(row=2, column=1, pady=5)
    confirm = tk.StringVar()
    if first_run:
        tk.Label(w, text="Potvrdite lozinku", bg=BG, fg=TEXT).grid(row=3, column=0, sticky="w", pady=5)
        ce = tk.Entry(w, textvariable=confirm, width=30, show="•", relief="flat")
        ce.grid(row=3, column=1, pady=5)
        note = "Ovo je glavni lokalni račun. Lozinka se ne sprema kao čitljiv tekst."
        button_row = 5
    else:
        note = "Vaš dnevnik je šifriran. Za pristup podacima unesite ispravnu lozinku."
        button_row = 4
    # Krivi raspored tipkovnice (Y/Z, kvačice) i Caps Lock ne vide se iza točkica.
    vidljivo = tk.BooleanVar(value=False)

    def prikazi_lozinku():
        for polje in (pe, ce) if first_run else (pe,):
            polje.config(show="" if vidljivo.get() else "•")

    tk.Checkbutton(
        w, text="Prikaži lozinku", variable=vidljivo, command=prikazi_lozinku, bg=BG, fg=TEXT, activebackground=BG
    ).grid(row=button_row - 1, column=1, sticky="w")
    tk.Label(w, text=note, bg=BG, fg="#806b79", wraplength=390, justify="left").grid(
        row=button_row, column=0, columnspan=2, pady=(10, 12)
    )

    def ok():
        import time

        settings = read_app_settings()
        now = time.monotonic()
        if now < failed_attempts["blocked_until"]:
            left = int(failed_attempts["blocked_until"] - now) + 1
            return messagebox.showwarning(
                "Privremeno zaključano", f"Previše neuspjelih pokušaja. Pokušajte ponovno za {left} s.", parent=w
            )
        u, pw = username.get().strip(), password.get()
        if not first_run and (not u or not pw):
            return messagebox.showerror("Prijava", "Unesite korisničko ime i lozinku.", parent=w)
        if first_run and (not u or len(pw) < MIN_PASSWORD_LEN):
            return messagebox.showerror(
                "Prijava", f"Unesite korisničko ime i lozinku od najmanje {MIN_PASSWORD_LEN} znakova.", parent=w
            )
        new_recovery = None
        try:
            if first_run:
                if pw != confirm.get():
                    return messagebox.showerror("Prijava", "Lozinke se ne podudaraju.", parent=w)
                data_key = Fernet.generate_key()
                new_recovery = new_recovery_key()
                sec = {"version": 2, "username": u}
                sec.update(_wrap_for_password(data_key, pw))
                sec.update(_wrap_for_recovery(data_key, new_recovery))
                _write_security(sec)
            else:
                salt = base64.b64decode(security["salt"])
                derived = _password_key(pw, salt)
                expected = security.get("password_verifier", "")
                password_ok = secrets.compare_digest(hashlib.sha256(derived).hexdigest(), expected)
                # Pogrešno korisničko ime broji se kao neuspjeli pokušaj, isto kao pogrešna lozinka
                # (prije se nije brojalo, pa se blokada mogla zaobići).
                if not isto_ime(u, security["username"]) or not password_ok:
                    failed_attempts["count"] += 1
                    limit = int_setting(settings, "failed_attempt_limit", 5, 3)
                    if failed_attempts["count"] >= limit:
                        failed_attempts["blocked_until"] = time.monotonic() + int_setting(
                            settings, "lockout_seconds", 30, 10
                        )
                        failed_attempts["count"] = 0
                        dalje = "Previše neuspjelih pokušaja: prijava je nakratko blokirana."
                    else:
                        dalje = f"Preostalo pokušaja prije kratke blokade: {limit - failed_attempts['count']}"
                    return messagebox.showerror(
                        "Prijava",
                        "Korisničko ime ili lozinka nisu ispravni.\n\nUključite „Prikaži lozinku” i provjerite Caps Lock "
                        f"i raspored tipkovnice (Y/Z, č, ć, š, ž).\n\n{dalje}",
                        parent=w,
                    )
                failed_attempts["count"] = 0
                data_key = Fernet(derived).decrypt(security["wrapped_data_key"].encode("ascii"))
            result["fernet"] = Fernet(data_key)
            result["username"] = u if first_run else security["username"]
            result["data_key"] = data_key
            if new_recovery:
                show_recovery_key_dialog(w, new_recovery)  # prikaže se samo jednom, pri izradi računa
            w.destroy()
        except Exception as exc:
            messagebox.showerror("Sigurnost", f"Sigurnu sesiju nije moguće pokrenuti.\n\n{exc}", parent=w)

    tk.Button(
        w,
        text="Izradi račun" if first_run else "Prijava",
        command=ok,
        bg="#cde9dc",
        fg=TEXT,
        bd=0,
        font=("Segoe UI", 10, "bold"),
        padx=18,
        pady=7,
    ).grid(row=button_row + 1, column=0, columnspan=2, pady=(0, 4))

    def recover():
        if not security.get("recovery_wrapped_key"):
            return messagebox.showinfo(
                "Oporavak",
                "Za ovaj račun nije izrađen ključ za oporavak.\n"
                "Možete ga izraditi nakon prijave: Ostalo → Novi ključ za oporavak.",
                parent=w,
            )
        data_key = recovery_reset_dialog(w, security)
        if data_key is None:
            w.grab_set()  # dijalog je preuzeo fokus; vrati ga na prijavu
            return
        messagebox.showinfo("Oporavak", "Lozinka je promijenjena. Sada ste prijavljeni.", parent=w)
        result["fernet"] = Fernet(data_key)
        result["username"] = security.get("username")
        result["data_key"] = data_key
        w.destroy()

    if not first_run:
        tk.Button(
            w,
            text="Zaboravili ste lozinku? Upotrijebite ključ za oporavak",
            command=recover,
            bg=BG,
            fg="#806b79",
            bd=0,
            cursor="hand2",
            font=("Segoe UI", 9, "underline"),
            activebackground=BG,
        ).grid(row=button_row + 2, column=0, columnspan=2, pady=(6, 0))
    w.bind("<Return>", lambda e: ok())  # Enter radi iz svakog polja, ne samo iz lozinke
    pe.focus_set()
    parent.wait_window(w)
    return result["fernet"], result["username"], result["data_key"]
