import os
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
RESULTS_DIR = BASE_DIR / "results"


def latest_results_file():
    # O metrics_*.xlsx mais recente é o que o model.py acabou de criar
    files = list(RESULTS_DIR.glob("metrics_*.xlsx"))
    if not files:
        raise FileNotFoundError("No files in results/. Run model.py first")
    return max(files, key=os.path.getmtime)


def build_ranking(predictions):
    # Junta os artigos de cada investigador e ordena pela média de citações previstas
    ranking = (
        predictions.groupby("ORCID")
        .agg(**{
            "Name": ("First Name", "first"),
            "Surname": ("Last Name", "first"),
            "Email": ("Email", "first"),
            "Affiliation": ("Current Affiliation", "first"),
            "Articles": ("PMID", "nunique"),
            "Predicted Citations": ("Predicted Citations", "mean"),
        })
        .sort_values("Predicted Citations", ascending=False)
        .reset_index()
    )
    ranking.insert(0, "Position", range(1, len(ranking) + 1))
    # A ordem já está feita: retira os números para proteger os dados dos investigadores
    return ranking.drop(columns=["Articles", "Predicted Citations"])


if __name__ == "__main__":
    results_file = latest_results_file()
    print(f"Reading predictions from {results_file.name}")
    predictions = pd.read_excel(results_file, sheet_name="Predictions")
    ranking = build_ranking(predictions)

    # metrics_2026-11-28_17-43.xlsx -> ranking_2026-11-28_17-43.xlsx
    output_path = results_file.with_name(results_file.name.replace("metrics", "ranking"))
    ranking.to_excel(output_path, index=False)

    print("\nTop 10 suggestions:")
    print(ranking.head(10)[["Position", "Name", "Surname", "Email"]].to_string(index=False))
    print(f"\nFile created: {output_path}")
