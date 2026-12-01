const $ = id => document.getElementById(id);
const money = value => value == null ? '—' : new Intl.NumberFormat('pt-BR', {style: 'currency', currency: 'BRL'}).format(value);
let catalog = null;
let charts = {};
let generation = 0;
let busy = false;
let recognized = false;
let recognizedModel = false;
let identificationQuery = '';
let visionReady = false;
let photoUrl;
let labelUrl;
let brandModels = [];
const mode = () => document.querySelector('input[name="mode"]:checked').value;

async function api(path, options = {}) {
  let response;
  let data;
  try {
    response = await fetch(path, {...options, signal: AbortSignal.timeout(20000)});
    data = await response.json();
  } catch {
    throw new Error('Não foi possível conectar à aplicação. Confira se o servidor está em execução e tente novamente.');
  }
  if (!response.ok) {
    const message = Array.isArray(data.detail) ? data.detail.map(row => row.msg).join(' ') : data.detail;
    throw new Error(message || 'Não foi possível concluir a solicitação.');
  }
  return data;
}

function invalidate() {
  generation += 1;
  $('analysis-result').hidden = true;
  $('empty-state').hidden = false;
  $('form-status').textContent = '';
}

function updateProducts() {
  if (!catalog) return;
  const rows = catalog.products[$('category').value] || [];
  $('product').replaceChildren(...rows.map(row => new Option(`${row.marca} · ${row.modelo} · ${row.variante}`, `${row.marca} ${row.modelo}`)));
}

async function checkVision() {
  try {
    const state = await api('/api/vision/status');
    visionReady = state.ready;
    $('vision-status').textContent = state.ready ? `Reconhecimento gratuito neste computador · ${state.model}` : state.message;
  } catch {
    visionReady = false;
    $('vision-status').textContent = 'Não foi possível verificar o Ollama. Confira se o servidor está em execução.';
  }
  $('identify').disabled = !visionReady || busy || !$('photo').files.length;
}

function updateMode() {
  invalidate();
  $('photo-section').hidden = mode() !== 'photo';
  $('catalog-section').hidden = mode() !== 'catalog';
  $('description-section').hidden = mode() === 'catalog';
  if (mode() === 'photo') checkVision();
}

async function poll(id, token, statusElement) {
  for (let attempt = 0; attempt < 1800; attempt += 1) {
    if (token !== generation) return null;
    const state = await api(`/api/jobs/${id}`);
    statusElement.textContent = state.message;
    if (state.status === 'error') throw new Error(state.message);
    if (state.status === 'done') return state.result;
    await new Promise(resolve => setTimeout(resolve, 1000));
  }
  throw new Error('A análise está demorando além do esperado. Tente novamente.');
}

function setBusy(value) {
  busy = value;
  document.querySelectorAll('#product-form input, #product-form select, #use-brand-model, #reset, #fill-example').forEach(control => { control.disabled = value; });
  $('analyze').disabled = value || !catalog;
  $('identify').disabled = value || !visionReady || !$('photo').files.length;
  $('analyze').textContent = value ? 'Análise em andamento...' : 'Comparar com IA';
}

function showChart(name) {
  document.querySelectorAll('[data-chart]').forEach(button => button.setAttribute('aria-selected', String(button.dataset.chart === name)));
  $('chart').hidden = !charts[name];
  $('chart-empty').hidden = Boolean(charts[name]);
  if (charts[name]) {
    $('chart').src = charts[name];
    $('chart').alt = {prediction: 'Estimativa da IA, mediana e sugestão com proteção dos custos', market: 'Preços dos anúncios e preço mínimo', costs: 'Composição do preço de venda', margin: 'Preço mínimo para diferentes margens'}[name];
  }
}

function renderAlternatives(container, alternatives) {
  container.replaceChildren();
  if (!alternatives?.length) return;
  const note = document.createElement('p');
  note.className = 'hint';
  note.textContent = 'Modelos próximos para conferir. Escolher uma opção é uma confirmação manual da versão.';
  container.append(note);
  for (const alternative of alternatives) {
    const button = document.createElement('button');
    button.type = 'button'; button.className = 'button secondary';
    button.textContent = alternative.query;
    button.addEventListener('click', () => {
      if (busy) return;
      if (mode() !== 'photo') document.querySelector('input[name="mode"][value="text"]').checked = true;
      $('description').value = alternative.query;
      $('photo-confirm').checked = false;
      updateMode();
      $('form-status').textContent = 'Versão escolhida manualmente. Confira os dados e compare novamente.';
    });
    container.append(button);
  }
}

