"""Exercise the same template contracts with and without a configured assistant."""

import json
import os
import unittest
from unittest.mock import patch

from workbench import providers
from workbench.mechanical import TEMPLATES
from workbench.suggestions import suggest


def example(key="window-v1", note="Hole spacing X 80 mm"):
    detail = {"template": key, "note": note}
    prompt = suggest(dict(detail, mode="prompt"))["prompt"]
    data = json.loads(prompt.rsplit("other fields: ", 1)[1])
    current = {k: v[1] for k, v in TEMPLATES[key]["inputs"].items()}
    return dict(detail, mode="review", inputs=current), data


class SuggestionTests(unittest.TestCase):
    @patch("workbench.providers._opener.open")
    def test_external_review_uses_original_numbers_and_current_inputs_without_network(self, remote):
        cases = [
            ("window-v1", "Margin 8 mm, thickness 6 mm, Y spacing 28 mm, X spacing 80 mm",
             ["Margin", "Thickness", "SpacingY", "SpacingX"], [96, 44, 6], {"SpacingX": 80}),
            ("flange-v1", "Bore 16 mm, hub diameter 34 mm, outside diameter 72 mm",
             ["Bore", "Hub", "OutsideDiameter"], [72, 72, 15], {"Bore": 16, "Hub": 34, "Spacing": 58}),
            ("tray-v1", "Floor 3 mm, outside depth 64 mm, wall 4 mm, outside width 102 mm",
             ["Floor", "OutsideY", "Wall", "OutsideX"], [102, 64, 20],
             {"Floor": 3, "Wall": 4, "SpacingX": 84, "SpacingY": 46}),
        ]
        for key, note, fields, size, changes in cases:
            with self.subTest(template=key):
                body, data = example(key, note)
                original = body["inputs"].copy()
                result = suggest(dict(body, reply=json.dumps(dict(data, fields=fields))))
                self.assertNotIn("problem", result)
                self.assertEqual(result["size_mm"], size)
                self.assertEqual(result["inputs"], dict(original, **changes))
                self.assertEqual(body["inputs"], original)
        remote.assert_not_called()

    def test_leading_decimal_keeps_its_value_but_rejects_signs_and_ranges(self):
        body, data = example("tray-v1", "Floor .5 mm")
        result = suggest(dict(body, reply=json.dumps(dict(data, fields=["Floor"]))))
        self.assertEqual(result["inputs"]["Floor"], 0.5)
        self.assertNotIn("problem", result)
        for note in ("Floor - .5 mm", "Floor .5 mm to .9 mm", "Wall .3 mm – .4 mm"):
            with self.subTest(note=note), self.assertRaisesRegex(ValueError, "positive number"):
                suggest(dict(mode="prompt", template="tray-v1", note=note))

    def test_reject_stale_incomplete_or_untrusted_replies(self):
        body, data = example()
        valid = dict(data, fields=["SpacingX"])
        for edit in (dict(template="tray-v1"), dict(unit="cm"), dict(ref="old"), dict(program="code"),
                     dict(value=1), dict(fields="SpacingX"), dict(fields=[]), dict(fields=["SpacingX", "Thickness"]),
                     dict(fields=[True]), dict(fields=["unclear"]), dict(fields=["Floor"]), dict(fields=[{}])):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                suggest(dict(body, reply=json.dumps(dict(valid, **edit))))
        for key in valid:
            with self.assertRaises(ValueError):
                suggest(dict(body, reply=json.dumps({k: v for k, v in valid.items() if k != key})))
        text = json.dumps(valid)
        for reply in ("[]", "null", "Here you go: " + text, "~~~json\n" + text + "\n~~~",
                      '{"unit":"cm",' + text[1:], text[:20], text * 40):
            with self.subTest(reply=reply[:12]), self.assertRaisesRegex(ValueError, "JSON"):
                suggest(dict(body, reply=reply))
        with self.assertRaisesRegex(ValueError, "current prompt"):
            suggest(dict(body, note="Hole spacing X 66 mm", reply=text))

    def test_conflicts_and_constraints_cannot_approve_an_edit(self):
        body, data = example(note="Outside width 104 mm, X spacing 80 mm, margin 8 mm")
        with self.assertRaisesRegex(ValueError, "88 mm"):
            suggest(dict(body, reply=json.dumps(dict(data, fields=["OutsideX", "SpacingX", "Margin"]))))
        with self.assertRaisesRegex(ValueError, "same dimension"):
            suggest(dict(body, reply=json.dumps(dict(data, fields=["SpacingX", "SpacingX", "Margin"]))))
        body, data = example("tray-v1", "Floor 3 mm, outside depth 64 mm, wall 4 mm, outside width 102 mm")
        # A local model mistook floor thickness for margin in a synthetic trial.
        data["fields"] = ["Margin", "OutsideY", "Wall", "OutsideX"]
        result = suggest(dict(body, reply=json.dumps(data)))
        self.assertEqual(result["size_mm"], [102, 64, 20])
        self.assertIn("post spacing", result["problem"])
        body, data = example(note="Outside width 14 mm")
        with self.assertRaisesRegex(ValueError, "twice"):
            suggest(dict(body, reply=json.dumps(dict(data, fields=["OutsideX"]))))
        body, data = example(note="Spacing X 64 mm")
        self.assertIn("already", suggest(dict(body, reply=json.dumps(dict(data, fields=["SpacingX"]))))["problem"])

    @patch("workbench.providers._opener.open")
    def test_invalid_or_incomplete_data_never_reaches_a_provider(self, remote):
        body, _ = example()
        ask = dict(body, mode="ask", provider="ollama", model="fixture")
        with patch.dict(os.environ, {"STUDIO_AI_PROVIDER": "ollama", "OLLAMA_MODEL": "fixture"}, clear=True):
            for note in ("", None, "0 mm", "0.009 mm", "1001 mm", "1 cm", "3 mm and 2 in", "12.2.2 mm", "2",
                         "-4 mm", "- 4 mm", "±3 mm", "4 mm to 6 mm", "2 mm or 4 mm", "2 mm – 3 mm", "3 mm?",
                         "Floor 3 mm and width unspecified", "4 mm " * 13, "4 mm" + " " * 500):
                with self.subTest(note=note), self.assertRaises(ValueError):
                    suggest(dict(ask, note=note))
            for edit in (dict(template="custom"), dict(model="other"), dict(provider="openai"), dict(inputs={}),
                         dict(inputs=dict(body["inputs"], Hole=True)), dict(inputs=dict(body["inputs"], Hole=0)),
                         dict(inputs=dict(body["inputs"], Added=20)), dict(features=[])):
                with self.subTest(edit=edit), self.assertRaises(ValueError):
                    suggest(dict(ask, **edit))
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ValueError):
            suggest(ask)
        remote.assert_not_called()

    @patch("workbench.providers._opener.open", side_effect=TimeoutError)
    def test_error_never_calls_a_second_service(self, remote):
        body, _ = example()
        with patch.dict(os.environ, {"STUDIO_AI_PROVIDER": "ollama", "OLLAMA_MODEL": "fixture",
                                     "OPENAI_API_KEY": "unused"}, clear=True):
            with self.assertRaisesRegex(providers.AdviserError, "timed out"):
                suggest(dict(body, mode="ask", provider="ollama", model="fixture"))
        remote.assert_called_once()
