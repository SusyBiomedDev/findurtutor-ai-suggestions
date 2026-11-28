# FindUrTutor AI tutor suggestions

AI module for FindUrTutor that suggests potential supervisors/researchers based on their scientific track record. It could also be used to find potential collaborators.

## Goal
Help students find potential supervisors by ranking researchers according to their scientific output, the quality of the journals they publish in, and their impact (citations). This module is intended to be integrated into the FindUrTutor app later on.

## How it works
A machine learning model predicts how many citations an article will receive in the **3 years after publication**, using only information available when it is published. The predictions are then averaged per researcher to build a ranking.

### Model
- **Target:** citations in the 3 years after publication (log scale)
- **Features:** publication year, number of authors, journal SJR, journal quartile, research field
- **Models compared:** baseline (mean), linear regression, random forest, gradient boosting
- **Data leakage prevention:** test researchers that also appear in the training group are removed, as well as articles shared between both groups. Field categories and missing value imputation are learned from the training group only.

## Data sources
- **PubMed (NCBI E-utilities):** article search (PMIDs) and contact emails
- **OpenAlex:** article metadata, citations and author works
- **ORCID:** author identification and current affiliation
- **SCImago:** journal SJR and quartiles

## Setup
1. Create a virtual environment and install the dependencies:
   ```
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```
2. Create a `.env` file in the project folder:
   ```
   OPENALEX_KEY=
   ORCID_CLIENT_ID=
   ORCID_CLIENT_SECRET=
   ```
   - `OPENALEX_KEY` is optional (without it, requests have a lower limit).
   - The ORCID credentials come from a free Public API client: https://info.orcid.org/documentation/features/public-api/
3. Download the SCImago data (see below).

### SCImago data
The journal rankings are not included in this repository. To run `SCImago.py`:
1. Go to https://www.scimagojr.com/journalrank.php
2. Choose the year and click **Download data**
3. Save the file in `contacts/` as `scimagojr YYYY.csv` (e.g. `scimagojr 2022.csv`)

Download one file for each publication year you want to cover.

## How to run
```
python automation.py
```
For each group (training, then test) it asks for:
- an email (required by NCBI to identify who uses the PubMed API)
- a PubMed keyword
- a publication year or range (e.g. `2018-2022`)

**Tips:**
- Use keywords from **similar fields** for both groups (e.g. `breast cancer` and `colorectal cancer`). Fields with very different citation levels make the test results meaningless.
- Use the **same year range** for both groups, and avoid recent years: articles need 3 full years after publication to have a complete target.

Each script can also be run on its own, in this order:
1. `pubmedServices.py` – searches PubMed and extracts contacts
2. `openAlex.py` – adds article metadata and citations
3. `orcid.py` – confirms authors and current affiliation
4. `authorWorks.py` – fetches other articles of each researcher
5. `SCImago.py` – adds journal SJR and quartile
6. `model.py` – trains and evaluates the models
7. `order.py` – builds the researcher ranking

Each one reads the most recent file created by the previous step.

## Limitations and next steps
- Few features: author h-index, article type or funding could improve the model.
- At most 50 articles per researcher are fetched from OpenAlex.
- Next steps:
    This is an initial prototype. Integration into the FindUrTutor app still requires: automatic model selection, background execution, removal of manual input and intermediate Excel files, saving the trained model, automated tests, parallel API requests
## Tech stack
- Python, pandas, scikit-learn, Biopython, requests

## Status
Work in progress. Academic project (Artificial Intelligence course, ISLA, 2026/27).

## Note
Academic, non-commercial project. Use of the APIs follows their respective terms of use.

## License
MIT
