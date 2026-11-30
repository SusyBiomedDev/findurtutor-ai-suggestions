import os
import unicodedata
import requests
from dotenv import load_dotenv
from pathlib import Path
import pandas as pd

load_dotenv()  
CLIENT_ID = os.environ["ORCID_CLIENT_ID"]
CLIENT_SECRET = os.environ["ORCID_CLIENT_SECRET"]
TOKEN_URL = "https://orcid.org/oauth/token"
API_URL = "https://pub.orcid.org/v3.0"

_token = None  # guarda o token para não o pedir em cada chamada


def get_token():
    # Token de leitura pública (client credentials)
    global _token
    if _token is None:
        r = requests.post(
            TOKEN_URL,
            data={
                "client_id": CLIENT_ID,
                "client_secret": CLIENT_SECRET,
                "grant_type": "client_credentials",
                "scope": "/read-public",
            },
            headers={"Accept": "application/json"},
            timeout=30,
        )
        r.raise_for_status()
        _token = r.json()["access_token"]
    return _token


def normalize(name):
    # Tira acentos, pontos e maiúsculas
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return " ".join(name.lower().replace(".", " ").replace("-", " ").split())


def get_orcid_names(orcid):
    # Vai buscar o nome principal, o nome publicado e os outros nomes do perfil ORCID
    r = requests.get(
        f"{API_URL}/{orcid}/person",
        headers={"Accept": "application/json", "Authorization": f"Bearer {get_token()}"},
        timeout=30,
    )
    if r.status_code in (404, 409, 410):
        return []  # o ORCID não existe, foi desativado ou foi fundido noutro
    r.raise_for_status()
    person = r.json()
    name = person.get("name") or {}
    given = (name.get("given-names") or {}).get("value", "")
    family = (name.get("family-name") or {}).get("value", "")
    names = [f"{given} {family}".strip()]
    credit = (name.get("credit-name") or {}).get("value")
    if credit:
        names.append(credit)
    for other in (person.get("other-names") or {}).get("other-name", []):
        names.append(other.get("content", ""))
    return [n for n in names if n]


def get_orcid_affiliations(orcid, current_only=False):
    # Vai buscar as afiliações (employments) do perfil ORCID
    # current_only=True devolve só as atuais (sem data de fim)
    if not orcid or orcid == "-":
        return []
    r = requests.get(
        f"{API_URL}/{orcid}/employments",
        headers={"Accept": "application/json", "Authorization": f"Bearer {get_token()}"},
        timeout=30,
    )
    if r.status_code in (404, 409, 410):
        return []  # o ORCID não existe, foi desativado ou foi fundido noutro
    r.raise_for_status()

    affiliations = []
    # O ORCID agrupa as entradas repetidas em "affiliation-group"
    for group in r.json().get("affiliation-group", []):
        for summary in group.get("summaries", []):
            emp = summary.get("employment-summary") or {}
            org = emp.get("organization") or {}
            address = org.get("address") or {}
            start = ((emp.get("start-date") or {}).get("year") or {}).get("value")
            end = ((emp.get("end-date") or {}).get("year") or {}).get("value")
            if current_only and end:
                continue
            affiliations.append({
                "institution": org.get("name"),
                "department": emp.get("department-name"),
                "role": emp.get("role-title"),
                "city": address.get("city"),
                "country": address.get("country"),
                "start_year": start,
                "end_year": end,  # None = ainda lá trabalha
            })
    return affiliations


def confirm_author(orcid, author_name):
    # True se o nome do autor corresponder a um dos nomes do perfil ORCID
    if not orcid or orcid == "-":
        return False
    target = normalize(author_name).split()
    if not target:
        return False
    for name in get_orcid_names(orcid):
        parts = normalize(name).split()
        # O último apelido tem de coincidir e o primeiro nome (ou só a inicial) também
        if parts and parts[-1] == target[-1] and parts[0][0] == target[0][0]:
            return True
    return False


BASE_DIR = Path(__file__).resolve().parent


def read_openalex_contacts():
    # Vai buscar o contactsN_openalex.xlsx mais recente criado pelo openAlex.py
    files = list((BASE_DIR / "contacts").glob("contacts*_openalex.xlsx"))
    if not files:
        raise FileNotFoundError("No _openalex files in contacts/. Run openAlex.py first")
    latest = max(files, key=os.path.getmtime)
    print(f"Reading {latest.name}")
    return pd.read_excel(latest, dtype={"PMID": str}), latest


def find_contact_orcid(row):
    # Procura o contacto na lista de autores do OpenAlex
    # Devolve (nome no OpenAlex, ORCID) na mesma posição, ou (None, None)
    if pd.isna(row.get("Authors")) or pd.isna(row.get("ORCIDs")):
        return None, None
    contact = normalize(f"{row['First Name']} {row['Last Name']}").split()
    if not contact:
        return None, None
    authors = row["Authors"].split("; ")
    orcids = row["ORCIDs"].split("; ")
    for author, orcid in zip(authors, orcids):
        parts = normalize(author).split()
        # Mesmo último apelido e mesma inicial do primeiro nome
        if parts and parts[-1] == contact[-1] and parts[0][0] == contact[0][0]:
            return (author, orcid) if orcid != "-" else (author, None)
    return None, None


def build_orcid_file():
    df, source_file = read_openalex_contacts()
    names_cache = {}  # evita pedir o mesmo ORCID várias vezes
    keep, orcid_col, openalex_name_col, affiliation_col = [], [], [], []

    for i, row in df.iterrows():
        openalex_name, orcid = find_contact_orcid(row)
        # Confirma se o nome do OpenAlex corresponde a um dos nomes do perfil ORCID
        key = (orcid, openalex_name)
        if orcid and key not in names_cache:
            names_cache[key] = confirm_author(orcid, openalex_name)
        confirmed = bool(orcid) and names_cache[key]

        keep.append(confirmed)
        orcid_col.append(orcid if confirmed else None)
        openalex_name_col.append(openalex_name)
        if confirmed:
            current = get_orcid_affiliations(orcid, current_only=True)
            affiliation_col.append("; ".join(
                filter(None, (a["institution"] for a in current))
            ))
        else:
            affiliation_col.append(None)
        print(f"{i + 1}/{len(df)} contacts checked")

    df["ORCID"] = orcid_col
    df["OpenAlex Name"] = openalex_name_col  # para comparar à mão
    df["Current Affiliation"] = affiliation_col
    # Elimina os contactos sem ORCID confirmado
    result = df[keep]

    output_path = source_file.with_name(source_file.stem.replace("_openalex", "_orcid") + ".xlsx")
    result.to_excel(output_path, index=False)
    print(f"{len(result)} of {len(df)} contacts confirmed in ORCID")
    print(f"File created: {output_path}")


if __name__ == "__main__":
    build_orcid_file()