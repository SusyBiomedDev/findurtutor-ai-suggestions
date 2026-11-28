import json
import os
import time
from pathlib import Path

import pandas as pd
import requests

from openAlex import API_KEY, BASE_URL, FIELDS, flatten

BASE_DIR = Path(__file__).resolve().parent
CONTACTS_DIR = BASE_DIR / "contacts"
RAW_FILE = BASE_DIR / "data" / "raw" / "openalex_works.json"
MAX_WORKS_PER_AUTHOR = 50  # um só pedido por investigador (os muito produtivos ficam com 50)
# Colunas do investigador que se copiam para cada um dos seus artigos
RESEARCHER_COLUMNS = ["First Name", "Last Name", "Email", "ORCID", "OpenAlex Name", "Current Affiliation"]


def read_orcid_contacts():
    # Vai buscar o contactsN_orcid.xlsx mais recente criado pelo orcid.py
    files = list(CONTACTS_DIR.glob("contacts*_orcid.xlsx"))
    if not files:
        raise FileNotFoundError("No _orcid files in contacts/. Run orcid.py first")
    latest = max(files, key=os.path.getmtime)
    print(f"Reading {latest.name}")
    return pd.read_excel(latest, dtype={"PMID": str}), latest


def fetch_author_works(orcid, start_year, end_year):
    # Artigos do investigador no mesmo intervalo de anos da pesquisa no PubMed
    # (só os que têm PMID, para continuarem compatíveis com o resto do pipeline)
    params = {
        "filter": f"author.orcid:{orcid},publication_year:{start_year}-{end_year},has_pmid:true",
        "select": FIELDS + ",title,doi",
        "per-page": MAX_WORKS_PER_AUTHOR,
        "api_key": API_KEY,
    }
    r = requests.get(BASE_URL, params=params, timeout=30)
    r.raise_for_status()
    return r.json()["results"]


def work_row(researcher, work):
    # Uma linha investigador-artigo, com as mesmas colunas do openAlex.py
    row = {col: researcher.get(col) for col in RESEARCHER_COLUMNS}
    row["Title"] = work.get("title")
    row["DOI"] = (work.get("doi") or "").removeprefix("https://doi.org/")
    row.update(flatten(work))
    return row


def save_raw_works(new_works):
    # Junta os artigos novos ao JSON do openAlex.py: o SCImago.py vai lá buscar os ISSNs
    works = json.loads(RAW_FILE.read_text(encoding="utf-8")) if RAW_FILE.exists() else []
    works.extend(new_works)
    RAW_FILE.parent.mkdir(parents=True, exist_ok=True)
    RAW_FILE.write_text(json.dumps(works, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    contacts, source_file = read_orcid_contacts()
    start_year, end_year = int(contacts["Year"].min()), int(contacts["Year"].max())
    researchers = contacts.drop_duplicates(subset="ORCID")
    print(f"Searching articles of {len(researchers)} researchers ({start_year}-{end_year})")

    rows, all_works = [], []
    for i, (_, researcher) in enumerate(researchers.iterrows(), start=1):
        works = fetch_author_works(researcher["ORCID"], start_year, end_year)
        all_works.extend(works)
        rows.extend(work_row(researcher, w) for w in works)
        print(f"{i}/{len(researchers)}: {researcher['First Name']} {researcher['Last Name']} - {len(works)} articles")
        time.sleep(0.1)

    save_raw_works(all_works)

    # Mantém o artigo original do PubMed (caso o OpenAlex não o devolva) e tira repetidos
    result = pd.concat([contacts, pd.DataFrame(rows)], ignore_index=True)
    result = result.drop_duplicates(subset=["ORCID", "PMID"]).reset_index(drop=True)

    output_path = source_file.with_name(source_file.stem.replace("_orcid", "_works") + ".xlsx")
    result.to_excel(output_path, index=False)
    print(f"{len(result)} researcher-article rows (before: {len(contacts)})")
    print(f"File created: {output_path}")
