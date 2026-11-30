import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression
from sklearn.pipeline import make_pipeline

# Caminhos passados pelo automation.py: <ficheiro de treino> <ficheiro de teste>
if len(sys.argv) == 3:
    TRAIN_FILE, TEST_FILE = sys.argv[1], sys.argv[2]
else:
    TRAIN_FILE = "contacts/contacts1_SCImago.xlsx"
    TEST_FILE = "contacts/contacts2_SCImago.xlsx"

TARGET = "Citations next 3 years"
SEED = 42
MIN_FIELD_COUNT = 10  # áreas com menos artigos (no treino) são agrupadas em "Other"
QUARTILE_MAP = {"Q1": 1, "Q2": 2, "Q3": 3, "Q4": 4}  # "-" e vazios ficam NaN


def value_in_pub_year(row, prefix):
    return row.get(f"{prefix} {row['Year']}")


def load_rows(path):
    # Uma linha por par investigador-artigo, como vem do SCImago.py
    df = pd.read_excel(path)
    # SJR e quartil da revista no ano de publicação de cada artigo
    df["sjr"] = pd.to_numeric(df.apply(value_in_pub_year, axis=1, prefix="SJR"), errors="coerce")
    df["quartile"] = df.apply(value_in_pub_year, axis=1, prefix="Quartile").map(QUARTILE_MAP)
    return df


def unique_articles(df):
    # Cada artigo aparece uma vez por cada coautor da lista: ficar só com uma linha por artigo
    return df.drop_duplicates(subset="PMID").reset_index(drop=True)


def researcher_ids(df):
    # Identifica o investigador pelo ORCID e pelo email (para quem não tem ORCID)
    return set(df["ORCID"].dropna()) | set(df["Email"].dropna().str.lower())


def build_features(df, fields):
    # Áreas fixadas pelo treino: as que não estão na lista passam a "Other",
    # para o treino e o teste terem exatamente as mesmas colunas
    field = df["Field"].where(df["Field"].isin(fields), "Other").fillna("Other")
    field = pd.Categorical(field, categories=list(fields) + ["Other"])
    field_dummies = pd.get_dummies(field, prefix="field", dtype=float).set_index(df.index)

    X = pd.concat([df[["Year", "Number of authors", "sjr", "quartile"]].astype(float), field_dummies], axis=1)
    X["Number of authors"] = np.log1p(X["Number of authors"])
    X["sjr"] = np.log1p(X["sjr"])
    # log1p = log(1 + x): reduz o peso dos artigos com muitíssimas citações e aceita zeros
    y = np.log1p(df[TARGET].astype(float).to_numpy())
    return X, y


# 1. Ler os dois grupos de investigadores
train_rows = load_rows(TRAIN_FILE)
test_rows = load_rows(TEST_FILE)
print(f"Training: {TRAIN_FILE}\nTest:     {TEST_FILE}\n")

# Investigadores que estão nos dois grupos: retirar do teste. Tem de ser feito antes de
# tirar os duplicados por PMID, senão perdem-se as linhas dos outros coautores
train_ids = researcher_ids(train_rows)
in_train = test_rows["ORCID"].isin(train_ids) | test_rows["Email"].str.lower().isin(train_ids)
test_rows = test_rows[~in_train]
print(f"{in_train.sum()} rows removed from test (researchers already in training)")

train_df = unique_articles(train_rows)
test_df = unique_articles(test_rows)

# Artigos com coautores nos dois grupos: retirar do teste, porque o modelo já os viu no treino
shared = test_df["PMID"].isin(train_df["PMID"])
test_df = test_df[~shared].reset_index(drop=True)
print(f"{shared.sum()} articles removed from test (already in training)")

# Artigos sem alvo (ainda não passaram 3 anos completos): o sklearn não aceita NaN no y
train_missing = train_df[TARGET].isna()
test_missing = test_df[TARGET].isna()
train_df = train_df[~train_missing].reset_index(drop=True)
test_df = test_df[~test_missing].reset_index(drop=True)
print(f"{train_missing.sum()} training and {test_missing.sum()} test articles removed (no target yet)")

