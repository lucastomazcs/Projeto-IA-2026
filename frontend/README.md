# Interface web do Precifica

`index.html` apresenta o projeto; `app.html` integra descrição, catálogo, fotos do produto e da etiqueta, decisão da IA, anúncios sintéticos e gráficos. `app.js` consulta somente a API local FastAPI. Não existe mecanismo de busca na internet.

Execute `.venv\Scripts\python.exe iniciar.py` na raiz e abra http://127.0.0.1:8000/app.html. O reconhecimento visual exige o Ollama local com o modelo instalado. Consulte o README da raiz para configuração e limites.