function displayAI(result) {
  const ai = result.ai;
  const statuses = {matched: 'Equivalentes encontrados', ambiguous: 'Precisa de mais detalhes', not_found: 'Sem equivalência segura'};
  $('ai-state').textContent = statuses[ai.status] || statuses.not_found;
  $('ai-product').textContent = result.matched_product ? `${result.matched_product.marca} ${result.matched_product.modelo}` : 'Produto ainda não confirmado';
  $('ai-decision').textContent = result.reason || 'A IA comparou os títulos e selecionou anúncios sem conflitos de modelo e especificações.';
  $('ai-candidates').textContent = ai.candidates;
  $('ai-accepted').textContent = ai.accepted;
  $('ai-rejected').textContent = ai.rejected;
  $('ai-method').textContent = `Sentence Transformers multilíngue · limiar de cosseno ${ai.threshold?.toFixed(2) ?? '—'}${ai.best_similarity == null ? '' : ` · maior similaridade ${(ai.best_similarity * 100).toFixed(1)}%`}. Alternativas ordenadas por descrição do modelo e títulos dos anúncios.`;
  renderAlternatives($('ai-alternatives'), ai.status === 'ambiguous' ? ai.alternatives.filter(row => row.compatible) : []);
  $('ai-rejected-details').hidden = !ai.rejected_examples?.length;
  $('ai-rejected-examples').replaceChildren();
  for (const row of ai.rejected_examples || []) {
    const paragraph = document.createElement('p'); paragraph.className = 'hint';
    paragraph.textContent = `${row.titulo} — ${row.reason} (cosseno ${row.similaridade.toFixed(2)})`;
    $('ai-rejected-examples').append(paragraph);
  }
}

function displayPriceAI(result) {
  const prediction = result.price_ai;
  $('price-ai-state').textContent = prediction.available ? (prediction.used ? prediction.model : 'Estimativa experimental') : 'Dados insuficientes';
  $('price-ai-estimate').textContent = money(prediction.estimate);
  $('price-ai-median').textContent = money(result.pricing.market_median);
  $('price-ai-reason').textContent = prediction.reason;
  $('price-model-details').hidden = !prediction.evaluation;
  if (prediction.evaluation) {
    const evaluation = prediction.evaluation;
    const count = evaluation.counts;
    $('price-model-training').textContent = `${prediction.model} aprendeu com ${count.train_products} produtos; ${count.development_products} produtos foram usados para escolher o modelo. A IA aprende ajustes sobre a mediana usando distribuição, dispersão e quantidade dos preços equivalentes e a categoria, sem usar os custos do vendedor para prever.`;
    $('price-model-metrics').textContent = `Avaliação exploratória em ${count.test_predictions} anúncios de ${count.test_products} outros produtos: erro médio de ${money(evaluation.test.model.mae_brl)} com IA e ${money(evaluation.test.median.mae_brl)} com a mediana. Erro percentual médio da IA: ${evaluation.test.model.mape_percent.toFixed(1).replace('.', ',')}%. Os dados são sintéticos e o anúncio avaliado não entra nos comparáveis usados para prevê-lo.`;
  }
}

