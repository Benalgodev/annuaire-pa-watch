"""Veille des listes officielles des plateformes agréées (DGFiP).

La page officielle publie deux fichiers XLSX : les plateformes immatriculées, et les
opérateurs au dossier conforme en attente des tests d'interopérabilité. Le script les
fusionne dans un CSV et écrit dans CHANGELOG.md les entrées, sorties et changements
depuis le dernier passage.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import sys
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SOURCE_PAGE = ("https://www.impots.gouv.fr/"
               "liste-des-plateformes-de-dematerialisation-partenaires-pdp-immatriculees-sous-reserve")
UA = "annuaire-pa-watch (+https://github.com/Benalgodev/annuaire-pa-watch)"
# fragment du nom de fichier → valeur de la colonne « Liste »
LISTS = {
    "attente_rapport_audit": "Immatriculée",
    "attente_test_interop": "En attente des tests d'interopérabilité",
}
NAME = "Nom commercial"
SUB_HEADERS = {"Voie", "Code postal"}   # sous-colonnes de « Adresse de l'établissement principal »


def get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs: list[str] = []

    def handle_starttag(self, tag, attrs):
        href = dict(attrs).get("href")
        if tag == "a" and href:
            self.hrefs.append(href)


def find_list_files(page_url: str, html: str) -> dict[str, str]:
    """Associe chaque liste attendue à l'URL de son XLSX ; erreur si l'une manque."""
    p = Links()
    p.feed(html)
    found = {}
    for fragment, label in LISTS.items():
        for href in p.hrefs:
            path = href.lower().split("?")[0]
            if path.endswith(".xlsx") and fragment in path:
                found[label] = urljoin(page_url, href)
                break
        else:
            raise LookupError(f"XLSX « {fragment} » introuvable sur {page_url}")
    return found


def cell(value) -> str:
    if isinstance(value, dt.datetime):
        return value.date().isoformat()
    if isinstance(value, float) and value.is_integer():   # code postal saisi en nombre
        value = int(value)
    return "" if value is None else " ".join(str(value).split())


def to_rows(blob: bytes) -> list[dict[str, str]]:
    """Lit la première feuille ; l'en-tête peut tenir sur deux lignes (adresse regroupée)."""
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(blob), data_only=True).active
    rows = [r for r in ([cell(c) for c in r] for r in ws.iter_rows(values_only=True)) if any(r)]
    start = next((i for i, r in enumerate(rows) if NAME in r), None)
    if start is None:
        raise ValueError(f"colonne « {NAME} » absente : le format du fichier a changé")
    head, body = rows[start], rows[start + 1:]
    if body and SUB_HEADERS & set(body[0]):
        head = [sub or top for top, sub in zip(head, body[0])]
        body = body[1:]
    out = [{h: v for h, v in zip(head, r) if h} for r in body]
    return [r for r in out if r[NAME]]


def index(rows: list[dict[str, str]]) -> dict[str, dict[str, str]]:
    """Clé = nom commercial : les fichiers officiels ne donnent ni SIREN ni numéro."""
    out: dict[str, dict[str, str]] = {}
    for row in rows:
        key, n = row[NAME], 2
        while key in out:
            key, n = f"{row[NAME]} ({n})", n + 1
        out[key] = row
    return out


def diff(old: dict[str, dict], new: dict[str, dict]) -> list[str]:
    lines = [f"- Ajout : {k} ({new[k].get('Liste', '')})" for k in sorted(new.keys() - old.keys())]
    lines += [f"- Retrait : {k} ({old[k].get('Liste', '')})" for k in sorted(old.keys() - new.keys())]
    for k in sorted(old.keys() & new.keys()):
        cols = list(dict.fromkeys([*old[k], *new[k]]))
        changed = [f"{c} : {old[k].get(c) or '∅'} → {new[k].get(c) or '∅'}" for c in cols
                   if old[k].get(c, "") != new[k].get(c, "")]
        if changed:
            lines.append(f"- Modification {k} : " + " ; ".join(changed))
    return lines


def main() -> int:
    files = find_list_files(SOURCE_PAGE, get(SOURCE_PAGE).decode("utf-8", errors="replace"))
    rows = []
    for label, url in files.items():
        found = to_rows(get(url))
        print(f"{label} : {len(found)} lignes")
        rows += [{"Liste": label, **r} for r in found]
    new = index(rows)

    snap = DATA / "plateformes.json"
    old = json.loads(snap.read_text(encoding="utf-8")) if snap.exists() else {}
    if len(new) < max(1, len(old) // 2):
        print(f"{len(new)} plateformes contre {len(old)} : lecture suspecte, rien n'est écrit",
              file=sys.stderr)
        return 1
    if new == old:
        print("Aucun changement")
        return 0
    counts = ", ".join(f"{sum(r['Liste'] == lb for r in rows)} « {lb} »" for lb in files)
    changes = diff(old, new) if old else [f"- Première capture : {counts}"]

    DATA.mkdir(exist_ok=True)
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    snap.write_text(json.dumps(new, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    with open(DATA / "plateformes.csv", "w", newline="", encoding="utf-8") as f:
        fields = list(dict.fromkeys(c for r in rows for c in r))
        w = csv.DictWriter(f, fieldnames=fields, delimiter=";", restval="")
        w.writeheader()
        w.writerows(new[k] for k in sorted(new))
    (DATA / "meta.json").write_text(
        json.dumps({"date": today, "count": len(new), "sources": files}, ensure_ascii=False,
                   indent=1), encoding="utf-8")
    cl = ROOT / "CHANGELOG.md"
    title = "# Historique des listes de plateformes agréées\n"
    prev = cl.read_text(encoding="utf-8") if cl.exists() else title
    head, _, rest = prev.partition("\n")
    entry = f"\n## {today} — {len(new)} opérateurs\n\n" + "\n".join(changes) + "\n"
    cl.write_text(head + "\n" + entry + rest, encoding="utf-8")
    print(f"{len(changes)} ligne(s) ajoutée(s) au journal")
    return 0


if __name__ == "__main__":
    sys.exit(main())
