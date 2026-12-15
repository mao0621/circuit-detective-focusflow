"""All HTTP traffic is replaced by in-memory test responses."""

import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image

import ai_client


def draft(topic="ohm"):
    return {
        "case": {
            "id": "image-case",
            "title": "單一電阻電流",
            "topic": topic,
            "params": {"voltage": {"value": 5, "unit": "V"}, "resistance": {"value": 2, "unit": "kΩ"}},
            "question": "求流經電阻的電流。",
        },
        "uncertainties": [],
        "notes": "待使用者確認的抄錄。",
    }


def api_response(content, finish_reason="stop"):
    return io.BytesIO(json.dumps({"choices": [{"message": {"content": content}, "finish_reason": finish_reason}]}).encode())


class AIClientTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.image = self.root / "test.png"
        Image.new("RGB", (6, 4), "white").save(self.image)
        self.opener = Mock()
        self.patch = patch("ai_client.urllib.request.build_opener", return_value=self.opener)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.temporary.cleanup()

    def reply(self, result, model="qwen/qwen3.8-27b", **kwargs):
        self.opener.open.return_value = api_response(json.dumps(result, ensure_ascii=False))
        return ai_client.extract_case(self.image, "test-key", model, **kwargs)

    def test_png_request_uses_checked_mime_and_documented_json_mode(self):
        self.assertEqual(self.reply(draft()), draft())
        request = self.opener.open.call_args.args[0]
        payload = json.loads(request.data)
        self.assertEqual(request.full_url, ai_client.API_URL)
        self.assertEqual(request.get_header("Authorization"), "Bearer test-key")
        self.assertEqual(payload["response_format"], {"type": "json_object"})
        self.assertTrue(payload["messages"][1]["content"][1]["image_url"]["url"].startswith("data:image/png;base64,"))

    def test_jpeg_is_identified_by_bytes_despite_wrong_extension(self):
        self.image = self.root / "actually-jpeg.png"
        Image.new("RGB", (4, 4), "white").save(self.image, format="JPEG")
        self.reply(draft())
        payload = json.loads(self.opener.open.call_args.args[0].data)
        url = payload["messages"][1]["content"][1]["image_url"]["url"]
        self.assertTrue(url.startswith("data:image/jpeg;base64,"))

    def test_gif_and_corrupt_png_are_rejected_before_http(self):
        self.image = self.root / "actually-gif.png"
        Image.new("RGB", (4, 4)).save(self.image, format="GIF")
        with self.assertRaises(ai_client.AIClientError):
            self.reply(draft())
        self.image.write_bytes(b"not a real image")
        with self.assertRaises(ai_client.AIClientError):
            self.reply(draft())
        self.opener.open.assert_not_called()

    def test_truncated_jpeg_is_rejected_before_http(self):
        stream = io.BytesIO()
        Image.new("RGB", (40, 40), "white").save(stream, format="JPEG")
        self.image.write_bytes(stream.getvalue()[:-30])
        with self.assertRaises(ai_client.AIClientError):
            self.reply(draft())
        self.opener.open.assert_not_called()

    def test_image_over_eight_mb_is_rejected_before_http(self):
        self.image.write_bytes(b"x" * (ai_client.MAX_IMAGE_BYTES + 1))
        with self.assertRaisesRegex(ai_client.AIClientError, "8 MB"):
            self.reply(draft())
        self.opener.open.assert_not_called()

    def test_missing_credentials_model_and_header_newline_are_rejected(self):
        for key, model in [("", "model"), ("test-key", ""), ("key\r\nInjected: x", "model")]:
            with self.subTest(key=repr(key), model=model):
                with self.assertRaises(ai_client.AIClientError):
                    ai_client.extract_case(self.image, key, model)
        self.opener.open.assert_not_called()

    def test_unlisted_model_does_not_assume_json_mode_support(self):
        self.reply(draft(), model="configured/vision-model")
        payload = json.loads(self.opener.open.call_args.args[0].data)
        self.assertNotIn("response_format", payload)

    def test_json_code_fences_are_accepted(self):
        self.opener.open.return_value = api_response("```JSON\n" + json.dumps(draft()) + "\n```")
        result = ai_client.extract_case(self.image, "test-key", "configured/vision-model")
        self.assertEqual(result, draft())

    def test_http_error_does_not_echo_key_or_provider_body(self):
        self.opener.open.side_effect = urllib.error.HTTPError(ai_client.API_URL, 401, "secret-test-key", {}, io.BytesIO(b"private provider response"))
        with self.assertRaises(ai_client.AIClientError) as caught:
            ai_client.extract_case(self.image, "secret-test-key", "model")
        self.assertNotIn("secret-test-key", str(caught.exception))
        self.assertNotIn("private provider response", str(caught.exception))
        self.assertIsNone(caught.exception.__cause__)

    def test_timeout_error_has_safe_message(self):
        self.opener.open.side_effect = TimeoutError("private request data")
        with self.assertRaises(ai_client.AIClientError) as caught:
            ai_client.extract_case(self.image, "secret-test-key", "model")
        self.assertNotIn("private request data", str(caught.exception))

    def test_oversized_and_truncated_responses_are_rejected(self):
        self.opener.open.return_value = io.BytesIO(b"x" * (ai_client.MAX_HTTP_RESPONSE_BYTES + 1))
        with self.assertRaises(ai_client.AIClientError):
            ai_client.extract_case(self.image, "test-key", "model")
        self.opener.open.return_value = api_response(json.dumps(draft()), finish_reason="length")
        with self.assertRaises(ai_client.AIClientError):
            ai_client.extract_case(self.image, "test-key", "model")

    def test_malformed_json_duplicate_keys_and_nonfinite_values_are_rejected(self):
        for text in ['{"case":', '{"case":null,"case":{}}', '{"value":NaN}', '{"value":1e999}']:
            with self.subTest(text=text):
                self.opener.open.return_value = api_response(text)
                with self.assertRaises(ai_client.AIClientError):
                    ai_client.extract_case(self.image, "test-key", "model")

    def test_out_of_scope_image_and_unknown_topic_are_rejected(self):
        for result in [{"case": None, "uncertainties": ["非支援題型"], "notes": "RLC 圖。"}, draft("arbitrary-rlc")]:
            with self.subTest(result=result):
                with self.assertRaises(ai_client.AIClientError):
                    self.reply(result)

    def test_unknown_case_fields_and_param_fields_are_rejected(self):
        result = draft()
        result["case"]["generated_code"] = "print('untrusted')"
        with self.assertRaises(ai_client.AIClientError):
            self.reply(result)
        result = draft()
        result["case"]["params"]["execute"] = "print('untrusted')"
        with self.assertRaises(ai_client.AIClientError):
            self.reply(result)

    def test_unclear_value_remains_null_in_editable_draft(self):
        result = draft()
        result["case"]["params"]["resistance"]["value"] = None
        result["uncertainties"] = ["電阻數字看不清楚。"]
        self.assertEqual(self.reply(result), result)

    def test_explanation_formats_verified_evidence_and_tentative_cause(self):
        result = {"candidates": [{"cause": "可能漏了一條支路", "evidence_ids": ["f0", "voltage_A"]}], "hint": "請先數節點 A 的支路。", "notes": "需要查看原列式確認。"}
        self.opener.open.return_value = api_response(json.dumps(result))
        analysis = {"findings": [{"evidence": "既有 KCL 殘差為 3 mA"}], "result": {"voltage_A": {"value": 4, "unit": "V"}}}
        text = ai_client.explain_with_ai(draft()["case"], analysis, "test-key", "model")
        self.assertIn("可能漏了一條支路", text)
        self.assertIn("3 mA", text)
        self.assertIn("voltage_A = 4 V", text)
        self.assertIn("請先數節點 A 的支路", text)

    def test_explanation_rejects_unknown_ids_and_model_written_evidence(self):
        for candidate in [{"cause": "假設", "evidence_ids": ["invented"]},
                          {"cause": "假設", "evidence": "偽造證據"},
                          {"cause": "假設", "evidence_ids": []}]:
            self.opener.open.return_value = api_response(json.dumps({"candidates": [candidate], "hint": "請檢查", "notes": ""}))
            with self.assertRaises(ai_client.AIClientError):
                ai_client.explain_with_ai({}, {"findings": [{"evidence": "原工具證據"}]}, "test-key", "model")

    def tutor_reply(self, level=1, work="", chapter=8, **changes):
        result = {"question_summary": "串聯 RLC 題目", "knowns": ["電感與電容"],
                  "unknowns": ["所求電容電壓"], "uncertainties": ["初始條件需確認"],
                  "hint": "先辨認阻尼類型。", "next_action": "請列出初始條件。",
                  "concepts": ["二階響應"], "verification": ai_client.TUTOR_VERIFICATION}
        result.update(changes)
        self.opener.open.return_value = api_response(json.dumps(result))
        return ai_client.tutor_from_image(self.image, chapter, work, level, "test-key", "model")

    def test_general_tutoring_all_chapters_without_typed_case_schema(self):
        for chapter in range(1, 14):
            with self.subTest(chapter=chapter):
                result = self.tutor_reply(chapter=chapter)
                self.assertNotIn("case", result)
                self.assertEqual(result["verification"], ai_client.TUTOR_VERIFICATION)

    def test_tutor_first_two_levels_request_hints_without_final_answers(self):
        for level in (1, 2):
            self.tutor_reply(level=level)
            payload = json.loads(self.opener.open.call_args.args[0].data)
            self.assertIn("最終答案", payload["messages"][0]["content"])
            self.assertIn("不給", payload["messages"][0]["content"])

    def test_tutor_level_three_requires_attempt_before_reading_or_sending_image(self):
        with self.assertRaises(ai_client.AIClientError):
            self.tutor_reply(level=3, work="  ")
        self.opener.open.assert_not_called()
        self.assertEqual(self.tutor_reply(level=3, work="我先列出特徵方程。" )["verification"], ai_client.TUTOR_VERIFICATION)

    def test_tutor_rejects_bad_chapter_extra_fields_and_false_verification(self):
        with self.assertRaises(ai_client.AIClientError):
            self.tutor_reply(chapter=14)
        self.opener.open.assert_not_called()
        for changes in [{"answer": "已驗證答案"}, {"verification": "工具已驗證"}, {"knowns": "錯誤型態"}]:
            with self.assertRaises(ai_client.AIClientError):
                self.tutor_reply(**changes)

    def test_explanation_rejects_more_than_two_causes(self):
        result = {"candidates": [{"cause": "假設", "evidence": "證據"}] * 3, "hint": "補資料", "notes": ""}
        self.opener.open.return_value = api_response(json.dumps(result))
        with self.assertRaises(ai_client.AIClientError):
            ai_client.explain_with_ai({}, {}, "test-key", "model")


if __name__ == "__main__":
    unittest.main()