if train_df.empty:
    sys.exit("No training articles with a complete target: choose older publication years")
print(f"Training articles: {len(train_df)} | test articles: {len(test_df)}")

if test_df.empty:
    sys.exit("No articles left for testing: both groups have the same researchers")

# 2. Features, com as áreas escolhidas só a partir do treino
field_counts = train_df["Field"].value_counts()
common_fields = field_counts[field_counts >= MIN_FIELD_COUNT].index
X_train, y_train = build_features(train_df, common_fields)
X_test, y_test = build_features(test_df, common_fields)
feature_names = list(X_train.columns)


# 3. Modelos (o imputer preenche SJR/quartil em falta com a mediana do treino)
def build(model):
    return make_pipeline(SimpleImputer(strategy="median"), model)


models = {
    "Baseline (mean)": build(DummyRegressor(strategy="mean")),
    "Linear Regression": build(LinearRegression()),
    "Random Forest": build(RandomForestRegressor(n_estimators=300, min_samples_leaf=5,
                                                 random_state=SEED)),
    "Gradient Boosting": build(GradientBoostingRegressor(n_estimators=200, learning_rate=0.05,
                                                         max_depth=3, random_state=SEED)),
}

# 4. Treinar com o grupo 1 e avaliar no grupo 2
y_test_real = np.expm1(y_test)
results = []  # métricas de cada modelo, para gravar no fim
print("\nMetrics on log scale (MAE, RMSE, R2) and MAE in real number of citations")
print(f"{'Model':<20}{'MAE':>8}{'RMSE':>8}{'R2':>8}{'MAE cit.':>10}")
for name, model in models.items():
    model.fit(X_train, y_train)
    predicted = model.predict(X_test)

    error = y_test - predicted
    mae = np.mean(np.abs(error))
    rmse = np.sqrt(np.mean(error ** 2))
    r2 = 1 - np.sum(error ** 2) / np.sum((y_test - y_test.mean()) ** 2)
    mae_citations = np.mean(np.abs(y_test_real - np.expm1(predicted)))
    print(f"{name:<20}{mae:>8.3f}{rmse:>8.3f}{r2:>8.3f}{mae_citations:>10.1f}")
    results.append({"Model": name, "MAE": mae, "RMSE": rmse, "R2": r2, "MAE citations": mae_citations})

# 5. Importância das features (Gradient Boosting treinado com o grupo 1)
importances = models["Gradient Boosting"][-1].feature_importances_
width = max(len(name) for name in feature_names) + 3
print("\nFeature importance (Gradient Boosting):")
for i in np.argsort(importances)[::-1]:
    print(f"  {feature_names[i]:<{width}}{importances[i]:.3f}")

# 5b. Previsões da Gradient Boosting para cada par investigador-artigo do teste (usadas pelo order.py)
test_df["Predicted Citations"] = np.expm1(models["Gradient Boosting"].predict(X_test)).round(1)
predictions = test_rows.merge(test_df[["PMID", "Predicted Citations"]], on="PMID")

# 6. Gravar métricas e importâncias em results/, com data e hora no nome
#    para não apagar os testes anteriores
output_dir = Path(__file__).resolve().parent / "results"
output_dir.mkdir(exist_ok=True)
timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M")
output_file = output_dir / f"metrics_{timestamp}.xlsx"

info = pd.DataFrame({
    "Item": ["Training file", "Test file", "Training articles", "Test articles"],
    "Value": [Path(TRAIN_FILE).name, Path(TEST_FILE).name, len(train_df), len(test_df)],
})
importance_df = pd.DataFrame({"Feature": feature_names, "Importance": importances}) \
    .sort_values("Importance", ascending=False)

with pd.ExcelWriter(output_file) as writer:
    pd.DataFrame(results).round(3).to_excel(writer, sheet_name="Metrics", index=False)
    importance_df.round(3).to_excel(writer, sheet_name="Importance", index=False)
    info.to_excel(writer, sheet_name="Data", index=False)
    predictions.to_excel(writer, sheet_name="Predictions", index=False)
print(f"\nResults saved to {output_file}")
