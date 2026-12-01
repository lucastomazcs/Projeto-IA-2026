from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path

from backend.routes.anuncios import router as anuncios_router
from backend.web_app import router as web_router


# Criando a aplicação FastAPI
app = FastAPI(
    title="API de Análise de Concorrência",
    description="Sistema inteligente de comparação de preços de eletrônicos",
    version="1.0.0"
)


# Registrando as rotas dos anúncios
app.include_router(anuncios_router)
app.include_router(web_router)


# Rota principal
@app.get("/")
def inicio():
    return FileResponse(Path(__file__).resolve().parents[1] / "frontend" / "index.html")


# Rota para verificar o funcionamento
@app.get("/status")
def verificar_status():
    return {
        "status": "online",
        "mensagem": "Backend funcionando corretamente!"
    }


app.mount("/", StaticFiles(directory=Path(__file__).resolve().parents[1] / "frontend"), name="frontend")
