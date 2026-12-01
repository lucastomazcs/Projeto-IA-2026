# Precifica — IA para comparação de produtos e precificação

Aplicação web acadêmica com HTML/CSS/JavaScript, FastAPI e gráficos SVG gerados em Python. A única fonte de anúncios é o catálogo sintético: **41 modelos, 492 anúncios e 3.483 pares rotulados**. Não existe busca em marketplaces ou mecanismos de pesquisa.

## Executar

Em PowerShell, na raiz do projeto:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe iniciar.py
```

Se o ambiente já estiver instalado, execute apenas o último comando. Abra http://127.0.0.1:8000/app.html para a aplicação ou http://127.0.0.1:8000/ para a apresentação comercial.

O primeiro uso baixa o Sentence Transformers se ele não estiver no cache. Com os modelos instalados, a comparação dos anúncios e a identificação visual usam processamento local. Não há API paga.

## O que a IA faz

1. **Identificação visual:** o Gemma 3 4B, executado pelo Ollama, lê marca, código do modelo e especificações legíveis em uma ou duas fotos.
2. **Recuperação semântica:** o Sentence Transformers multilíngue gera embeddings da descrição e dos títulos e compara todos os anúncios da categoria e condição por cosseno. Nenhum produto é aceito apenas porque o código é igual.
3. **Validação técnica:** diferenças de modelo, marca, capacidade e edição vetam correspondências. Quando mais de um modelo é compatível, a IA pede detalhes antes de comparar preços.
4. **IA de preço:** um regressor Extra Trees aprende ajustes sobre a mediana a partir da distribuição dos preços equivalentes e da categoria. A adoção depende de superar mediana e média no desenvolvimento; os custos não são usados como alvo nem como característica da previsão.
5. **Alternativas:** dois índices semânticos (títulos dos anúncios e descrições canônicas dos modelos) ordenam opções para conferência. A ordenação usa 70% do melhor score de anúncio e 30% do score canônico. Esses pesos são heurísticos; não são uma probabilidade calibrada nem substituem a regra de aceitação.
6. **Explicação:** a interface destaca o produto encontrado, candidatos analisados, anúncios selecionados, descartes, limiar e exemplos de conflitos. Similaridade textual não representa confiança probabilística.

Os modelos pré-treinados utilizados são `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` e `gemma3:4b`. Não houve fine-tuning dos pesos desses dois modelos. O regressor de preço, por sua vez, é treinado nos dados sintéticos locais. As melhorias desta versão estão no processamento, na integração entre visão e catálogo, na ordenação semântica e nas proteções contra decisões ambíguas. Não afirmamos aumento de acurácia sem uma nova avaliação independente.

## Fotos do produto e da etiqueta

Instale o Ollama oficial e execute `ollama pull gemma3:4b`. O serviço precisa estar disponível em http://127.0.0.1:11434. O iniciador também reconhece o Ollama portátil instalado em `.runtime/ollama`, com modelos em `.runtime/models`. Essas pastas não são versionadas. É possível configurar outro modelo com visão pela variável `OLLAMA_VISION_MODEL`.

Na opção **Enviar foto**, envie uma foto do produto ou da etiqueta. Uma segunda foto da caixa ou etiqueta é opcional. Cada imagem deve ser JPG, PNG ou WebP, ter até 10 MB e até 25 megapixels. As imagens são recodificadas em memória sem os metadados originais e enviadas somente ao serviço local.

A IA deve transcrever o código/nome visível. O backend não aceita uma marca ou um modelo que não apareça na transcrição produzida pela própria IA. Essa é uma verificação de consistência, não uma comprovação independente de OCR: a transcrição também pode errar. O usuário confere a leitura antes da comparação. Se o Ollama abortar por repetição de tokens, o backend faz no máximo uma nova tentativa com JSON simplificado e parâmetros contra repetição, preservando todas as validações do resultado e o orçamento total de três minutos. Falhas persistentes de repetição são diferenciadas de erros reais de memória.

A identificação é comparada com o catálogo. O resultado pode ser **modelo encontrado**, **versão ambígua**, **fora do catálogo** ou **informação insuficiente**. Só o logotipo ou a aparência pode não distinguir versões. Não são inferidos RAM, SSD ou capacidades invisíveis. Na ausência de um modelo legível, a aplicação lista os modelos da marca reconhecida presentes no catálogo, priorizando a categoria detectada. O usuário escolhe modelo e versão em uma lista e confirma antes de comparar. Essas opções são metadados do catálogo, não uma predição visual de qual modelo é mais provável. Também é possível enviar uma etiqueta melhor ou completar a descrição manualmente. Uma opção de versão escolhida pelo usuário é uma confirmação manual, não uma descoberta automática da foto.

Não há classificador treinado em fotos próprias dos 41 produtos. A validação atual da visão usa testes de contrato simulados e ensaios controlados com etiquetas de teste, não uma avaliação de reconhecimento em fotos reais.

## Preços e gráficos

Depois da seleção pela IA, fórmulas calculam o mínimo por `(custo + frete + tarifa fixa) / (1 − taxa − margem)`, arredondando para cima ao centavo. Com pelo menos cinco anúncios equivalentes, categoria e condição cobertas no treinamento, o modelo de preço gera uma estimativa. Quando aprovado no desenvolvimento, essa estimativa passa a ser a referência da recomendação; se ela estiver abaixo do mínimo, a fórmula preserva o custo e a margem, sem alterar o valor originalmente previsto. Caso a IA esteja indisponível ou sem dados suficientes, a referência volta a ser a mediana. Sem equivalentes, mostra apenas a sugestão pelos custos, sem inventar concorrentes.

Os gráficos mostram a comparação entre estimativa da IA, mediana e sugestão final, os preços do catálogo, a composição da venda e a simulação de margem. Todos os preços dos anúncios são fictícios. Esta versão não representa o mercado real nem prevê demanda ou vendas.

## Aprendizado e avaliação do preço

Execute `.venv\Scripts\python.exe -m backend.price_model` para reproduzir o treinamento e gravar `docs/price_model_results.json`. O artefato fica em `.runtime/price_estimator.joblib`, ignorado no Git. Na ausência de um artefato compatível, a aplicação treina o modelo em memória; ele é reutilizado durante o processo. A compatibilidade considera o CSV, a versão do algoritmo e a versão do scikit-learn. O relatório também pode ser consultado em `/api/price-model/report`.

A tarefa é estimar o preço de **outro anúncio sintético**, recebendo preços de anúncios equivalentes já conhecidos. Não é uma previsão sem comparáveis nem uma otimização de lucro ou de probabilidade de venda. O alvo nunca participa do seu próprio contexto. A mediana do contexto é a âncora; a regressão aprende a correção multiplicativa com média relativa, desvio, quartis, mínimo, máximo, quantidade e categoria. Produto_id, preço de referência fictício, custos e o preço-alvo não são características do modelo. A estimativa bruta é limitada à faixa observada dos comparáveis; depois, a proteção financeira pode elevar a sugestão final acima dessa faixa.

Foram separados 23 produtos para ajuste, 8 para desenvolvimento e 10 para avaliação, sem produtos compartilhados entre os grupos (sementes 73 e 19). Os 276 anúncios de ajuste geram 828 contextos com 5, 8 ou 11 outros anúncios. São várias visões dos mesmos alvos, não 828 observações independentes. Cada alvo de desenvolvimento e avaliação recebe os outros 11 anúncios do seu produto como contexto de entrada; esses preços de contexto são conhecidos na tarefa e não são usados para ajustar os pesos.

Ridge e Extra Trees são comparados no desenvolvimento; o menor MAPE escolhe o modelo. Seu uso automático exige MAE e MAPE menores que as duas referências (mediana e média) no desenvolvimento. O grupo de avaliação não controla essa escolha. O modelo servido permanece o mesmo que foi ajustado nos 23 produtos, sem ajuste posterior nos produtos de avaliação.

Resultados exploratórios em 120 anúncios dos 10 produtos de avaliação:

| Método | MAE em reais | MAPE |
| --- | ---: | ---: |
| Extra Trees | 31,14 | 7,19% |
| Mediana dos comparáveis | 47,53 | 9,41% |
| Média dos comparáveis | 43,75 | 8,45% |

Esses números medem erro de preço de anúncio sintético. O conjunto já foi inspecionado durante o desenvolvimento e os resultados são exploratórios; não constituem uma avaliação final independente nem demonstram melhora em anúncios reais. Não são uma margem de erro garantida por produto. Dados reais de transações, demanda e tempo de venda seriam necessários para estudar preço ótimo de venda.

## Testes e avaliação

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
node --check frontend/app.js
.\.venv\Scripts\python.exe -m backend.product_matching
```

