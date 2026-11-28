import csv
import json
import os
import re
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
CONTACTS_DIR = BASE_DIR / "contacts"


def load_scimago(path):
    """Devolve um dicionário ISSN -> dados da revista."""
    journals = {}
    # utf-8-sig ignora o BOM, se o ficheiro o tiver
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f, delimiter=";"):
            # O SCImago usa vírgula decimal, ex.: "1,234"
            sjr_text = (row.get("SJR") or "").replace(",", ".")
            info = {
                "title": row["Title"],
                "sjr": float(sjr_text) if sjr_text else None,
                "quartile": row.get("SJR Best Quartile"),
            }
            # Uma revista pode ter vários ISSNs, ex.: "15424863, 00079235"
            for issn in (row.get("Issn") or "").split(","):
                issn = issn.strip()
                if issn:
                    journals[issn] = info
    return journals


def load_rankings(years):
    # Um dicionário por ano: {2020: {issn: info}, 2021: {...}}
    rankings = {}
    # Os anos vêm do available_years(), por isso o ficheiro de cada ano existe sempre
    for year in years:
        rankings[year] = load_scimago(CONTACTS_DIR / f"scimagojr {year}.csv")
    return rankings


def normalize_issn(issn):
    # "1234-567X" -> "1234567X", que é o formato do SCImago
    return issn.replace("-", "").strip().upper()


def read_contacts():
    # Prefere o _works (authorWorks.py), depois o _orcid (orcid.py) e por fim o _openalex (openAlex.py)
    for suffix in ("_works", "_orcid", "_openalex"):
        files = list(CONTACTS_DIR.glob(f"contacts*{suffix}.xlsx"))
        if files:
            latest = max(files, key=os.path.getmtime)
            print(f"Reading {latest.name}")
            return pd.read_excel(latest, dtype={"PMID": str}), latest, suffix
    raise FileNotFoundError("No _works, _orcid or _openalex files in contacts/. Run openAlex.py first")


def available_years():
    # Usa os anos dos ficheiros "scimagojr AAAA.csv" que existem em contacts/
    years = []
    for path in CONTACTS_DIR.glob("scimagojr *.csv"):
        match = re.fullmatch(r"scimagojr (\d{4})", path.stem)
        if match:
            years.append(int(match.group(1)))
    return sorted(years)


def load_issns_by_pmid():
    # O Excel não tem ISSN, mas a resposta em bruto do OpenAlex tem
    path = BASE_DIR / "data" / "raw" / "openalex_works.json"
    with open(path, encoding="utf-8") as f:
        works = json.load(f)
    issns = {}
    for work in works:
        # O OpenAlex devolve o PMID como URL
        pmid = ((work.get("ids") or {}).get("pmid") or "").rstrip("/").split("/")[-1]
        source = (work.get("primary_location") or {}).get("source") or {}
        if pmid:
            issns[pmid] = source.get("issn") or []
    return issns


def find_journal(issns, journal_name, journals, by_title):
    # Primeiro tenta pelos ISSNs; se falhar, tenta pelo nome da revista
    for issn in issns:
        info = journals.get(normalize_issn(issn))
        if info:
            return info
    if isinstance(journal_name, str):
        return by_title.get(journal_name.strip().lower())
    return None


def add_scimago_rankings():
    df, path, suffix = read_contacts()
    years = available_years()
    if not years:
        raise FileNotFoundError("No 'scimagojr YYYY.csv' files in contacts/")
    print(f"Years: {', '.join(map(str, years))}")

    rankings = load_rankings(years)
    issns_by_pmid = load_issns_by_pmid()

    for year, journals in rankings.items():
        # Índice por nome da revista (minúsculas), para o caso de não haver ISSN
        by_title = {info["title"].strip().lower(): info for info in journals.values()}
        infos = [
            find_journal(issns_by_pmid.get(pmid, []), name, journals, by_title)
            for pmid, name in zip(df["PMID"], df["Journal"])
        ]
        df[f"SJR {year}"] = [i["sjr"] if i else None for i in infos]
        df[f"Quartile {year}"] = [i["quartile"] if i else None for i in infos]
        found = sum(i is not None for i in infos)
        print(f"{year}: {found} of {len(df)} contacts with journal in SCImago")

    # contacts1_works.xlsx (ou _orcid, _openalex) -> contacts1_SCImago.xlsx (o original fica intacto)
    output_path = path.with_name(path.stem.removesuffix(suffix) + "_SCImago.xlsx")
    df.to_excel(output_path, index=False)
    print(f"File created: {output_path}")


if __name__ == "__main__":
    add_scimago_rankings()
