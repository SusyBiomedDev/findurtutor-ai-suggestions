from Bio import Entrez  # biblioteca do PubMed
import pandas as pd  # organiza os dados em tabela e cria o Excel
import time  # serve para fazer pausas entre pedidos
import re  # expressões regulares, neste caso para encontrar emails no texto
from pathlib import Path  # trata de caminhos de pastas e ficheiros

Entrez.email = input("What's the email?: ") #mudar para um valor fixo por causa das regras do NCBI


def search_pubmed(keyword, max_results=100):
    # Devolve a lista de PMIDs para uma palavra-chave
    handle = Entrez.esearch(db="pubmed", term=keyword, retmax=max_results)
    record = Entrez.read(handle)
    handle.close()
    return record["IdList"]


def ask_publication_years():
    # Pergunta o ano ou intervalo de anos. Aceita "2024" ou "2020-2024"
    # Se carregares Enter sem escrever nada, não filtra por ano
    answer = input("Publication year (e.g. 2024 or 2020-2024) [Enter = all]: ").strip()
    if not answer:
        return ""
    if "-" in answer:
        start, end = (int(y) for y in answer.replace(" ", "").split("-"))
        start, end = min(start, end), max(start, end)
    else:
        start = end = int(answer)
    # Filtro de data de publicação no formato do PubMed
    return f" AND {start}:{end}[dp]"


def extract_corresponding_authors(keyword, batch_size=50, max_batches=100, target=1000):
    results = []
    seen_emails = set()

    for n in range(max_batches):
        # Pede os PMIDs deste lote
        handle = Entrez.esearch(db="pubmed", term=keyword, retstart=n * batch_size, retmax=batch_size)
        id_batch = Entrez.read(handle)["IdList"]
        handle.close()

        if not id_batch:
            break

        # Vai buscar os detalhes dos artigos deste lote
        handle = Entrez.efetch(db="pubmed", id=",".join(id_batch), rettype="xml")
        records = Entrez.read(handle)
        handle.close()
        time.sleep(0.5)

        for article in records["PubmedArticle"]:
            title = article["MedlineCitation"]["Article"].get("ArticleTitle", "")
            pmid = str(article["MedlineCitation"]["PMID"])
            doi = ""
            for article_id in article["PubmedData"].get("ArticleIdList", []):
                if article_id.attributes.get("IdType") == "doi":
                    doi = str(article_id)
                    break
            authors = article["MedlineCitation"]["Article"].get("AuthorList", [])

            for author in authors:
                if "AffiliationInfo" in author:
                    for affiliation in author["AffiliationInfo"]:
                        affiliation_text = affiliation.get("Affiliation", "")

                        # Tenta extrair o e-mail
                        email_match = re.search(r'[\w\.-]+@[\w\.-]+', affiliation_text)
                        if email_match:
                            # Retira o ponto final se o email vier no fim de uma frase
                            email = email_match.group(0).rstrip(".")
                            if email in seen_emails:
                                continue
                            seen_emails.add(email)
                            full_name = author.get("ForeName", "") + " " + author.get("LastName", "")
                            # As chaves são os nomes das colunas no Excel
                            results.append({
                                "Title": title,
                                "Full Name": full_name,
                                "Email": email,
                                "PMID": pmid,
                                "DOI": doi
                            })

        print(f"Batch {n + 1}: {len(results)} contacts so far")

        if len(results) >= target:
            break

    return results[:target]


def prepare(articles, return_path=False):
    df = pd.DataFrame(articles)
    df = df.drop_duplicates(subset="Email", keep="last")

    def split_name(full_name):
        # Separa o nome completo em primeiro e último nome
        parts = full_name.strip().split()
        first = parts[0] if len(parts) > 0 else ""
        last = parts[-1] if len(parts) > 1 else ""
        return pd.Series([first, last])

    df[["First Name", "Last Name"]] = df["Full Name"].apply(split_name)
    df_final = df[["First Name", "Last Name", "Email", "Title", "PMID", "DOI"]]

    # Define o caminho da pasta com base na pasta do projeto
    contacts_dir = Path(__file__).resolve().parent / "contacts"
    contacts_dir.mkdir(exist_ok=True)

    # Cria nome automático tipo contacts1.xlsx, 2, 3...
    base_name = "contacts"
    extension = ".xlsx"
    counter = 1

    while True:
        file_name = f"{base_name}{counter}{extension}"
        output_path = contacts_dir / file_name
        if not output_path.exists():
            break
        counter += 1

    df_final.to_excel(output_path, index=False)
    print(f" File created: {output_path}")

    if return_path:
        return output_path


if __name__ == "__main__":
    keyword = input("PubMed keyword: ").strip()
    year_filter = ask_publication_years()
    articles = extract_corresponding_authors(keyword + year_filter, batch_size=50, max_batches=200, target=300)
    prepare(articles)
