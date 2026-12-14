import io
import json
import os
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from workbench import adviser, typesafe_gate


def _noul(value: float) -> dict:
    return {"type": "noul", "noul": value}


def _choice(option: str, local_prob: float, recompose_prob: float) -> dict:
    return {
        "type": "choice",
        "choice": option,
        "confidence": max(local_prob, recompose_prob),
        "probabilities": {"local_fix": local_prob, "recompose": recompose_prob},
    }


class TypeSafeGateTests(unittest.TestCase):
    @patch.dict(os.environ, {}, clear=True)
    @patch("workbench.typesafe_gate.screen_candidate")
    @patch("workbench.adviser._provider_json")
    @patch("workbench.adviser._recognize", return_value="A small flanged bracket.")
    def test_disabled_by_default(self, recognize, provider_json, screen):
        provider_json.return_value = {"passed": True, "observation": "Legible bracket.", "repair": "none"}
        result = adviser._review_geometry(
            {"request": "Make a bracket", "conversation": []},
            "Bracket brief",
            b"candidate-png",
            None,
            60.0,
        )
        self.assertFalse(typesafe_gate.gate_status()["enabled"])
        screen.assert_not_called()
        recognize.assert_called_once()
        self.assertTrue(result["passed"])

    @patch.dict(os.environ, {"TYPESAFE_API_KEY": "ts_only_no_flag"}, clear=True)
    def test_requires_explicit_enable_flag(self):
        status = typesafe_gate.gate_status()
        self.assertTrue(status["configured"])
        self.assertFalse(status["enabled"])

    @patch.dict(os.environ, {"TYPESAFE_API_KEY": "ts_secret_key", "ENMESH_TYPESAFE_VISUAL_GATE": "true"}, clear=True)
    def test_payload_builder_and_parent_asset_separation(self):
        turns = [{"role": "user", "content": f"turn-{i}"} for i in range(10)]
        payload, headers = typesafe_gate.build_visual_gate_request(
            request_text="Add a 4 mm flange",
            conversation=turns,
            parent_brief="Hollow cup",
            candidate_png=b"candidate-bytes",
            parent_png=b"parent-bytes",
        )
        self.assertEqual(headers["TypeSafe-Danger-Zone-Images"], "true")
        self.assertEqual(headers["Authorization"], "Bearer ts_secret_key")
        self.assertIn("candidate_sheet", payload["assets"])
        self.assertIn("parent_sheet", payload["assets"])
        self.assertEqual(len(payload["state"]["recent_conversation"]), 6)
        self.assertNotIn("proposed_brief", payload["state"])
        self.assertIn("preserves_parent", payload["questions"])

        payload_no_parent, _ = typesafe_gate.build_visual_gate_request(
            request_text="New box",
            conversation=[],
            parent_brief="Ignored",
            candidate_png=b"candidate-bytes",
            parent_png=None,
        )
        self.assertNotIn("preserves_parent", payload_no_parent["questions"])
        self.assertNotIn("parent_sheet", payload_no_parent["assets"])

    def test_truth_table_decisions(self):
        clear_pass = typesafe_gate.evaluate_visual_gate_answers(
            {
                "matches_request": _noul(0.91),
                "missing_defining_feature": _noul(0.08),
                "repair_scope": _choice("local_fix", 0.80, 0.20),
            },
            has_parent=False,
        )
        self.assertEqual(clear_pass["action"], "pass")
        self.assertTrue(clear_pass["passed"])
        self.assertLessEqual(clear_pass["risk"], typesafe_gate.PASS_RISK_MAX)

        parent_regression = typesafe_gate.evaluate_visual_gate_answers(
            {
                "matches_request": _noul(0.92),
                "missing_defining_feature": _noul(0.05),
                "preserves_parent": _noul(0.40),
                "repair_scope": _choice("local_fix", 0.85, 0.15),
            },
            has_parent=True,
        )
        self.assertEqual(parent_regression["action"], "escalate")
        self.assertEqual(parent_regression["suggested_repair"], "local")
        self.assertAlmostEqual(parent_regression["risk"], 0.6)

        borderline = typesafe_gate.evaluate_visual_gate_answers(
            {
                "matches_request": _noul(0.65),
                "missing_defining_feature": _noul(0.15),
                "repair_scope": _choice("recompose", 0.45, 0.55),
            },
            has_parent=False,
        )
        self.assertEqual(borderline["action"], "escalate")
        self.assertIsNone(borderline["suggested_repair"])

        clear_miss = typesafe_gate.evaluate_visual_gate_answers(
            {
                "matches_request": _noul(0.12),
                "missing_defining_feature": _noul(0.91),
                "repair_scope": _choice("recompose", 0.10, 0.90),
            },
            has_parent=False,
        )
        self.assertEqual(clear_miss["action"], "escalate")
        self.assertEqual(clear_miss["suggested_repair"], "recompose")

    @patch.dict(
        os.environ,
        {
            "TYPESAFE_API_KEY": "ts_secret_key",
            "ENMESH_TYPESAFE_VISUAL_GATE": "true",
            "OPENAI_API_KEY": "openai_secret",
        },
        clear=True,
    )
    @patch("workbench.adviser._provider_json")
    @patch("workbench.adviser._recognize")
    @patch("workbench.typesafe_gate.request.urlopen")
    def test_pass_fast_path_skips_frontier_calls(self, urlopen, recognize, provider_json):
        urlopen.return_value = io.BytesIO(
            json.dumps(
                {
                    "model": "jev-1.14.0",
                    "answers": {
                        "matches_request": _noul(0.94),
                        "missing_defining_feature": _noul(0.06),
                        "repair_scope": _choice("local_fix", 0.70, 0.30),
                    },
                }
            ).encode("utf-8")
        )
        review = adviser._review_geometry(
            {"request": "Make a bracket", "conversation": []},
            "Proposed brief",
            b"candidate-png",
            None,
            60.0,
        )
        self.assertTrue(review["passed"])
        self.assertEqual(review["screened_by"], "decision_model")
        recognize.assert_not_called()
        provider_json.assert_not_called()

        sent = urlopen.call_args.args[0]
        self.assertEqual(sent.get_header("Authorization"), "Bearer ts_secret_key")
        self.assertEqual(sent.get_header("Typesafe-danger-zone-images"), "true")

    @patch.dict(
        os.environ,
        {
            "TYPESAFE_API_KEY": "ts_secret_key",
            "ENMESH_TYPESAFE_VISUAL_GATE": "true",
            "OPENAI_API_KEY": "openai_secret",
        },
        clear=True,
    )
    @patch("workbench.adviser._provider_json")
    @patch("workbench.adviser._recognize", return_value="Rough cylinder")
    @patch("workbench.typesafe_gate.request.urlopen")
    def test_high_risk_escalates_to_frontier_reviewer(self, urlopen, recognize, provider_json):
        urlopen.return_value = io.BytesIO(
            json.dumps(
                {
                    "model": "jev-1.14.0",
                    "answers": {
                        "matches_request": _noul(0.50),
                        "missing_defining_feature": _noul(0.45),
                        "repair_scope": _choice("local_fix", 0.80, 0.20),
                    },
                }
            ).encode("utf-8")
        )
        provider_json.return_value = {"passed": False, "observation": "Missing notch.", "repair": "local"}
        review = adviser._review_geometry(
            {"request": "Notched collar", "conversation": []},
            "Brief",
            b"candidate-png",
            None,
            60.0,
        )
        self.assertFalse(review["passed"])
        self.assertEqual(review["repair"], "local")
        recognize.assert_called_once()
        provider_json.assert_called_once()

    @patch.dict(
        os.environ,
        {"TYPESAFE_API_KEY": "ts_secret_key", "ENMESH_TYPESAFE_VISUAL_GATE": "true"},
        clear=True,
    )
    @patch("workbench.typesafe_gate.request.urlopen")
    def test_errors_surface_as_adviser_error(self, urlopen):
        urlopen.side_effect = HTTPError("https://api.typesafe.ai/v1/systemone", 429, "rate limit", {}, None)
        with self.assertRaisesRegex(adviser.AdviserError, "429"):
            adviser._review_geometry({"request": "Box", "conversation": []}, "Brief", b"png", None, 60.0)

        urlopen.side_effect = TimeoutError("timed out")
        with self.assertRaisesRegex(adviser.AdviserError, "timed out"):
            adviser._review_geometry({"request": "Box", "conversation": []}, "Brief", b"png", None, 60.0)

        urlopen.side_effect = None
        urlopen.return_value = io.BytesIO(b'{"answers": {"matches_request": {"type": "noul", "noul": 0.9}}}')
        with self.assertRaises(adviser.AdviserError):
            adviser._review_geometry({"request": "Box", "conversation": []}, "Brief", b"png", None, 60.0)