O último comando recalcula as métricas de pares e grava `docs/matching_results.json`. O limiar é escolhido apenas nos produtos de desenvolvimento; os produtos de teste são separados. Leia `docs/matching_avaliacao.md` para resultados e limitações. Os números são exploratórios em dados sintéticos e não avaliam visão. A nova ordenação de alternativas não é avaliada pelas métricas de pares.

## Windows e celular

`Precifica.exe` é um iniciador para a instalação atual, não um pacote autônomo. Mantenha-o junto de `iniciar.py`, `.venv` e os arquivos do projeto. Seu código está em `launcher/Precifica.cs`; recompile com `launcher/build.ps1`.

O executável inicia a porta 8001 com acesso pela rede local e mostra o endereço para abrir no navegador do celular, conectado ao mesmo Wi-Fi. Mantenha o computador ligado e a janela aberta. O modo de rede não tem login; use somente uma rede de confiança. Não alteramos as regras do firewall automaticamente. Outra opção é executar:

```powershell
.\.venv\Scripts\python.exe iniciar.py --rede --port 8001
```

Sem `--rede`, o servidor aceita somente conexões do próprio computador. A IA continua no computador; o celular usa a interface pelo navegador. O IP pode mudar ao reconectar ao Wi-Fi.

## Organização

- `backend/product_matching.py`: embeddings, busca semântica, diagnóstico e avaliação.
- `backend/vision.py`: leitura visual local de produto e etiqueta.
- `backend/price_model.py`: regressão de preço, comparação de referências e avaliação por produto.
- `backend/web_app.py`: tarefas de identificação e análise do catálogo.
- `backend/pricing.py` e `backend/charts.py`: cálculos e visualizações.
- `frontend/`: apresentação comercial e aplicação integrada.
- `data/sample/`: catálogo, anúncios e pares sintéticos.
- `tests/`: testes financeiros, da recuperação, da API e da visão.

As tarefas e resultados ficam temporariamente em memória, com expiração em 30 minutos. Esta versão é um protótipo local para demonstração acadêmica.
