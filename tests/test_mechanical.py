"""Checks for the linked, editable mechanical sketches."""

from copy import deepcopy
import json
import unittest

from workbench.drafts import check_constraint, draft_prompt, parse_draft
from workbench.manual import compile_design
from workbench.mechanical import TEMPLATES


def sketch(key, **edits):
    spec = TEMPLATES[key]
    values = {k: default for k, (_, default) in spec["inputs"].items()}
    return dict(version=1, name=spec["name"], template=key, variables={**values, **edits},
                features=deepcopy(spec["features"]))


class MechanicalTemplateTests(unittest.TestCase):
    def test_each_input_changes_the_compiled_solid_and_survives_customization(self):
        for key in TEMPLATES:
            design = sketch(key)
            original = compile_design(design)
            del design["template"]
            self.assertEqual(compile_design(design), original)
            for field, value in design["variables"].items():
                with self.subTest(key=key, field=field):
                    self.assertNotEqual(compile_design(sketch(key, **{field: value + 0.1})), original)

    def test_template_rejects_incomplete_or_changed_features(self):
        for edit in ({"template": []}, {"template": "future"}, {"base": {}},
                     {"variables": {}}, {"features": []}):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                compile_design({**sketch("tray-v1"), **edit})
        design = sketch("window-v1")
        design["features"][-1]["x"] = 0
        with self.assertRaisesRegex(ValueError, "customize"):
            compile_design(design)
        del design["template"]
        compile_design(design)

    def test_invalid_combinations_stop_before_cad(self):
        for key, inputs, reason in [
            ("window-v1", {"SpacingX": True}, "Spacing X"),
            ("window-v1", {"Margin": 0}, "Edge margin"),
            ("window-v1", {"Seat": 4}, "seat"),
            ("window-v1", {"Recess": 6}, "shallower"),
            ("window-v1", {"Margin": 4}, "edge margin"),
            ("window-v1", {"WindowX": 80}, "inside"),
            ("window-v1", {"WindowX": 60, "WindowY": 24}, "opening"),
            ("flange-v1", {"Bore": 28}, "bore"),
            ("flange-v1", {"Margin": 2.5}, "rim"),
            ("flange-v1", {"Spacing": 33}, "hub"),
            ("flange-v1", {"Spacing": 13, "Hole": 10, "Hub": 2, "Bore": 1}, "adjacent"),
            ("tray-v1", {"Wall": 5}, "post spacing"),
            ("tray-v1", {"Bore": 8}, "smaller"),
            ("tray-v1", {"Floor": 15}, "rim"),
            ("tray-v1", {"NotchZ": 19}, "notch"),
            ("tray-v1", {"NotchX": 78}, "notch"),
            ("tray-v1", {"SpacingY": 999}, "1000"),
        ]:
            with self.subTest(key=key, inputs=inputs), self.assertRaisesRegex(ValueError, reason):
                compile_design(sketch(key, **inputs))

    def test_revision_review_keeps_template_links_and_rechecks_clearances(self):
        revision = dict(id="plate", manual=sketch("window-v1"), measurements={"bbox_mm": [80, 44, 6]})
        prompt = draft_prompt(revision, "SpacingX")
        reply = json.loads(prompt.split("Current values: ")[1])
        reply.update(value_mm=80, size_mm=[96, 44, 6])
        design, _ = parse_draft(revision, json.dumps(reply))
        self.assertEqual(design["template"], "window-v1")
        self.assertEqual(revision["manual"]["variables"]["SpacingX"], 64)
        target = dict(kind="spacing", first=4, second=6, target_mm=80)
        self.assertEqual(check_constraint(design, {}, target)["actual_mm"], 80)
        with self.assertRaisesRegex(ValueError, "counterbores"):
            parse_draft(revision, json.dumps(dict(reply, value_mm=6, size_mm=[22, 44, 6])))
