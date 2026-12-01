"""Learn a comparable-based synthetic listing price, with product-held-out evaluation.

The target listing is excluded from its price context. Product IDs, reference
prices, seller costs and target prices are never model features.
"""

from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from decimal import Decimal, ROUND_HALF_UP
import json
import logging
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import ExtraTreesRegressor
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_absolute_percentage_error
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from backend.product_matching import ADS_PATH, ROOT, _read_csv

VERSION = "price-regression-v1"
MIN_COMPARABLES = 5
ARTIFACT = ROOT / ".runtime" / "price_estimator.joblib"
REPORT_PATH = ROOT / "docs" / "price_model_results.json"
NUMERIC = ["mean", "std", "q25", "q75", "low", "high", "n"]
logger = logging.getLogger(__name__)


def features(prices, category: str) -> dict:
    prices = np.asarray(prices, dtype=float)
    if len(prices) < MIN_COMPARABLES or not np.isfinite(prices).all() or (prices <= 0).any():
        raise ValueError("São necessários pelo menos cinco preços positivos e finitos.")
    median = float(np.median(prices))
    return {"mean": float(np.mean(prices) / median - 1), "std": float(np.std(prices) / median),
            "q25": float(np.quantile(prices, .25) / median - 1), "q75": float(np.quantile(prices, .75) / median - 1),
            "low": float(np.min(prices) / median - 1), "high": float(np.max(prices) / median - 1),
            "n": min(len(prices), 11), "category": category}


@dataclass
class Samples:
    x: pd.DataFrame
    y: np.ndarray
    medians: np.ndarray
    means: np.ndarray
    lows: np.ndarray
    highs: np.ndarray
    target_ids: list
    context_ids: list


def make_samples(rows: list[dict], product_ids: list[str], training=False) -> Samples:
    groups = defaultdict(list)
    for row in rows:
        if row["produto_id"] in product_ids:
            groups[row["produto_id"]].append(row)
    rng = np.random.default_rng(702)
    inputs, targets, medians, means, lows, highs, target_ids, contexts = [], [], [], [], [], [], [], []
    for product_id in product_ids:
        for target in groups[product_id]:
            pool = [row for row in groups[product_id] if row["anuncio_id"] != target["anuncio_id"]
                    and row["condicao"] == target["condicao"]]
            if len(pool) < MIN_COMPARABLES:
                continue
            sizes = sorted({MIN_COMPARABLES, min(8, len(pool)), len(pool)}) if training else [len(pool)]
            for size in sizes:
                subset = [pool[int(i)] for i in rng.choice(len(pool), size, replace=False)]
                prices = np.asarray([float(row["preco_brl"]) for row in subset])
                inputs.append(features(prices, target["categoria"]))
                targets.append(float(target["preco_brl"]))
                medians.append(float(np.median(prices)))
                means.append(float(np.mean(prices)))
                lows.append(float(min(prices)))
                highs.append(float(max(prices)))
                target_ids.append(target["anuncio_id"])
                contexts.append([row["anuncio_id"] for row in subset])
    return Samples(pd.DataFrame(inputs), np.array(targets), np.array(medians), np.array(means),
                   np.array(lows), np.array(highs), target_ids, contexts)


def fingerprint() -> str:
    return sha256(ADS_PATH.read_bytes() + VERSION.encode() + sklearn.__version__.encode()).hexdigest()


def metrics(actual, predicted) -> dict:
    return {"mae_brl": round(float(mean_absolute_error(actual, predicted)), 4),
            "mape_percent": round(float(mean_absolute_percentage_error(actual, predicted) * 100), 4)}


def predict_samples(model, samples: Samples):
    prediction = samples.medians * np.exp(model.predict(samples.x))
    return np.clip(prediction, samples.lows, samples.highs)


def pipeline(regressor):
    return make_pipeline(ColumnTransformer([
        ("numeric", StandardScaler(), NUMERIC),
        ("category", OneHotEncoder(handle_unknown="ignore", sparse_output=False), ["category"]),
    ]), regressor)