function display(result) {
  $('empty-state').hidden = true;
  $('analysis-result').hidden = false;
  $('result-product').textContent = result.product;
  $('result-source').textContent = 'Dados sintéticos';
  displayAI(result);
  displayPriceAI(result);
  $('recommended-label').textContent = {ai: 'Preço sugerido pela IA', cost_above_ai: 'Preço ajustado aos seus custos', market: 'Preço sugerido pelo catálogo'}[result.pricing.recommendation_basis] || 'Preço sugerido pelos custos';
  $('suggested-price').textContent = money(result.pricing.suggested_price);
  $('minimum-price').textContent = money(result.pricing.minimum_price);
  $('profit').textContent = money(result.profit);
  $('realized-margin').textContent = result.realized_margin == null ? '—' : `${result.realized_margin.toFixed(1).replace('.', ',')}%`;
  $('result-count').textContent = `${result.candidates} candidatos · ${result.equivalent_listings ?? result.listings.length} compatíveis pelo título · ${result.priced_listings} com preço para cálculo`;
  $('explanation').textContent = [result.pricing.explanation, result.reason].filter(Boolean).join(' ');
  $('notices').textContent = result.notices.join(' ');
  $('listing-count').textContent = `${result.listings.length} anúncios`;
  $('listings').replaceChildren();
  for (const row of result.listings) {
    const article = document.createElement('article');
    article.className = 'web-listing';
    const title = document.createElement('strong');
    title.textContent = row.titulo;
    const detail = document.createElement('p');
    detail.className = 'hint';
    detail.textContent = `${row.loja} · ${row.condicao} · Similaridade ${(row.similaridade * 100).toFixed(0)}%`;
    const price = document.createElement('p');
    price.className = 'listing-price';
    price.textContent = money(row.preco);
    article.append(title, detail, price);
    if (row.matching_note) {
      const matchingNote = document.createElement('p');
      matchingNote.className = 'hint';
      matchingNote.textContent = row.matching_note;
      article.append(matchingNote);
    }
    if (row.price_note) {
      const note = document.createElement('small');
      note.textContent = row.price_note;
      article.append(note);
    }
    $('listings').append(article);
  }
  charts = result.charts;
  document.querySelector('[data-chart="prediction"]').hidden = !charts.prediction;
  showChart(charts.prediction ? 'prediction' : charts.market ? 'market' : 'margin');
}

