"""Synthetic protocol examples for the Studio assistant. No cloud credentials required."""

import base64
import io
import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch
from urllib import request
from urllib.error import HTTPError

from workbench import adviser, pipeline, providers
from workbench.cad_worker.solidcraft import _clean_env
from workbench.mechanical import TEMPLATES
from workbench.suggestions import suggest

QUESTION = {"kind": "question", "message": "How tall?", "program": "", "checks": [], "design_brief": ""}
PROVIDERS = {
    "openai": ("https://api.openai.com/v1/responses", "Authorization"),
    "openrouter": ("https://openrouter.ai/api/v1/chat/completions", "Authorization"),
    "ollama": ("http://127.0.0.1:11434/v1/chat/completions", None),
    "openai-compatible": ("https://fixture.invalid/api/v1/chat/completions", "Authorization"),
    "anthropic": ("https://api.anthropic.com/v1/messages", "X-api-key"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/models/fixture:generateContent", "X-goog-api-key"),
}


def configuration(name):
    env = {"STUDIO_AI_PROVIDER": name, "OPENAI_COMPATIBLE_BASE_URL": "https://fixture.invalid/api/v1/"}
    for provider in PROVIDERS:
        prefix = provider.upper().replace("-", "_")
        env[prefix + "_MODEL"] = "fixture"
        if provider != "ollama":
            env[prefix + "_API_KEY"] = "key-" + provider
    return env


def reply(provider, answer, limit=False):
    text = json.dumps(answer)
    if provider == "openai":
        result = {"status": "incomplete" if limit else "completed", "incomplete_details": {"reason": "max_output_tokens"},
                  "output": [{"type": "message", "content": [{"type": "output_text", "text": text}]}]}
    elif provider == "anthropic":
        result = {"stop_reason": "max_tokens" if limit else "end_turn", "content": [{"type": "text", "text": text}]}
    elif provider == "gemini":
        parts = [{"thought": True, "text": "ignore"}, {"text": text}]
        result = {"candidates": [{"finishReason": "MAX_TOKENS" if limit else "STOP", "content": {"parts": parts}}]}
    else:
        result = {"choices": [{"finish_reason": "length" if limit else "stop", "message": {"content": text}}]}
    return io.BytesIO(json.dumps(result).encode())


class ProviderTests(unittest.TestCase):
    @patch("workbench.providers._opener.open")
    def test_template_request_shares_only_note_and_fields_with_selected_provider(self, remote):
        detail = dict(template="flange-v1", note="Make the bore 15 mm")
        current = {k: v[1] for k, v in TEMPLATES["flange-v1"]["inputs"].items()}
        current["Hub"] = 32.125
        prompt = suggest(dict(detail, mode="prompt"))["prompt"]
        result = json.loads(prompt.rsplit("other fields: ", 1)[1])
        result["fields"] = ["Bore"]
        for name, (url, _) in PROVIDERS.items():
            env = dict(configuration(name), OPENAI_COMPATIBLE_DISABLE_THINKING="1")
            with self.subTest(provider=name), patch.dict(os.environ, env, clear=True):
                remote.return_value = reply(name, result)
                reviewed = suggest(dict(detail, mode="ask", provider=name, model="fixture", inputs=current))
                self.assertEqual(reviewed["inputs"], dict(current, Bore=15))
                req = remote.call_args.args[0]
                self.assertEqual(req.full_url, url)
                body = json.loads(req.data)
                self.assertIn(detail["note"], req.data.decode())
                for private in ("32.125", "features", "key-", "Spacing+2*Margin"):
                    self.assertNotIn(private, req.data.decode())
                if name in ("openai-compatible", "ollama"):
                    self.assertEqual(body["temperature"], 0)
                    schema = body["response_format"]["json_schema"]["schema"]
                    self.assertEqual(schema["properties"]["fields"]["maxItems"], 1)
                    self.assertNotIn("Floor", schema["properties"]["fields"]["items"]["enum"])
                if name == "openai-compatible":
                    self.assertEqual(body["chat_template_kwargs"], {"enable_thinking": False})
                else:
                    self.assertNotIn("chat_template_kwargs", body)
        self.assertEqual(remote.call_count, len(PROVIDERS))

    @patch("workbench.providers._opener.open")
    def test_planner_uses_only_selected_key_and_schema(self, remote):
        for name, (url, header) in PROVIDERS.items():
            with self.subTest(provider=name), patch.dict(os.environ, configuration(name), clear=True):
                remote.return_value = reply(name, QUESTION)
                self.assertEqual(adviser._native_decision({"request": "A mount"}, timeout_seconds=12), QUESTION)
                req = remote.call_args.args[0]
                self.assertEqual(remote.call_args.kwargs["timeout"], 12)
                self.assertEqual(req.full_url, url)
                status = adviser.configure_status()
                self.assertTrue(status["configured"])
                self.assertEqual(status["provider"], name)
                self.assertNotIn("key-", str(status) + repr(providers._provider()) + req.data.decode())
                credentials = {k: v for k, v in req.header_items() if k != "Content-type"}
                prefix = "Bearer " if header == "Authorization" else ""
                if name == "anthropic":
                    self.assertEqual(credentials.pop("Anthropic-version"), "2023-06-01")
                self.assertEqual(credentials, {header: prefix + "key-" + name} if header else {})
                body = json.loads(req.data)
                if name == "anthropic":
                    schema = body["output_config"]["format"]["schema"]
                    self.assertNotIn("maxItems", str(schema))
                    self.assertNotIn("minItems", str(schema))
                    self.assertIn("maxItems", str(adviser.NATIVE_SCHEMA))
                elif name == "gemini":
                    schema = body["generationConfig"]["responseJsonSchema"]
                    self.assertEqual(body["generationConfig"]["responseMimeType"], "application/json")
                elif name == "openai":
                    schema = body["text"]["format"]["schema"]
                    self.assertFalse(body["store"])
                else:
                    schema = body["response_format"]["json_schema"]["schema"]
                self.assertEqual(schema["required"], adviser.NATIVE_SCHEMA["required"])

    @patch("workbench.providers._opener.open")
    def test_images_and_context_stay_in_order(self, remote):
        review = {"passed": True, "observation": "A cup.", "repair": "none"}
        for name in PROVIDERS:
            with self.subTest(provider=name), patch.dict(os.environ, configuration(name), clear=True):
                remote.side_effect = [reply(name, {"recognition": "Cup"}), reply(name, review)]
                context = {"request": "taller", "conversation": [], "profile": "private"}
                self.assertEqual(adviser._review_geometry(context, "a cup", b"new", b"old", 40), review)
                reading, comparison = [call.args[0].data.decode() for call in remote.call_args_list[-2:]]
                old, new = [base64.b64encode(image).decode() for image in (b"old", b"new")]
                self.assertNotIn(old, reading)
                self.assertIn(new, reading)
                self.assertNotIn("taller", reading)
                self.assertNotIn("private", comparison)
                self.assertLess(comparison.index(old), comparison.index(new))
                self.assertIn("image/png", comparison)
                if name == "anthropic":
                    self.assertEqual(json.loads(comparison)["messages"][0]["content"][2]["source"]["data"], old)
                elif name == "gemini":
                    self.assertEqual(json.loads(comparison)["contents"][0]["parts"][4]["inlineData"]["data"], new)
                elif name == "openai":
                    request = json.loads(comparison)
                    self.assertFalse(request["store"])
                    parts = request["input"][0]["content"]
                    self.assertEqual([p["type"] for p in parts],
                                     ["input_text", "input_text", "input_image", "input_text", "input_image"])
                    self.assertEqual(parts[2]["image_url"], "data:image/png;base64," + old)
                    self.assertEqual(parts[4]["image_url"], "data:image/png;base64," + new)
                else:
                    image = json.loads(comparison)["messages"][1]["content"][4]
                    self.assertEqual(image["image_url"]["url"], "data:image/png;base64," + new)

    @patch("workbench.providers._opener.open")
    def test_bad_config_does_not_fall_back_to_openai(self, remote):
        for override in [{"STUDIO_AI_PROVIDER": "openai", "OPENAI_API_KEY": ""},
                         {"STUDIO_AI_PROVIDER": "gemini", "GEMINI_API_KEY": ""},
                         {"STUDIO_AI_PROVIDER": "unknown"}, {"ANTHROPIC_API_KEY": ""},
                         {"ANTHROPIC_MODEL": ""}, {"STUDIO_AI_PROVIDER": "gemini", "GEMINI_MODEL": "../bad"}]:
            with patch.dict(os.environ, configuration("anthropic") | override, clear=True):
                self.assertFalse(adviser.configure_status()["configured"])
                with self.assertRaises(adviser.AdviserError):
                    adviser.advise([], None)
        for url in ("", "http://remote.invalid/v1", "https://user:secret@host/v1", "https://host/v1?key=secret",
                    "https://host:invalid", "https://host/#secret", "http://localhost.example.com"):
            env = configuration("openai-compatible") | {"OPENAI_COMPATIBLE_BASE_URL": url}
            with patch.dict(os.environ, env, clear=True):
                self.assertFalse(adviser.configure_status()["configured"])
                self.assertNotIn("secret", str(adviser.configure_status()))
        remote.assert_not_called()

    @patch("workbench.providers._opener.open")
    def test_errors_and_incomplete_output_do_not_start_a_build(self, remote):
        for name in PROVIDERS:
            with self.subTest(provider=name), patch.dict(os.environ, configuration(name), clear=True):
                remote.side_effect = [reply(name, QUESTION, limit=True), io.BytesIO(b"{}"), reply(name, []),
                                      HTTPError("private", 403, "private", {}, None),
                                      HTTPError("private", 429, "private", {}, None), TimeoutError()]
                for reason in ("length limit", "unreadable", "unreadable", "HTTP 403", "quota", "timed out"):
                    with self.assertRaisesRegex(adviser.AdviserError, reason) as exc:
                        adviser._native_decision({})
                    self.assertNotIn("private", str(exc.exception))

    @patch("workbench.providers._opener.open")
    def test_malformed_or_unsafe_plans_never_reach_the_worker(self, remote):
        for name in PROVIDERS:
            with self.subTest(provider=name), patch.dict(os.environ, configuration(name), clear=True):
                unsafe = json.dumps({"commands": [{"command": "file.export", "params": {}}]})
                edit = QUESTION | {"kind": "edit", "design_brief": "A box", "program": unsafe}
                remote.side_effect = [reply(name, edit), reply(name, QUESTION | {"extra": "bad"}),
                                      io.BytesIO(b"x" * (providers.MAX_RESPONSE + 1))]
                for reason in ("forbidden", "unreadable", "length limit"):
                    with self.assertRaisesRegex(adviser.PlanFormatError, reason):
                        adviser._validate_native_action(adviser._native_decision({}))

    @patch("workbench.pipeline.subprocess.run")
    def test_keys_stay_out_of_cad_and_slicer_processes(self, run):
        with patch.dict(os.environ, configuration("gemini"), clear=True):
            run.return_value.returncode = 0
            pipeline._run(["slicer"], timeout=10)
            for env in (_clean_env(), run.call_args.kwargs["env"]):
                self.assertFalse(any(key.endswith("_API_KEY") for key in env))

    def test_remote_provider_keeps_the_configured_proxy(self):
        proxy = providers._ProviderProxy({})
        req = request.Request("https://fixture.invalid/v1/chat/completions")
        with patch.object(request.ProxyHandler, "proxy_open") as forward:
            proxy.proxy_open(req, "http://proxy.invalid", "https")
            forward.assert_called_once_with(req, "http://proxy.invalid", "https")

    def test_loopback_compatible_server_and_redirect_rejection(self):
        received = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                received.append((self.path, self.headers.get("Authorization"), payload))
                if len(received) == 1:
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(reply("ollama", {"kind": "question", "message": "Size?", "params": None}).read())
                else:
                    self.send_response(302)
                    self.send_header("Location", "/unexpected")
                    self.end_headers()

        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                env = {"STUDIO_AI_PROVIDER": "ollama", "OLLAMA_MODEL": "local",
                       "OLLAMA_BASE_URL": f"http://127.0.0.1:{server.server_port}/v1"}
                # Simulate an inherited HTTP proxy without relying on the host's proxy settings.
                proxy = providers._ProviderProxy({"http": "http://127.0.0.1:1"})
                opener = request.build_opener(providers._NoRedirect, proxy)
                with patch.dict(os.environ, env, clear=True), patch.object(providers, "_opener", opener):
                    self.assertEqual(adviser.advise([], None)["message"], "Size?")
                    with self.assertRaisesRegex(adviser.AdviserError, "HTTP 302"):
                        adviser._native_decision({})
            finally:
                server.shutdown()
                thread.join()
        self.assertEqual(len(received), 2)
        self.assertEqual(received[0][:2], ("/v1/chat/completions", None))
        self.assertEqual(received[0][2]["model"], "local")
