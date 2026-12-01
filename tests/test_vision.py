import io
import json
import unittest
from unittest.mock import patch

import httpx
from PIL import Image

from backend.vision import VisionError, identify_product, prepare_image


class VisionTests(unittest.TestCase):
    def provider_error(self, message):
        return httpx.Response(500, request=httpx.Request('POST', 'http://127.0.0.1:11434/api/chat'), json={'error': message})

    @patch('backend.vision.httpx.post')
    def test_repeated_tokens_retry_once_with_strict_result_validation(self, post):
        post.side_effect = [self.provider_error('prediction aborted, token repeat limit reached'),
                            self.response(model='M185', visible_text='Logitech')]
        result = identify_product(self.image())
        self.assertEqual(post.call_count, 2)
        self.assertEqual(post.call_args_list[1].kwargs['json']['format'], 'json')
        self.assertEqual(result.model, '')  # retry cannot bypass visual evidence checks
        self.assertTrue(result.needs_confirmation)

    @patch('backend.vision.httpx.post')
    def test_persistent_repetition_has_specific_error_and_no_third_attempt(self, post):
        post.side_effect = [self.provider_error('token repeat limit reached'), self.provider_error('token repeat limit reached')]
        with self.assertRaisesRegex(VisionError, 'repetição'):
            identify_product(self.image())
        self.assertEqual(post.call_count, 2)

    @patch('backend.vision.httpx.post')
    def test_unrelated_provider_failure_is_not_retried_as_repetition(self, post):
        post.return_value = self.provider_error('unexpected runner failure')
        with self.assertRaisesRegex(VisionError, 'Ollama retornou um erro'):
            identify_product(self.image())
        self.assertEqual(post.call_count, 1)

    @patch('backend.vision.httpx.post')
    def test_actual_memory_error_is_distinguished_from_repetition(self, post):
        post.return_value = self.provider_error('CUDA out of memory')
        with self.assertRaisesRegex(VisionError, 'Faltou memória'):
            identify_product(self.image())
        self.assertEqual(post.call_count, 1)

    @patch('backend.vision.time.monotonic', side_effect=[0, 0, 181])
    @patch('backend.vision.httpx.post')
    def test_retry_preserves_total_time_budget(self, post, clock):
        post.return_value = self.provider_error('token repeat limit reached')
        with self.assertRaisesRegex(VisionError, 'três minutos'):
            identify_product(self.image())
        self.assertEqual(post.call_count, 1)

    @patch('backend.vision.httpx.post', side_effect=httpx.ConnectError('connection refused'))
    def test_missing_ollama_has_an_actionable_error(self, post):
        with self.assertRaisesRegex(VisionError, 'Inicie o Ollama'):
            identify_product(self.image())

    @patch('backend.vision.httpx.post', side_effect=httpx.ReadTimeout('timeout'))
    def test_local_model_timeout_is_reported(self, post):
        with self.assertRaisesRegex(VisionError, 'três minutos'):
            identify_product(self.image())

    def image(self):
        buffer = io.BytesIO()
        Image.new("RGB", (40, 40), "white").save(buffer, "PNG")
        return buffer.getvalue()

    def response(self, **overrides):
        product = dict(category="Mouses", brand="Logitech", model="M185", attributes="",
                       evidence="Modelo legível na etiqueta.", needs_confirmation=False, visible_text="Logitech M185")
        product.update(overrides)
        return httpx.Response(200, request=httpx.Request("POST", "http://127.0.0.1:11434/api/chat"),
                              json={"done": True, "done_reason": "stop", "message": {"content": json.dumps(product)}})

    def test_invalid_and_oversized_files_are_rejected(self):
        for data in (b"not an image", b"x" * (10 * 1024 * 1024 + 1)):
            with self.assertRaises(VisionError):
                prepare_image(data)

    @patch("backend.vision.httpx.post")
    def test_visible_identity_drives_query_and_uses_structured_image_request(self, post):
        post.return_value = self.response()
        identified = identify_product(self.image())
        self.assertEqual(identified.query, "Logitech M185")
        payload = post.call_args.kwargs["json"]
        self.assertFalse(payload["stream"])
        self.assertEqual(payload["model"], "gemma3:4b")
        self.assertIn("visible_text", payload["format"]["required"])
        self.assertTrue(payload["messages"][0]["images"][0])
        self.assertEqual(post.call_args.args[0], "http://127.0.0.1:11434/api/chat")
        self.assertNotIn("headers", post.call_args.kwargs)

    @patch("backend.vision.httpx.post")
    def test_two_images_are_sent_in_one_local_request(self, post):
        post.return_value = self.response()
        result = identify_product(self.image(), label=self.image())
        self.assertEqual(result.model, "M185")
        self.assertEqual(len(post.call_args.kwargs['json']['messages'][0]['images']), 2)

    @patch("backend.vision.httpx.post")
    def test_unsupported_model_from_logo_is_rejected(self, post):
        post.return_value = self.response(model="M185", visible_text="Logitech", needs_confirmation=False)
        result = identify_product(self.image())
        self.assertEqual(result.model, "")
        self.assertTrue(result.needs_confirmation)

    @patch("backend.vision.httpx.post")
    def test_unknown_model_requires_confirmation(self, post):
        post.return_value = self.response(model="", needs_confirmation=False)
        self.assertTrue(identify_product(self.image()).needs_confirmation)

    @patch("backend.vision.httpx.post")
    def test_brand_and_unknown_placeholders_are_not_specific_models(self, post):
        for model in ("Logitech", "Não identificado", "Desconhecido", "N/A", "Mouse sem fio", "Notebook"):
            with self.subTest(model=model):
                post.return_value = self.response(model=model, needs_confirmation=False)
                result = identify_product(self.image())
                self.assertEqual(result.model, "")
                self.assertTrue(result.needs_confirmation)
                self.assertIn("etiqueta", result.evidence)

    @patch("backend.vision.httpx.post")
    def test_provider_errors_are_actionable(self, post):
        post.return_value = httpx.Response(404, request=httpx.Request("POST", "http://127.0.0.1:11434/api/chat"))
        with self.assertRaisesRegex(VisionError, "ollama pull"):
            identify_product(self.image())

    @patch("backend.vision.httpx.post")
    def test_invalid_schema_response_is_not_used(self, post):
        post.return_value = self.response(category="Categoria inventada")
        with self.assertRaises(VisionError):
            identify_product(self.image())
