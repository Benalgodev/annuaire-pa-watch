import datetime as dt
import io

import pytest
from openpyxl import Workbook

from watch import fetch

BASE = "/sites/listes_plateformes_agreees/liste_pa_"
PAGE = (f'<a href="/sites/liste-des-documents-a-fournir-pour-devenir-une-pdp.pdf">Liste des pièces</a>'
        f'<a href="{BASE}attente_rapport_audit.ods">ODS</a>'
        f'<a href="{BASE}attente_rapport_audit.xlsx">XLSX</a>'
        f'<a href="{BASE}attente_test_interop.xlsx">XLSX</a>')


def workbook(*rows) -> bytes:
    wb = Workbook()
    for r in rows:
        wb.active.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


AUDIT = workbook(
    ["Nom commercial", "Adresse de l'établissement principal", None, None, "Site internet",
     "Date de délivrance du numéro d'immatriculation"],
    [None, "Voie", "Code postal", "Commune (Pays le cas échéant)", None, None],
    ["PA Fictive", "1 rue des Tests", 75001.0, "Paris", "https://pa.example", dt.datetime(2026, 1, 6)],
    ["PA Horizon", "2 rue des Tests", "69001", "Lyon", "https://h.example", dt.datetime(2026, 1, 6)],
)
INTEROP = workbook(["Nom commercial", "Site internet"], ["PA Candidate", "https://c.example"])


def test_find_list_files_ignores_other_documents():
    files = fetch.find_list_files("https://x.fr/p", PAGE)
    assert list(files) == list(fetch.LISTS.values())
    assert files["Immatriculée"] == f"https://x.fr{BASE}attente_rapport_audit.xlsx"


def test_find_list_files_fails_loudly_when_page_changes():
    with pytest.raises(LookupError, match="attente_test_interop"):
        fetch.find_list_files("https://x.fr/p", PAGE.replace("attente_test_interop", "autre"))


def test_two_level_header_dates_and_postcodes():
    rows = fetch.to_rows(AUDIT)
    assert len(rows) == 2
    assert rows[0]["Voie"] == "1 rue des Tests" and rows[0]["Code postal"] == "75001"
    assert rows[0]["Date de délivrance du numéro d'immatriculation"] == "2026-01-06"


def test_unknown_format_is_rejected():
    with pytest.raises(ValueError, match="Nom commercial"):
        fetch.to_rows(workbook(["A", "B"], ["1", "2"]))


def test_same_registration_date_does_not_merge_platforms():
    assert set(fetch.index(fetch.to_rows(AUDIT))) == {"PA Fictive", "PA Horizon"}
    assert set(fetch.index([{"Nom commercial": "X"}, {"Nom commercial": "X"}])) == {"X", "X (2)"}


def test_diff_detects_add_remove_change():
    old = {"A": {"Liste": "attente"}, "B": {"Liste": "ok"}}
    new = {"A": {"Liste": "ok"}, "C": {"Liste": "ok"}}
    assert fetch.diff(old, new) == ["- Ajout : C (ok)", "- Retrait : B (ok)",
                                    "- Modification A : Liste : attente → ok"]


def test_main_captures_then_journals_changes(tmp_path, monkeypatch):
    blobs = {"rapport_audit": AUDIT, "test_interop": INTEROP}
    monkeypatch.setattr(fetch, "ROOT", tmp_path)
    monkeypatch.setattr(fetch, "DATA", tmp_path / "data")
    monkeypatch.setattr(fetch, "get", lambda url: next(
        (b for k, b in blobs.items() if k in url), PAGE.encode()))
    assert fetch.main() == 0
    csv_text = (tmp_path / "data" / "plateformes.csv").read_text(encoding="utf-8")
    assert csv_text.count("\n") == 4 and "PA Candidate" in csv_text

    before = (tmp_path / "CHANGELOG.md").read_text(encoding="utf-8")
    assert fetch.main() == 0                                  # rien de neuf : rien d'écrit
    assert (tmp_path / "CHANGELOG.md").read_text(encoding="utf-8") == before

    blobs["test_interop"] = workbook(["Nom commercial", "Site internet"], ["PA Neuve", "x"])
    assert fetch.main() == 0
    log = (tmp_path / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "- Ajout : PA Neuve" in log and "- Retrait : PA Candidate" in log

    blobs["rapport_audit"] = blobs["test_interop"] = workbook(["Nom commercial"], [None])
    assert fetch.main() == 1                                  # liste vide : on n'écrase pas
    assert "PA Horizon" in (tmp_path / "data" / "plateformes.csv").read_text(encoding="utf-8")