$('category').addEventListener('change', () => { updateProducts(); invalidate(); });
document.querySelectorAll('input[name="mode"]').forEach(input => input.addEventListener('change', updateMode));
document.querySelectorAll('[data-chart]').forEach(button => button.addEventListener('click', () => showChart(button.dataset.chart)));
$('product-form').addEventListener('change', event => {
  if (mode() === 'photo' && ['description', 'category'].includes(event.target.id)) $('photo-confirm').checked = false;
  if (!['photo', 'label-photo'].includes(event.target.id)) invalidate();
});
$('photo').addEventListener('change', () => {
  invalidate();
  recognized = false;
  $('photo-confirm').checked = false;
  $('photo-evidence').textContent = '';
  $('photo-details').hidden = true;
  $('description').value = '';
  if (photoUrl) URL.revokeObjectURL(photoUrl);
  const photo = $('photo').files[0];
  $('photo-preview').hidden = !photo;
  if (photo) {
    photoUrl = URL.createObjectURL(photo);
    $('photo-preview').src = photoUrl;
  }
  checkVision();
});
$('label-photo').addEventListener('change', () => {
  invalidate();
  recognized = false;
  $('photo-confirm').checked = false;
  $('photo-details').hidden = true;
  $('photo-evidence').textContent = '';
  if (labelUrl) URL.revokeObjectURL(labelUrl);
  const label = $('label-photo').files[0];
  $('label-preview').hidden = !label;
  if (label) { labelUrl = URL.createObjectURL(label); $('label-preview').src = labelUrl; }
});
$('identify').addEventListener('click', async () => {
  const photo = $('photo').files[0];
  const label = $('label-photo').files[0];
  if (!photo || photo.size > 10 * 1024 * 1024 || (label && label.size > 10 * 1024 * 1024)) {
    $('photo-evidence').textContent = 'Envie uma imagem de até 10 MB.';
    return;
  }
  invalidate();
  recognized = false;
  $('photo-confirm').checked = false;
  const token = generation;
  $('photo-details').hidden = true;
  setBusy(true);
  try {
    const form = new FormData();
    form.append('photo', photo);
    if (label) form.append('label', label);
    const job = await api('/api/vision', {method: 'POST', body: form});
    const result = await poll(job.job_id, token, $('photo-evidence'));
    if (!result) return;
    recognized = true;
    recognizedModel = Boolean(result.model.trim());
    identificationQuery = result.query.trim();
    $('description').value = result.query;
    if (result.category) { $('category').value = result.category; updateProducts(); }
    $('photo-evidence').textContent = result.evidence;
    $('photo-details').hidden = false;
    $('photo-model').textContent = result.model ? `${result.brand} ${result.model}` : `${result.brand || 'Marca não identificada'} · modelo não identificado`;
    $('photo-text').textContent = result.visible_text ? `Texto lido: ${result.visible_text}` : 'Sem código de modelo legível nas fotos.';
    $('photo-catalog-status').textContent = {matched: 'Modelo localizado no catálogo. Confira a leitura antes de comparar.', ambiguous: 'Há mais de uma versão compatível. Informe capacidade, memória ou edição.', not_found: 'A identificação não corresponde com segurança a um modelo do catálogo.', insufficient: 'Envie a etiqueta ou complete o modelo para continuar.'}[result.catalog_status];
    renderAlternatives($('photo-alternatives'), result.catalog_status === 'ambiguous' ? result.alternatives : []);
    brandModels = result.brand_models || [];
    $('brand-model-section').hidden = result.catalog_status === 'matched' || !brandModels.length;
    $('brand-model-choice').replaceChildren(new Option('Selecione o modelo e a versão', ''), ...brandModels.map(row => new Option(`${row.model} · ${row.category}`, row.product_id)));
    $('brand-model-note').textContent = '';
    if (!result.model && brandModels.length) $('photo-catalog-status').textContent = 'Reconhecemos a marca. Selecione abaixo qual modelo você tem para comparar os anúncios.';
  } catch (error) {
    $('photo-evidence').textContent = error.message;
  } finally { setBusy(false); }
});
$('use-brand-model').addEventListener('click', () => {
  if (busy) return;
  const selected = brandModels.find(row => row.product_id === $('brand-model-choice').value);
  if (!selected) { $('brand-model-note').textContent = 'Selecione um modelo na lista.'; return; }
  $('category').value = selected.category;
  updateProducts();
  $('description').value = selected.query;
  $('photo-confirm').checked = false;
  invalidate();
  $('brand-model-note').textContent = `${selected.query} escolhido manualmente. Confira os dados e marque a confirmação para comparar.`;
});
$('product-form').addEventListener('submit', async event => {
  event.preventDefault();
  if (!catalog || busy) return;
  if (mode() === 'photo' && (!recognized || !$('photo-confirm').checked)) {
    $('form-status').textContent = 'Identifique a foto e confirme marca, modelo e atributos antes de buscar.';
    return;
  }
  if (mode() === 'photo' && !recognizedModel && $('description').value.trim().toLocaleLowerCase() === identificationQuery.toLocaleLowerCase()) {
    $('form-status').textContent = 'A foto não identificou o modelo específico. Envie uma foto da etiqueta ou complete marca e modelo no campo acima.';
    return;
  }
  const values = Object.fromEntries(['cost', 'shipping', 'fixed_fee', 'fees', 'margin'].map(id => [id, Number($(id).value)]));
  values.product = mode() === 'catalog' ? $('product').value : $('description').value.trim();
  values.category = $('category').value;
  values.condition = $('condition').value;
  values.source = 'catalog';
  if (values.product.length < 2 || values.fees + values.margin >= 100) {
    $('form-status').textContent = 'Informe o produto. Taxas e margem devem somar menos que 100%.';
    return;
  }
  invalidate();
  const token = generation;
  setBusy(true);
  try {
    $('form-status').textContent = 'Iniciando busca...';
    const job = await api('/api/analysis', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(values)});
    const result = await poll(job.job_id, token, $('form-status'));
    if (result) display(result);
  } catch (error) { $('form-status').textContent = error.message; }
  finally { setBusy(false); }
});
$('fill-example').addEventListener('click', () => {
  if (!catalog) return;
  document.querySelector('input[name="mode"][value="text"]').checked = true;
  $('description').value = 'fone sem fio JBL Tune 510BT preto';
  $('category').value = 'Fones de ouvido';
  updateProducts();
  $('product').value = 'JBL Tune 510BT';
  for (const [id, value] of Object.entries({cost: 120, shipping: 15, fixed_fee: 0, fees: 12, margin: 20})) $(id).value = value;
  updateMode();
});
$('reset').addEventListener('click', () => {
  $('product-form').reset();
  recognized = false;
  $('photo-preview').hidden = true;
  $('photo-evidence').textContent = '';
  if (photoUrl) URL.revokeObjectURL(photoUrl);
  if (catalog) updateProducts();
  $('photo-details').hidden = true;
  $('label-preview').hidden = true;
  if (labelUrl) URL.revokeObjectURL(labelUrl);
  updateMode();
});
$('analyze').disabled = true;
api('/api/catalog').then(data => {
  catalog = data;
  $('catalog-stats').textContent = `${data.total_products} modelos · ${data.total_ads} anúncios`;
  $('category').replaceChildren(...data.categories.map(value => new Option(value, value)));
  $('category').value = 'Fones de ouvido';
  updateProducts();
  $('product').value = 'JBL Tune 510BT';
  $('analyze').disabled = false;
}).catch(error => { $('form-status').textContent = error.message; });
