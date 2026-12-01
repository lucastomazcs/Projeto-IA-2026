import base64
import io
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image
from backend.main import app
from backend.vision import ProductIdentification


class CatalogWebTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def wait(self, identifier):
        for _ in range(200):
            state = self.client.get('/api/jobs/' + identifier).json()
            if state['status'] in {'done', 'error'}:
                self.assertEqual(state['status'], 'done', state.get('message'))
                return state['result']
            time.sleep(.05)
        self.fail('Análise não terminou')

    def test_internet_source_is_rejected(self):
        response = self.client.post('/api/analysis', json={'product': 'JBL Tune 510BT', 'source': 'internet'})
        self.assertEqual(response.status_code, 422)

    def test_catalog_metadata_and_assets(self):
        catalog = self.client.get('/api/catalog').json()
        self.assertEqual(catalog['total_products'], 41)
        self.assertEqual(catalog['total_ads'], 492)
        for path in ('/', '/app.html', '/app.js', '/web.css'):
            self.assertEqual(self.client.get(path).status_code, 200)
        self.assertNotIn('id="source"', self.client.get('/app.html').text)
        self.assertIn('ai-rejected-examples', self.client.get('/app.html').text)

    def test_matching_generates_explanation_learned_price_and_four_charts(self):
        job = self.client.post('/api/analysis', json={'product': 'fone JBL Tune 510BT preto',
            'category': 'Fones de ouvido', 'cost': 120}).json()
        result = self.wait(job['job_id'])
        self.assertEqual(result['source'], 'catalog')
        self.assertEqual(result['matched_product']['produto_id'], 'P002')
        self.assertEqual(result['ai']['status'], 'matched')
        self.assertGreater(result['ai']['rejected'], 0)
        self.assertEqual(result['ai']['accepted'], len(result['listings']))
        self.assertEqual(result['ai']['accepted'] + result['ai']['rejected'], result['candidates'])
        self.assertGreater(result['pricing']['suggested_price'], 0)
        self.assertTrue(result['price_ai']['available'])
        self.assertTrue(result['price_ai']['used'])
        self.assertEqual(result['pricing']['reference_price'], result['price_ai']['estimate'])
        self.assertEqual(set(result['charts']), {'prediction', 'market', 'costs', 'margin'})
        self.assertIn(b'<svg', base64.b64decode(result['charts']['market'].split(',')[1]))

    def test_unknown_product_does_not_get_fabricated_comparables(self):
        job = self.client.post('/api/analysis', json={'product': 'JBL Tune 530BT', 'category': 'Fones de ouvido'}).json()
        result = self.wait(job['job_id'])
        self.assertEqual(result['listings'], [])
        self.assertEqual(result['ai']['status'], 'not_found')
        self.assertEqual(result['pricing']['recommendation_basis'], 'cost')
        self.assertFalse(result['price_ai']['available'])
        self.assertNotIn('prediction', result['charts'])

    def test_ai_estimate_below_cost_does_not_break_target_margin(self):
        job = self.client.post('/api/analysis', json={'product': 'JBL Tune 510BT',
            'category': 'Fones de ouvido', 'cost': 1000, 'shipping': 0}).json()
        result = self.wait(job['job_id'])
        self.assertEqual(result['pricing']['recommendation_basis'], 'cost_above_ai')
        self.assertGreater(result['pricing']['suggested_price'], result['price_ai']['estimate'])
        self.assertGreaterEqual(result['realized_margin'], 20)

    @patch('backend.web_app.estimate_price', return_value={'available': False, 'used': False, 'estimate': None, 'reason': 'Indisponível'})
    def test_price_model_failure_keeps_catalog_pricing_available(self, estimate):
        job = self.client.post('/api/analysis', json={'product': 'JBL Tune 510BT', 'category': 'Fones de ouvido'}).json()
        result = self.wait(job['job_id'])
        self.assertEqual(result['pricing']['reference_price'], result['pricing']['market_median'])
        self.assertFalse(result['price_ai']['used'])

    def test_ambiguous_capacity_requires_disambiguation(self):
        job = self.client.post('/api/analysis', json={'product': 'Samsung Galaxy A15', 'category': 'Smartphones'}).json()
        result = self.wait(job['job_id'])
        self.assertEqual(result['ai']['status'], 'ambiguous')
        self.assertEqual(result['listings'], [])
        self.assertGreater(len(result['ai']['alternatives']), 1)

    def test_invalid_values_do_not_start_job(self):
        self.assertEqual(self.client.post('/api/analysis', json={'product': 'Mouse', 'fees': 90, 'margin': 20}).status_code, 422)

    def test_photo_size_is_validated(self):
        self.assertEqual(self.client.post('/api/vision', files={'photo': ('empty.png', b'', 'image/png')}).status_code, 400)

    @patch('backend.web_app.identify_product')
    def test_two_photos_feed_visual_identification_then_catalog(self, identify):
        identify.return_value = ProductIdentification(category='Mouses', brand='Logitech', model='M185',
            attributes='', evidence='Código M185 lido.', visible_text='Logitech M185', needs_confirmation=False)
        image = io.BytesIO()
        Image.new('RGB', (40, 40), 'white').save(image, 'PNG')
        content = image.getvalue()
        job = self.client.post('/api/vision', files={'photo': ('product.png', content, 'image/png'),
            'label': ('label.png', content, 'image/png')}).json()
        result = self.wait(job['job_id'])
        self.assertEqual(identify.call_args.kwargs['label'], content)
        self.assertEqual(result['catalog_status'], 'matched')
        self.assertEqual(result['catalog_product']['modelo'], 'M185')

    @patch('backend.web_app.identify_product')
    def test_logo_only_photo_does_not_trigger_model_search(self, identify):
        identify.return_value = ProductIdentification(category='Mouses', brand='Logitech', model='',
            attributes='', evidence='Só o logotipo está visível.', needs_confirmation=True)
        with patch('backend.web_app.match_product') as matching:
            job = self.client.post('/api/vision', files={'photo': ('product.png', b'image', 'image/png')}).json()
            result = self.wait(job['job_id'])
            self.assertEqual(result['catalog_status'], 'insufficient')
            self.assertGreater(len(result['brand_models']), 1)
            self.assertTrue(all(row['brand'] == 'Logitech' for row in result['brand_models']))
            self.assertTrue(any(row['model'] == 'M185' for row in result['brand_models']))
            self.assertIsNone(result['catalog_product'])
            matching.assert_not_called()
