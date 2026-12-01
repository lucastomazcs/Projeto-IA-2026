import unittest
from unittest.mock import Mock, patch

import numpy as np

from backend import price_model
from backend.product_matching import ADS_PATH, _read_csv


class PriceModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle = price_model.load_model()

    def test_products_are_disjoint_and_target_never_enters_comparables(self):
        split = self.bundle['report']['split']
        train, dev, test = (set(split[name]) for name in ('train_ids', 'development_ids', 'test_ids'))
        self.assertFalse(train & dev or train & test or dev & test)
        self.assertEqual(len(train | dev | test), 41)
        rows = _read_csv(ADS_PATH)
        for key, ids in split.items():
            samples = price_model.make_samples(rows, ids, training=key == 'train_ids')
            self.assertEqual(set(samples.x.columns), set(price_model.NUMERIC + ['category']))
            for target, context in zip(samples.target_ids, samples.context_ids):
                self.assertNotIn(target, context)
                self.assertGreaterEqual(len(context), 5)

    def test_adoption_uses_only_development_comparison(self):
        report = self.bundle['report']
        dev = report['development']
        selected = dev['candidates'][report['selected_model']]
        expected = all(selected[key] < min(dev['median'][key], dev['mean'][key]) for key in selected)
        self.assertEqual(report['adopted'], expected)

    def test_changing_test_targets_does_not_change_model_selection(self):
        original = price_model.make_samples
        test_ids = set(self.bundle['report']['split']['test_ids'])

        def changed(rows, ids, training=False):
            sample = original(rows, ids, training)
            if set(ids) == test_ids:
                sample.y = sample.y * 10
            return sample

        with patch('backend.price_model.make_samples', side_effect=changed):
            other = price_model.train_model()
        self.assertEqual(other['report']['selected_model'], self.bundle['report']['selected_model'])
        self.assertEqual(other['report']['adopted'], self.bundle['report']['adopted'])

    def test_estimate_is_finite_within_comparables_and_scales_with_prices(self):
        prices = [70, 75, 80, 85, 90, 95]
        result = price_model.estimate_price(prices, 'Mouses', 'Novo')
        scaled = price_model.estimate_price([value * 10 for value in prices], 'Mouses', 'Novo')
        self.assertTrue(result['available'])
        self.assertLessEqual(result['estimate'], max(prices))
        self.assertGreaterEqual(result['estimate'], min(prices))
        self.assertAlmostEqual(scaled['estimate'], result['estimate'] * 10, delta=.1)

    def test_too_few_prices_and_unseen_category_do_not_invent_estimates(self):
        self.assertFalse(price_model.estimate_price([100, 110], 'Mouses', 'Novo')['available'])
        self.assertFalse(price_model.estimate_price([100] * 6, 'Categoria desconhecida', 'Novo')['available'])

    def test_invalid_prediction_falls_back_safely(self):
        bundle = dict(self.bundle, model=Mock())
        bundle['model'].predict.return_value = np.array([np.nan])
        with patch('backend.price_model.load_model', return_value=bundle):
            result = price_model.estimate_price([100] * 6, 'Mouses', 'Novo')
        self.assertFalse(result['available'])
        self.assertIsNone(result['estimate'])
