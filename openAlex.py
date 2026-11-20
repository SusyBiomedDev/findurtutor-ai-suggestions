import json, os, time, requests
from pathlib import Path
import pandas as pd
from dotenv import load_dotenv

load_dotenv()
API_KEY = os.getenv("OPENALEX_KEY") or None  # se a chave estiver vazia, o pedido segue sem ela mas tem um limite
BASE_URL = "https://api.openalex.org/works"
FIELDS = "id,ids,publication_year,cited_by_count,counts_by_year,primary_location,primary_topic,authorships"
BASE_DIR = Path(__file__).resolve().parent
# Anos alvo por omissão (usados se carregares Enter sem escrever nada)
DEFAULT_CITATION_YEARS = list(range(2020, 2027))


def ask_citation_years():
    # Pergunta os anos alvo. Aceita intervalos e listas: "2020-2026", "2020,2022,2024" ou "2020-2022,2025"
    answer = input(
        f"Anos alvo das citações (ex.: 2020-2026 ou 2020,2022) "
        f"[Enter = {DEFAULT_CITATION_YEARS[0]}-{DEFAULT_CITATION_YEARS[-1]}]: "
    ).strip()
    if not answer:
        return DEFAULT_CITATION_YEARS
    years = set()
    for part in answer.replace(" ", "").split(","):
        if "-" in part:
            start, end = (int(y) for y in part.split("-"))
            years.update(range(min(start, end), max(start, end) + 1))
        elif part:
            years.add(int(part))
    return sorted(years)


def read_contacts():
    # Vai buscar o contactosN.xlsx mais recente criado pelo pubmedServices.py
    files = [
        f for f in (BASE_DIR / "contactos").glob("contactos*.xlsx")
        if not f.stem.endswith("_openalex")
    ]
    if not files:
        raise FileNotFoundError("Não há ficheiros em contactos/. Corre primeiro o pubmedServices.py")
    latest = max(files, key=os.path.getmtime)
    print(f"A ler contactos de {latest.name}")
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
        print(f"{min(i + batch_size, len(pmids))}/{len(pmids)} PMIDs consultados")
        time.sleep(0.2)
    return works


def flatten(work, citation_years):
    # Transforma um artigo (JSON) numa linha simples para o Excel
    location = work.get("primary_location") or {}
    source = location.get("source") or {}
    topic = work.get("primary_topic") or {}
    authorships = work.get("authorships") or []
    authors = [(a.get("author") or {}).get("display_name") for a in authorships]
    # ORCID de cada autor, pela mesma ordem da coluna "Autores" ("-" se não tiver)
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
        "Ano": work.get("publication_year"),
        "Citações (total)": work.get("cited_by_count"),
        "Revista": source.get("display_name"),
        "Tópico": topic.get("display_name"),
        "Área": (topic.get("field") or {}).get("display_name"),
        "Nº autores": len(authors),
        "Autores": "; ".join(filter(None, authors)),
        "ORCIDs": "; ".join(orcids),
        "Instituições": "; ".join(sorted(filter(None, institutions))),
    }
    # Uma coluna por ano alvo (ex.: Cit. 2020, Cit. 2021, ...)
    # O OpenAlex omite os anos sem citações
    counts = {c["year"]: c.get("cited_by_count", 0) for c in work.get("counts_by_year") or []}
    for year in citation_years:
        row[f"Cit. {year}"] = counts.get(year, 0)
    return row


if __name__ == "__main__":
    citation_years = ask_citation_years()
    print(f"Anos alvo: {', '.join(map(str, citation_years))}")
    contacts, contacts_file = read_contacts()

    # Vários contactos podem ser do mesmo artigo
    pmids = contacts["PMID"].dropna().unique().tolist()
    works = fetch_all_works(pmids)

    # Guarda a resposta em bruto: se algo falhar depois, não repetes os pedidos
    (BASE_DIR / "data" / "raw").mkdir(parents=True, exist_ok=True)
    with open(BASE_DIR / "data" / "raw" / "openalex_works.json", "w", encoding="utf-8") as f:
        json.dump(works, f, ensure_ascii=False)

    # Junta os dados do OpenAlex a cada contacto, pelo PMID
    openalex = pd.DataFrame([flatten(w, citation_years) for w in works])
    if openalex.empty:
        openalex = pd.DataFrame(columns=["PMID"] + [f"Cit. {y}" for y in citation_years])
    openalex = openalex.drop_duplicates(subset="PMID")
    merged = contacts.merge(openalex, on="PMID", how="left")

    output_path = contacts_file.with_name(f"{contacts_file.stem}_openalex.xlsx")
    merged.to_excel(output_path, index=False)
    print(f"{openalex['PMID'].nunique()} de {len(pmids)} artigos encontrados no OpenAlex")
    print(f"Ficheiro criado: {output_path}")
