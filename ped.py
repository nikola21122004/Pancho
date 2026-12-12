"""Pedagog Asistent – dnevnik rada i evidencija vrtića.

Pokretanje:  python ped.py
Potrebno:    Python 3.11+,  pip install cryptography reportlab pypdf   (reportlab i pypdf su po izboru)
Struktura:   folder pedagog/ (moduli aplikacije) mora biti u istom folderu kao ovaj fajl.
"""

from pedagog.aplikacija import pokreni

if __name__ == "__main__":
    pokreni()