def train_model() -> dict:
    rows = _read_csv(ADS_PATH)
    product_ids = sorted({row["produto_id"] for row in rows})
    development_pool, test_ids = train_test_split(product_ids, test_size=.22, random_state=73)
    train_ids, development_ids = train_test_split(development_pool, test_size=.25, random_state=19)
    train = make_samples(rows, train_ids, training=True)
    development = make_samples(rows, development_ids)
    test = make_samples(rows, test_ids)
    candidates = {
        "Ridge": pipeline(Ridge(alpha=30)),
        "Extra Trees": pipeline(ExtraTreesRegressor(n_estimators=100, min_samples_leaf=20,
                                                      random_state=73, n_jobs=1)),
    }
    scores = {}
    for name, model in candidates.items():
        model.fit(train.x, np.log(train.y / train.medians))
        scores[name] = metrics(development.y, predict_samples(model, development))
    selected = min(scores, key=lambda name: scores[name]["mape_percent"])
    model = candidates[selected]
    dev_median = metrics(development.y, development.medians)
    dev_mean = metrics(development.y, development.means)
    adopted = all(scores[selected][key] < min(dev_median[key], dev_mean[key]) for key in dev_median)
    report = {
        "version": VERSION, "dataset_sha256": sha256(ADS_PATH.read_bytes()).hexdigest(),
        "artifact_fingerprint": fingerprint(), "sklearn_version": sklearn.__version__, "synthetic": True,
        "task": "Estimar preço de um anúncio sintético a partir de outros anúncios equivalentes; não otimiza vendas.",
        "selection": "Menor MAPE no desenvolvimento; uso automático exige MAE e MAPE menores que mediana e média no desenvolvimento.",
        "selected_model": selected, "adopted": adopted,
        "features": NUMERIC + ["category"],
        "split": {"train_ids": sorted(train_ids), "development_ids": sorted(development_ids), "test_ids": sorted(test_ids)},
        "counts": {"train_products": len(train_ids), "development_products": len(development_ids), "test_products": len(test_ids),
                   "training_contexts": len(train.y), "development_predictions": len(development.y), "test_predictions": len(test.y)},
        "development": {"candidates": scores, "median": dev_median, "mean": dev_mean},
        "test": {"model": metrics(test.y, predict_samples(model, test)), "median": metrics(test.y, test.medians),
                 "mean": metrics(test.y, test.means)},
        "limits": ["Avaliação exploratória: o conjunto sintético já foi inspecionado durante o desenvolvimento.",
                   "Os comparáveis do produto de teste são contexto de entrada, sem incluir o anúncio alvo.",
                   "Pesos ajustados apenas nos produtos de treino; desenvolvimento escolhe o modelo e o critério de uso.",
                   "Não mede preço ideal, demanda, probabilidade de venda nem desempenho em dados reais."],
    }
    return {"fingerprint": fingerprint(), "model": model, "report": report,
            "categories": sorted({row["categoria"] for row in rows if row["produto_id"] in train_ids}),
            "conditions": sorted({row["condicao"] for row in rows if row["produto_id"] in train_ids})}


@lru_cache(maxsize=1)
def load_model() -> dict:
    if ARTIFACT.exists():
        try:
            bundle = joblib.load(ARTIFACT)  # only this locally trained, ignored artifact is loaded
            if bundle.get("fingerprint") == fingerprint():
                return bundle
        except Exception:
            logger.warning("Artefato de preço inválido; recalculando a partir do CSV local.")
    return train_model()


def estimate_price(prices: list[float], category: str, condition: str) -> dict:
    unavailable = {"available": False, "used": False, "estimate": None, "model": None,
                   "reason": "A IA precisa de pelo menos cinco anúncios equivalentes para estimar o preço."}
    if len(prices) < MIN_COMPARABLES:
        return unavailable
    try:
        row = features(prices, category)
        bundle = load_model()
        if category not in bundle["categories"] or condition not in bundle["conditions"]:
            return {**unavailable, "reason": "Categoria ou condição fora dos dados de treinamento do modelo de preço."}
        raw = float(np.median(prices) * np.exp(bundle["model"].predict(pd.DataFrame([row]))[0]))
        if not np.isfinite(raw) or raw <= 0:
            raise ValueError("Estimativa inválida")
        estimate = float(Decimal(str(float(np.clip(raw, min(prices), max(prices))))).quantize(Decimal('.01'), rounding=ROUND_HALF_UP))
        if estimate <= 0:
            raise ValueError("Estimativa inferior a um centavo")
        report = bundle["report"]
        return {"available": True, "used": report["adopted"], "estimate": estimate,
                "model": report["selected_model"], "comparables": len(prices), "median": round(float(np.median(prices)), 2),
                "reason": ("Regressão treinada nos anúncios sintéticos: a IA aprende ajustes sobre a mediana usando a distribuição dos comparáveis."
                           if report["adopted"] else "O modelo não superou as referências no desenvolvimento; a recomendação mantém a mediana."),
                "evaluation": {"test": report["test"], "counts": report["counts"], "exploratory": True},
                "development_approved": report["adopted"]}
    except Exception:
        logger.exception("Não foi possível estimar o preço com o modelo de regressão")
        return {**unavailable, "reason": "Estimativa por IA indisponível; a recomendação usa os comparáveis e os custos."}


if __name__ == "__main__":
    bundle = train_model()
    ARTIFACT.parent.mkdir(parents=True, exist_ok=True)
    temporary = ARTIFACT.with_suffix('.tmp')
    joblib.dump(bundle, temporary)
    temporary.replace(ARTIFACT)
    temporary_report = REPORT_PATH.with_suffix('.tmp')
    temporary_report.write_text(json.dumps(bundle["report"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary_report.replace(REPORT_PATH)
    print(json.dumps({key: bundle["report"][key] for key in ("selected_model", "adopted", "counts", "test")}, ensure_ascii=False, indent=2))
