from fastapi import APIRouter, HTTPException, Query
from typing import Literal

from backend.services.anuncios_service import (
    listar_anuncios,
    buscar_anuncios,
    filtrar_anuncios
)

from backend.services.comparacao_service import comparar_precos
from backend.product_matching import MatchingModelError, match_product
from backend.input_params import CATEGORIES


# Agrupa as rotas relacionadas aos anúncios
router = APIRouter(
    prefix="/anuncios",
    tags=["Anúncios"]
)


# Rota para listar todos os anúncios
@router.get("")
def listar():
    return listar_anuncios()


# Rota para pesquisar anúncios pelo título
@router.get("/buscar")
def buscar(termo: str):
    return buscar_anuncios(termo)


# Rota para comparar preços de um produto
@router.get("/comparar/{produto_id}")
def comparar(produto_id: str):

    resultado = comparar_precos(produto_id)

    if resultado is None:
        raise HTTPException(
            status_code=404,
            detail="Produto não encontrado ou sem preços válidos."
        )

    return resultado

@router.get("/filtrar")
def filtrar(
    categoria: str | None = None,
    marca: str | None = None
):
    return filtrar_anuncios(
        categoria=categoria,
        marca=marca
    )


@router.get("/equivalentes")
def equivalentes(
    produto: str = Query(min_length=2, max_length=240),
    categoria: str | None = None,
    condicao: Literal["Novo", "Usado"] = "Novo",
):
    """Localiza e ranqueia anúncios equivalentes pelo catálogo local."""
    if categoria and categoria not in CATEGORIES:
        raise HTTPException(status_code=422, detail="Categoria inválida.")
    try:
        resultado = match_product(produto, categoria or "", condicao)
    except MatchingModelError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if resultado["product"] is None:
        raise HTTPException(status_code=404, detail=resultado["reason"])
    return resultado

