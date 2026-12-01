# Avaliação do matching Sentence Transformers

## Implementação

A integração adapta o script `02_matching_produtos_ia.py` exportado do Colab. O modelo `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` gera embeddings dos títulos e da consulta. A aplicação compara todos os anúncios da categoria e condição usando cosseno e exige score acima do limiar para cada anúncio aceito. Regras técnicas apenas rejeitam incompatibilidades. O código do produto não pré-seleciona candidatos e códigos de modelo iguais não dispensam o score da IA.

Os `produto_id` dos anúncios são usados após a classificação para resumir o modelo encontrado e sinalizar quando os resultados misturam modelos. Nesse caso a aplicação pede uma descrição mais específica e suspende a recomendação de mercado. Essa proteção depende dos metadados do catálogo. A avaliação em pares usa os identificadores como rótulos de referência.

Reproduza as métricas na raiz com `python -m backend.product_matching` (Windows: `.venv\Scripts\python.exe -m backend.product_matching`). Na primeira execução, o modelo é baixado para o cache local do Hugging Face.

## Protocolo

- Dados sintéticos: 492 anúncios, 41 produtos e 3.483 pares rotulados.
- Divisão: `train_test_split` por `produto_id`, `test_size=0.30`, `random_state=42`, como no Colab. Foram usados 28 produtos em desenvolvimento e 13 no teste. Pares que cruzam os grupos foram excluídos.
- Limiar de 0,30 a 0,99 em passos de 0,01, selecionado pelo F1 macro da decisão com IA nos pares de desenvolvimento.
- Decisão com IA exige score suficiente e rejeita incompatibilidades técnicas de marca, linha, modelo, capacidade, processador e edição.
- A regra antiga que podia aceitar códigos iguais está preservada apenas como comparação no avaliador (`hybrid`). A aplicação usa `semantic_match` (`ai` nos resultados).

## Métricas

Limiar selecionado na implementação atual **0,31**. Resultados completos em `matching_results.json`.

| Partição | Método | Pares | Positivos | Precisão | Recall | F1 | F1 macro | Acurácia |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Desenvolvimento | Cosseno | 2.196 | 1.848 | 0,8640 | 1,0000 | 0,9270 | 0,6042 | 0,8675 |
| Desenvolvimento | IA + vetos técnicos | 2.196 | 1.848 | 1,0000 | 0,9854 | 0,9926 | 0,9776 | 0,9877 |
| Teste | Cosseno | 918 | 858 | 0,9428 | 0,9988 | 0,9700 | 0,6009 | 0,9423 |
| Teste | IA + vetos técnicos | 918 | 858 | 1,0000 | 0,9674 | 0,9834 | 0,8971 | 0,9695 |

Na decisão atual, a matriz de confusão contém **830 verdadeiros positivos, 60 verdadeiros negativos, 0 falsos positivos e 28 falsos negativos**. O teste contém 858 pares positivos e apenas 60 negativos. O F1 macro evidencia o impacto dos falsos negativos na avaliação das duas classes.

Uma verificação funcional com o nome canônico dos 41 modelos recuperou corretamente os 41 produtos, buscando nos candidatos de cada categoria. Essa checagem verifica integração e recuperação no catálogo conhecido. Ela não representa generalização para títulos ou produtos inéditos. O teste automático de dependência da IA força embeddings com score zero e confirma que nenhum anúncio é aceito mesmo quando a consulta tem um código conhecido.

A comparação `rules_only` usa somente os códigos cobertos pela tabela de aliases. Ela tem cobertura incompleta e nenhum verdadeiro positivo no grupo de teste atual, portanto não serve para alegar superioridade contra qualquer solução baseada em regras. É necessário acrescentar um baseline lexical mais completo e novos dados para uma comparação ampla.

## Limitações

- Os rótulos e anúncios são sintéticos; desempenho em títulos reais e fontes diferentes ainda precisa ser medido.
- O conjunto de teste e o catálogo já foram inspecionados durante o desenvolvimento, inclusive para ajustar a distinção FE/Pro. Os números atuais são exploratórios. Uma avaliação final independente exige novos produtos e títulos reservados antes de ajustar regras.
- A regra híbrida cobre códigos de modelo e atributos presentes no notebook. Produtos com códigos não reconhecidos dependem mais do limiar semântico e podem exigir ampliação das regras.
- O modelo não foi treinado ou ajustado nos pares; é um modelo multilíngue pré-treinado usado para embeddings.
- Os resultados não são previsão de demanda ou vendas. O preço recomendado continua usando o catálogo de anúncios encontrados e o mínimo financeiro calculado separadamente.

## Visão e explicação da decisão

A aplicação usa exclusivamente o catálogo sintético. A busca na internet foi removida. O modelo de embeddings foi mantido; não houve fine-tuning. A nova ordenação de alternativas combina dois índices semânticos: o melhor score dos títulos (peso 0,7) e a descrição canônica do modelo (peso 0,3). Os pesos são heurísticos e influenciam apenas a ordem das alternativas apresentadas ao usuário, sem dispensar a aceitação por cosseno e os vetos técnicos. As métricas da tabela anterior avaliam a decisão em pares; não validam esses pesos nem a identificação visual.

A interface mostra modelo encontrado, anúncios analisados, aceitos, descartados e motivos de rejeição. Ambiguidade entre versões impede usar os preços desses anúncios, mantendo somente o cálculo pelos custos.

`backend/vision.py` usa `gemma3:4b` pelo Ollama local. Aceita uma foto principal e uma segunda da etiqueta/caixa. A resposta inclui texto transcrito, marca, modelo e atributos. O modelo específico deve aparecer na transcrição da própria IA: isso verifica consistência, não garante a veracidade da leitura. Um logotipo isolado não deve completar o modelo. Os testes simulam as respostas e incluem rejeição de marca como modelo, modelo sem apoio na transcrição, duas imagens, arquivos inválidos e falhas do serviço. Ensaios controlados com etiquetas não medem acurácia em produtos reais.

A identificação visual é submetida ao matching do catálogo. O fluxo distingue identificação exata, ambiguidade de versão, produto ausente e falta de informação. Confirmação manual de capacidade não é apresentada como inferência da foto. A qualidade com fotos reais ainda precisa de um conjunto independente e rotulado.

A aplicação lê o limiar salvo de `matching_results.json`; não reavalia os pares durante cada consulta.

## Ensaios controlados desta integração

Foi executado o Gemma local, sem resposta simulada, com duas imagens produzidas para teste: uma com os textos “Mouse sem fio” e “Logitech” e outra com “MODELO: M185”. A leitura retornou M185 com transcrição e a integração encontrou o produto no catálogo. Ao enviar somente a primeira imagem, a aplicação apresentou a marca Logitech, informou que o modelo não estava identificado e listou os oito modelos Logitech disponíveis para escolha manual, priorizando Mouses. Descrições genéricas como “mouse sem fio” não são aceitas como um modelo específico.

Esses ensaios validam o encadeamento de leitura, validação e consulta, sem estimar acurácia fotográfica. Foram usadas etiquetas artificiais legíveis, não fotos reais de produtos nem um conjunto independente. O reconhecimento em iluminação, ângulos e etiquetas reais permanece uma limitação a avaliar.
