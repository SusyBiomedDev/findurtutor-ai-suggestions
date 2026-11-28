import os
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CONTACTS_DIR = BASE_DIR / "contacts"

# Scripts que recolhem os dados de um grupo de investigadores (por esta ordem)
DATA_SCRIPTS = [
    "pubmedServices.py",
    "openAlex.py",
    "orcid.py",
    "authorWorks.py",
    "SCImago.py",
]
# Script do modelo: corre uma só vez, no fim, com os ficheiros dos dois grupos
MODEL_SCRIPT = "model.py"
GROUPS = ["training", "test"]


def run_script(name: str, args: list[str] | None = None) -> None:
    script_path = BASE_DIR / name
    print(f"\n Running {name}")
    # Usa o mesmo Python (e venv) que está a correr este ficheiro;
    # o stdin é herdado, por isso os input() do pubmedServices.py continuam a funcionar
    result = subprocess.run([sys.executable, str(script_path), *(args or [])], cwd=BASE_DIR)
    if result.returncode != 0:
        # Pára o pipeline: os passos seguintes dependem do ficheiro criado por este
        print(f"\n {name} failed (exit code {result.returncode}). Pipeline stopped.")
        sys.exit(result.returncode)
    print(f" {name} finished")


def latest_scimago_file() -> Path:
    # O contactsN_SCImago.xlsx mais recente é o que o SCImago.py acabou de criar
    files = list(CONTACTS_DIR.glob("contacts*_SCImago.xlsx"))
    if not files:
        raise FileNotFoundError("SCImago.py did not create any _SCImago.xlsx file")
    return max(files, key=os.path.getmtime)


if __name__ == "__main__":
    group_files = []
    for group in GROUPS:
        print(f"\n--- {group.capitalize()} group ---")
        for script in DATA_SCRIPTS:
            run_script(script)
        group_files.append(latest_scimago_file())
        print(f" {group.capitalize()} group: {group_files[-1].name}")

    # Treina com o primeiro grupo e testa com o segundo
    run_script(MODEL_SCRIPT, [str(f) for f in group_files])
    # Ordena os investigadores pelas citações previstas
    run_script("order.py")
    print("\n Pipeline complete")
