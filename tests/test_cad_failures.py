"""Synthetic SolidCraft diagnostics and the optional decision model."""

import io
import json
import os
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from workbench import adviser, typesafe_gate
from workbench.cad_worker.solidcraft import CadStepError, SolidCraftWorker


def step_error(command, error, step=2):
    detail = {"step": step, "command": command, "error": error, "params": {"name": "private"}}
    return SolidCraftWorker._build_error(json.dumps({"error": detail}), "private stderr")


def response(choice, probability):
    answer = {"type": "choice", "choice": choice, "probabilities": {choice: probability}}
    return io.BytesIO(json.dumps({"answers": {"failure": answer}}).encode())


class FailureTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"TYPESAFE_API_KEY": "test-key", "ENMESH_TYPESAFE_FAILURE_CLASSIFIER": "true"},
                         clear=True)
        env.start()
        self.addCleanup(env.stop)
        http = patch("workbench.typesafe_gate.request.urlopen")
        self.urlopen = http.start()
        self.addCleanup(http.stop)

    def test_local_classification_takes_precedence(self):
        for command, message, expected in [
            ("solid.fillet", "radius exceeded edge length", "fillet or chamfer"),
            ("solid.chamfer", "edge not found", "fillet or chamfer"),
            ("sketch.draw", "invalid curve", "sketch geometry"),
            ("parameters.add", "duplicate reference", "CAD script"),
            ("solid.loft", "profile is not closed", "sketch geometry"),
            ("solid.extrude", "unknown parameter", "CAD script"),
            ("solid.fillet", "disconnected body", "solid connectivity"),
            ("solid.chamfer", "timed out", "timeout"),
        ]:
            with self.subTest(command=command, message=message):
                self.assertEqual(adviser._failure_category(step_error(command, message), None), expected)
        self.assertEqual(adviser._failure_category(RuntimeError("SolidCraft exceeded 90 seconds."), None), "timeout")
        failed = {"checks": [{"passed": False}]}
        self.assertEqual(adviser._failure_category(step_error("solid.loft", "invalid wire"), failed), "measurement")
        self.urlopen.assert_not_called()

    def test_invalid_and_unstructured_errors_stay_local(self):
        for exc in [step_error("private/path", "invalid wire"), step_error("solid.loft", {"wire": "private"}),
                    step_error("solid.loft", "BRepAlgo_Unknown"), RuntimeError("invalid wire"),
                    SolidCraftWorker._build_error("bad json", "invalid wire")]:
            self.assertIn(adviser._failure_category(exc, None), ("CAD command", "CAD build"))
            self.assertNotIn("private", str(exc))
        self.urlopen.assert_not_called()

    def test_key_and_visual_review_do_not_enable_error_classification(self):
        error = step_error("solid.loft", "invalid wire")
        for env in [{}, {"TYPESAFE_API_KEY": "test", "ENMESH_TYPESAFE_VISUAL_GATE": "true"},
                    {"ENMESH_TYPESAFE_FAILURE_CLASSIFIER": "true"}]:
            with patch.dict(os.environ, env, clear=True):
                self.assertEqual(adviser._failure_category(error, None), "CAD command")
        self.urlopen.assert_not_called()

    def test_only_fixed_labels_leave_studio(self):
        error = step_error("solid.loft", "invalid wire Wire /private/part.sc sk-testsecret CustomName 42")
        self.assertIsInstance(error, CadStepError)
        self.assertEqual(error.step, 2)
        self.assertNotIn("/private", str(error))
        self.assertNotIn("sk-testsecret", str(error))
        self.urlopen.return_value = response("sketch", 0.91)
        with self.assertLogs(typesafe_gate.__name__, "INFO") as logs:
            feedback = adviser._repair_feedback(error, None)
        self.assertEqual(feedback["category"], "sketch geometry")
        self.urlopen.assert_called_once()
        req = self.urlopen.call_args.args[0]
        payload = json.loads(req.data)
        self.assertEqual(payload["state"], {"terms": ["invalid", "wire"]})
        self.assertNotIn("assets", payload)
        self.assertNotIn("typesafe-danger-zone-images", {name.lower() for name, _ in req.header_items()})
        self.assertIn(req.data.decode(), logs.output[0])
        for private in ("solid.loft", "private", "CustomName", "test-key", "testsecret"):
            self.assertNotIn(private, logs.output[0])

    def test_unknown_or_uncertain_answer_keeps_original_category(self):
        for choice, prob in [("unknown", 0.99), ("sketch", 0.64)]:
            self.urlopen.return_value = response(choice, prob)
            self.assertEqual(adviser._failure_category(step_error("solid.loft", "wire"), None), "CAD command")

    def test_bad_endpoint_does_not_hide_the_build_error(self):
        with patch.dict(os.environ, TYPESAFE_BASE_URL="https://invalid:port"), self.assertLogs(adviser.__name__, "WARNING"):
            self.assertEqual(adviser._failure_category(step_error("solid.loft", "wire"), None), "CAD command")
        self.urlopen.assert_not_called()

    def test_provider_failure_is_visible_and_does_not_block_repair(self):
        error = step_error("solid.loft", "invalid wire")
        self.urlopen.side_effect = [TimeoutError(), HTTPError("test", 429, "limit", {}, None),
                                    response("other", 1), response("edge", 3), io.BytesIO(b"{}")]
        for _ in range(5):
            with self.assertLogs(adviser.__name__, "WARNING"):
                feedback = adviser._repair_feedback(error, None)
            self.assertEqual(feedback["category"], "CAD command")
            self.assertEqual(feedback["error"], str(error))
