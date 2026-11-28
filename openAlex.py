import json, os, time, requests
from pathlib import Path
import pandas as pd
from datetime import date
from dotenv import load_dotenv

load_dotenv()
API_KEY = os.getenv("OPENALEX_KEY") or None  # se a chave estiver vazia, o pedido segue sem ela mas tem um limite
BASE_URL = "https://api.openalex.org/works"
FIELDS = "id,ids,publication_year,cited_by_count,counts_by_year,primary_location,primary_topic,authorships"
BASE_DIR = Path(__file__).resolve().parent
# Nº de anos seguintes ao ano de publicação a contar
FOLLOWING_YEARS = 3


def read_contacts():
    # Vai buscar o contactsN.xlsx mais recente criado pelo pubmedServices.py
    files = [
        f for f in (BASE_DIR / "contacts").glob("contacts*.xlsx")
        if not f.stem.endswith("_openalex")
    ]
    if not files:
        raise FileNotFoundError("No files in contacts/. Run pubmedServices.py first")
    latest = max(files, key=os.path.getmtime)
    print(f"Reading contacts from {latest.name}")
    df = pd.read_excel(latest, dtype={"PMID": str})
    df["PMID"] = df["PMID"].str.strip()
    return df, latest


def fetch_works_by_pmid(pmids):
    # Pede um lote de até 50 PMIDs num só pedido
    params = {
        "filter": "pmid:" + "|".join(pmids),
        "select": FIELDS,
        "per-page": 50,
        "api_key": API_KEY,
    }
    r = requests.get(BASE_URL, params=params, timeout=30)
    r.raise_for_status()
    return r.json()["results"]


def fetch_all_works(pmids, batch_size=50):
    works = []
    for i in range(0, len(pmids), batch_size):
        works.extend(fetch_works_by_pmid(pmids[i:i + batch_size]))
        print(f"{min(i + batch_size, len(pmids))}/{len(pmids)} PMIDs queried")
        time.sleep(0.2)
    return works


def flatten(work):
    # Transforma um artigo (JSON) numa linha simples para o Excel
    location = work.get("primary_location") or {}
    source = location.get("source") or {}
    topic = work.get("primary_topic") or {}
    authorships = work.get("authorships") or []
    authors = [(a.get("author") or {}).get("display_name") for a in authorships]
    # ORCID de cada autor, pela mesma ordem da coluna "Authors" ("-" se não tiver)
    # O OpenAlex devolve o ORCID como URL
    orcids = [
        ((a.get("author") or {}).get("orcid") or "-").rstrip("/").split("/")[-1]
        for a in authorships
        if (a.get("author") or {}).get("display_name")
    ]
    institutions = {
        inst.get("display_name")
        for a in authorships
        for inst in a.get("institutions") or []
    }
    # O OpenAlex devolve o PMID como URL
    pmid_url = (work.get("ids") or {}).get("pmid") or ""
    # As chaves são os nomes das colunas no Excel
    row = {
        "PMID": pmid_url.rstrip("/").split("/")[-1],
        "Year": work.get("publication_year"),
        "Citations (total)": work.get("cited_by_count"),
        "Journal": source.get("display_name"),
        "Topic": topic.get("display_name"),
        "Field": (topic.get("field") or {}).get("display_name"),
        "Number of authors": len(authors),
        "Authors": "; ".join(filter(None, authors)),
        "ORCIDs": "; ".join(orcids),
        "Institutions": "; ".join(sorted(filter(None, institutions))),
    }
    # Citações nos 3 anos seguintes ao ano de publicação (Year+1, Year+2, Year+3)
    # O OpenAlex omite os anos sem citações
    counts = {c["year"]: c.get("cited_by_count", 0) for c in work.get("counts_by_year") or []}
    pub_year = work.get("publication_year")
    current_year = date.today().year
    following = []
    for offset in range(1, FOLLOWING_YEARS + 1):
        year = pub_year + offset if pub_year else None
        # Anos que ainda não chegaram ficam vazios em vez de 0
        value = counts.get(year, 0) if year and year <= current_year else None
        row[f"Citations Year+{offset}"] = value
        following.append(value)
    # Total dos 3 anos (só se todos já tiverem passado)
    row[f"Citations next {FOLLOWING_YEARS} years"] = (
        sum(following) if None not in following else None
    )
    return row


if __name__ == "__main__":
    contacts, contacts_file = read_contacts()

    # Vários contactos podem ser do mesmo artigo
    pmids = contacts["PMID"].dropna().unique().tolist()
    works = fetch_all_works(pmids)

    # Guarda a resposta em bruto: se algo falhar depois, não repetes os pedidos
    (BASE_DIR / "data" / "raw").mkdir(parents=True, exist_ok=True)
    with open(BASE_DIR / "data" / "raw" / "openalex_works.json", "w", encoding="utf-8") as f:
        json.dump(works, f, ensure_ascii=False)

    # Junta os dados do OpenAlex a cada contacto, pelo PMID
    openalex = pd.DataFrame([flatten(w) for w in works])
    if openalex.empty:
        openalex = pd.DataFrame(
            columns=["PMID"] + [f"Citations Year+{i}" for i in range(1, FOLLOWING_YEARS + 1)]
        )
    openalex = openalex.drop_duplicates(subset="PMID")
    merged = contacts.merge(openalex, on="PMID", how="left")

    output_path = contacts_file.with_name(f"{contacts_file.stem}_openalex.xlsx")
    merged.to_excel(output_path, index=False)
    print(f"{openalex['PMID'].nunique()} of {len(pmids)} articles found in OpenAlex")
    print(f"File created: {output_path}")
