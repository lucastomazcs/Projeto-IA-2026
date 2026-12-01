import unittest
from unittest.mock import patch

import numpy as np

from backend.product_matching import (
    ADS_PATH,
    CATALOG_PATH,
    MODEL_NAME,
    PAIRS_PATH,
    _read_csv,
    classify_pair,
    evaluate_threshold,
    match_product,
    technical_incompatibility,
    semantic_match,
)
from backend.pricing import recommend_price


class ProductMatchingTests(unittest.TestCase):
    def test_richer_product_title_is_not_a_model_conflict(self):
        self.assertFalse(technical_incompatibility('Acer Aspire 5 i5 16GB 512GB SSD', 'Acer Aspire 5 A515 i5 1235U 16GB 512GB SSD'))
        self.assertTrue(technical_incompatibility('Logitech M185', 'Logitech M170'))

    def test_all_catalog_models_are_retrievable(self):
        for row in _read_csv(CATALOG_PATH):
            with self.subTest(product=row['produto_id']):
                result = match_product(row['marca'] + ' ' + row['modelo'], row['categoria'])
                self.assertEqual((result['product'] or {}).get('produto_id'), row['produto_id'])

    def test_matching_requires_embedding_score_even_with_identical_model_codes(self):
        self.assertEqual(semantic_match("JBL Tune 510BT", "JBL 510 BT", 0.1, 0.6), 0)
        self.assertEqual(semantic_match("JBL Tune 510BT", "JBL 510 BT", 0.8, 0.6), 1)

    def test_retrieval_searches_other_products_and_requires_model(self):
        ads = _read_csv(ADS_PATH)
        with patch("backend.product_matching._load_model") as model, \
             patch("backend.product_matching._encoded_ads", return_value=np.zeros((len(ads), 2))), \
             patch("backend.product_matching._encoded_catalog", return_value=np.ones((41, 2))), \
             patch("backend.product_matching.runtime_threshold", return_value=0.6):
            model.return_value.encode.return_value = np.array([[1.0, 0.0]])
            result = match_product("JBL Tune 510BT", "Fones de ouvido")
        self.assertEqual(result["candidates"], 72)
        self.assertEqual(result["listings"], [])

    def test_csv_dataset_is_available_and_complete(self):
        self.assertEqual(len(_read_csv(ADS_PATH)), 492)
        self.assertEqual(len(_read_csv(CATALOG_PATH)), 41)
        self.assertEqual(len(_read_csv(PAIRS_PATH)), 3483)

    def test_nearby_jbl_models_are_kept_separate(self):
        model_510 = match_product("JBL Tune 510BT", "Fones de ouvido", "Novo")
        model_520 = match_product("JBL Tune 520BT", "Fones de ouvido", "Novo")
        self.assertEqual(model_510["product"]["produto_id"], "P002")
        self.assertEqual(model_520["product"]["produto_id"], "P001")
        self.assertTrue(model_510["listings"])
        self.assertTrue(model_520["listings"])
        self.assertFalse({row["id"] for row in model_510["listings"]} & {row["id"] for row in model_520["listings"]})

    def test_ambiguous_unknown_category_and_condition_do_not_guess(self):
        self.assertIsNone(match_product("JBL Tune 530BT", "Fones de ouvido")["product"])
        self.assertIsNone(match_product("JBL Tune 510BT", "Smartphones")["product"])
        used = match_product("JBL Tune 510BT", "Fones de ouvido", "Usado")
        self.assertEqual(used["listings"], [])

    def test_threshold_is_tuned_and_tested_on_disjoint_product_sets(self):
        result = evaluate_threshold()
        self.assertEqual(result["model"], MODEL_NAME)
        self.assertEqual(result["development_products"], 28)
        self.assertEqual(result["test_products"], 13)
        self.assertFalse(set(result["development_ids"]) & set(result["test_ids"]))
        self.assertTrue(0.30 <= result["threshold"] <= 0.99)
        self.assertGreater(result["test"]["ai"]["f1"], 0.9)

    def test_colab_hybrid_rules_block_different_models_and_capacities(self):
        self.assertTrue(technical_incompatibility("JBL Tune 510BT", "JBL Tune 520BT"))
        self.assertEqual(classify_pair("JBL Tune 510BT", "JBL Tune 520BT", 1.0, 0.33), 0)
        self.assertTrue(technical_incompatibility("Galaxy A15 128GB", "Galaxy A15 256GB"))
        self.assertEqual(classify_pair("JBL Tune 520BT Preto", "Headphone JBL 520 BT", 0.2, 0.33), 1)

    def test_matching_prices_feed_financial_recommendation(self):
        matching = match_product("JBL Tune 510BT", "Fones de ouvido", "Novo")
        result = recommend_price(135, 0, 0.12, 0.20, [row["preco"] for row in matching["listings"]])
        self.assertIsNotNone(result.market_median)
        self.assertGreater(result.minimum_price, 0)


if __name__ == "__main__":
    unittest.main()
