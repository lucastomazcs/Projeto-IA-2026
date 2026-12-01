"""Catalog-only AI identification, matching and pricing API."""

import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from threading import Lock
from uuid import uuid4

import httpx
from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel, Field, model_validator
from typing import Literal

from backend.charts import render_charts
from backend.input_params import CATEGORIES, CONDITIONS
from backend.pricing import recommend_price
from backend.price_model import estimate_price, load_model as load_price_model
from backend.product_matching import MatchingModelError, available_products, match_product, MODEL_NAME, CATALOG_PATH, ADS_PATH, _read_csv, runtime_threshold, normalize_words
from backend.vision import VisionError, identify_product

router = APIRouter(prefix="/api")
executor = ThreadPoolExecutor(max_workers=1)
jobs = {}
jobs_lock = Lock()
logger = logging.getLogger(__name__)


class AnalysisInput(BaseModel):
    product: str = Field(min_length=2, max_length=240)
    category: str = ""
    condition: Literal["Novo", "Usado"] = "Novo"
    source: Literal["catalog"] = "catalog"
    cost: float = Field(default=120, ge=0, le=1_000_000, allow_inf_nan=False)
    shipping: float = Field(default=15, ge=0, le=1_000_000, allow_inf_nan=False)
    fixed_fee: float = Field(default=0, ge=0, le=1_000_000, allow_inf_nan=False)
    fees: float = Field(default=12, ge=0, lt=100, allow_inf_nan=False)
    margin: float = Field(default=20, ge=0, lt=100, allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_values(self):
        self.product = self.product.strip()
        if len(self.product) < 2:
            raise ValueError("Informe marca e modelo do produto.")
        if self.category and self.category not in CATEGORIES:
            raise ValueError("Categoria inválida.")
        if self.fees + self.margin >= 100:
            raise ValueError("Taxas e margem devem somar menos que 100%.")
        return self


def create_job(work):
    identifier = uuid4().hex
    with jobs_lock:
        expired = [key for key, value in jobs.items() if value["status"] in {"done", "error"} and time.time() - value["created"] > 1800]
        for key in expired:
            jobs.pop(key)
        if sum(value["status"] in {"queued", "running"} for value in jobs.values()) >= 4:
            raise HTTPException(429, "Há análises em andamento. Aguarde a conclusão.")
        if len(jobs) >= 50:
            completed = [key for key, value in jobs.items() if value["status"] in {"done", "error"}]
            if completed:
                jobs.pop(completed[0])
        jobs[identifier] = {"status": "queued", "message": "Aguardando a análise anterior...", "created": time.time()}

    def progress(message):
        with jobs_lock:
            jobs[identifier].update(status="running", message=message)

    def run():
        try:
            result = work(progress)
            with jobs_lock:
                jobs[identifier].update(status="done", message="Análise concluída", result=result)
        except (ValueError, MatchingModelError, VisionError) as exc:
            with jobs_lock:
                jobs[identifier].update(status="error", message=str(exc))
        except Exception:
            logger.exception("Falha na análise %s", identifier)
            with jobs_lock:
                jobs[identifier].update(status="error", message="Não foi possível concluir a análise. Tente novamente.")

    executor.submit(run)
    return {"job_id": identifier}


@router.get("/catalog")
def catalog():
    return {"categories": CATEGORIES, "conditions": CONDITIONS, "total_products": len(_read_csv(CATALOG_PATH)),
            "total_ads": len(_read_csv(ADS_PATH)), "matching_model": MODEL_NAME, "threshold": runtime_threshold(),
            "products": {category: available_products(category) for category in CATEGORIES}}


@router.get("/vision/status")
def vision_status():
    model = os.getenv("OLLAMA_VISION_MODEL", "gemma3:4b")
    try:
        response = httpx.get("http://127.0.0.1:11434/api/tags", timeout=2, trust_env=False)
        response.raise_for_status()
        installed = next((row for row in response.json().get("models", []) if row.get("name") == model), None)
        ready = installed is not None and ("capabilities" not in installed or "vision" in installed["capabilities"])
        if installed is not None and not ready:
            return {"ready": False, "model": model, "message": "O modelo configurado não aceita imagens. Escolha um modelo com visão."}
        return {"ready": ready, "model": model, "message": "Modelo local pronto" if ready else f"Baixe o modelo com ollama pull {model}"}
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        return {"ready": False, "model": model, "message": "Instale e inicie o Ollama para usar fotos gratuitamente."}


@router.get("/price-model/report")
def price_model_report():
    return load_price_model()["report"]


@router.get("/jobs/{identifier}")
def job_status(identifier: str):
    with jobs_lock:
        if identifier in jobs and jobs[identifier]["status"] in {"done", "error"} and time.time() - jobs[identifier]["created"] > 1800:
            jobs.pop(identifier)
        if identifier not in jobs:
            raise HTTPException(404, "Análise expirada. Inicie uma nova busca.")
        return dict(jobs[identifier])


def analysis_result(values, listings, candidates, reason, notices, price_ai=None):
    price_rows = [row for row in listings if row.get("price_verified") and row["condicao"] == values.condition and row.get("equivalent", True)]
    price_ai = price_ai or {"available": False, "used": False, "estimate": None, "reason": "Sem equivalentes suficientes para estimar com IA."}
    learned = price_ai["estimate"] if price_ai.get("used") else None
    result = recommend_price(values.cost + values.shipping, values.fixed_fee, values.fees / 100,
                             values.margin / 100, [row["preco"] for row in price_rows], learned_price=learned)
    profit = None
    realized_margin = None
    if result.suggested_price is not None:
        profit = result.suggested_price * (1 - values.fees / 100) - values.cost - values.shipping - values.fixed_fee
        realized_margin = profit / result.suggested_price * 100
    return {"product": values.product, "source": values.source, "pricing": asdict(result), "profit": profit,
            "realized_margin": realized_margin, "listings": [{key: value for key, value in row.items() if not key.startswith("_")} for row in listings], "candidates": candidates,
            "priced_listings": len(price_rows), "equivalent_listings": sum(row.get("equivalent", True) for row in listings), "notices": notices, "reason": reason,
            "price_ai": price_ai, "inputs": values.model_dump(), "charts": render_charts(result, price_rows, values.model_dump(), price_ai)}


@router.post("/vision", status_code=202)
async def photo_identification(photo: UploadFile = File(...), label: UploadFile | None = File(default=None)):
    images = []
    try:
        for upload in (photo, label):
            if upload is None:
                continue
            data = await upload.read(10 * 1024 * 1024 + 1)
            if not data or len(data) > 10 * 1024 * 1024:
                raise HTTPException(400, "Envie cada imagem com até 10 MB.")
            images.append(data)
    finally:
        await photo.close()
        if label is not None:
            await label.close()

    def work(progress):
        progress("A IA está lendo o produto e a etiqueta. O primeiro carregamento pode demorar...")
        result = identify_product(images[0], label=images[1] if len(images) > 1 else None)
        response = {**result.model_dump(), "query": result.query, "catalog_product": None,
                    "catalog_status": "insufficient", "alternatives": [], "brand_models": []}
        # Catalog choices are metadata suggestions, never an inferred visual model.
        brand_models = [row for row in _read_csv(CATALOG_PATH)
                        if result.brand.strip() and normalize_words(row["marca"]) == normalize_words(result.brand)]
        response["brand_models"] = [{"product_id": row["produto_id"], "brand": row["marca"], "model": row["modelo"],
            "category": row["categoria"], "query": row["marca"] + " " + row["modelo"]}
            for row in sorted(brand_models, key=lambda row: (row["categoria"] != result.category, row["categoria"], row["modelo"]))]
        if result.model.strip():
            progress("Comparando a identificação visual com os modelos do catálogo...")
            matching = match_product(result.query, result.category)
            response.update(catalog_product=matching["product"],
                            catalog_status=matching.get("ai", {}).get("status", "not_found"),
                            alternatives=[row for row in matching.get("ai", {}).get("alternatives", []) if row["compatible"]])
        return response

    return create_job(work)


@router.post("/analysis", status_code=202)
def analyze(values: AnalysisInput):
    def work(progress):
        progress("Gerando o embedding e comparando os anúncios do catálogo pela IA...")
        matching = match_product(values.product, values.category, values.condition)
        listings = [{**row, "price_verified": True} for row in matching["listings"]]
        progress("A IA de preço está estimando o valor a partir dos anúncios equivalentes...")
        price_ai = estimate_price([row["preco"] for row in listings],
            matching["product"]["categoria"] if matching["product"] else values.category, values.condition)
        progress("Validando os modelos selecionados e calculando preços e gráficos...")
        result = analysis_result(values, listings, matching.get("candidates", 0), matching["reason"],
                                 ["Catálogo de demonstração: todos os anúncios e preços são sintéticos."], price_ai)
        result["ai"] = matching.get("ai", {"status": "not_found", "model": MODEL_NAME,
            "candidates": matching.get("candidates", 0), "accepted": 0, "rejected": 0,
            "alternatives": [], "rejected_examples": []})
        result["matched_product"] = matching["product"]
        return result

    return create_job(work)
