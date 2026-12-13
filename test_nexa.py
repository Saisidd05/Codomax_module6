"""End-to-end verification tests for Nexa AI (service, FastAPI SSE, and Streamlit UI)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from google.genai import errors
from streamlit.testing.v1 import AppTest

PROJECT_DIR = Path(__file__).resolve().parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

import auth_service  # noqa: E402
import llm_service  # noqa: E402
import main  # noqa: E402


class TestLLMServiceUnit(unittest.TestCase):
    def test_optimize_conversation_trims_to_window(self) -> None:
        msgs = [
            llm_service.ChatMessage(role="user" if i % 2 == 0 else "assistant", content=f"msg {i}")
            for i in range(6)
        ]
        contents, trimmed = llm_service.optimize_conversation(msgs, history_window=4)
        self.assertEqual(trimmed, 2)
        self.assertEqual(len(contents), 4)
        self.assertEqual(contents[0]["parts"][0]["text"], "msg 2")
        self.assertEqual(contents[-1]["role"], "model")

    def test_cost_calculation_and_budget_guard(self) -> None:
        cost = llm_service.calculate_cost_usd("gemini-3.5-flash-lite", 1_000_000, 1_000_000)
        self.assertAlmostEqual(cost, 0.50, places=6)
        with self.assertRaises(llm_service.LLMServiceError) as ctx:
            llm_service.check_budget(0.50, 0.50)
        self.assertEqual(ctx.exception.code, "budget_exceeded")
        self.assertEqual(ctx.exception.status_code, 429)

    def test_error_mapping(self) -> None:
        err_429 = errors.APIError(429, {"error": {"message": "Rate limit"}})
        mapped = llm_service.map_gemini_error(err_429)
        self.assertEqual(mapped.code, "rate_limited")
        self.assertTrue(mapped.retryable)

        err_401 = errors.APIError(401, {"error": {"message": "Bad key"}})
        mapped_auth = llm_service.map_gemini_error(err_401)
        self.assertEqual(mapped_auth.code, "auth_error")
        self.assertFalse(mapped_auth.retryable)

        mapped_timeout = llm_service.map_gemini_error(TimeoutError("timed out"))
        self.assertEqual(mapped_timeout.code, "network_error")
        self.assertTrue(mapped_timeout.retryable)


class TestFastAPIEndpoints(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(main.app)

    def test_home_health_and_config(self) -> None:
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn("Nexa AI", home.text)
        self.assertIn('id="landing-view"', home.text)
        self.assertIn('id="menu-drawer"', home.text)
        self.assertIn('id="open-settings-btn"', home.text)
        self.assertIn('id="open-profile-btn"', home.text)

        chat_page = self.client.get("/chat")
        self.assertEqual(chat_page.status_code, 200)
        self.assertIn('id="chat-view"', chat_page.text)
        self.assertIn('id="pinned-list"', chat_page.text)
        self.assertIn('id="inline-mode-toggle"', chat_page.text)
        self.assertIn('id="plus-btn"', chat_page.text)
        self.assertIn('id="sidebar-collapse-btn"', chat_page.text)

        login_page = self.client.get("/login")
        self.assertEqual(login_page.status_code, 200)
        self.assertIn('id="auth-view"', login_page.text)
        self.assertIn('id="login-form"', login_page.text)
        self.assertIn('id="signup-form"', login_page.text)

        signup_page = self.client.get("/signup")
        self.assertEqual(signup_page.status_code, 200)
        self.assertIn('id="signup-form"', signup_page.text)

        health = self.client.get("/api/health").json()
        self.assertEqual(health["status"], "ok")
        self.assertEqual(health["api_configured"], llm_service.is_api_configured())

        cfg = self.client.get("/api/config").json()
        self.assertGreaterEqual(len(cfg["models"]), 1)
        self.assertEqual(cfg["default_model"], llm_service.DEFAULT_MODEL)

    def test_stream_budget_exceeded_emits_error_event(self) -> None:
        res = self.client.post(
            "/api/chat/stream",
            json={
                "messages": [{"role": "user", "content": "Hello"}],
                "session_spent_usd": 1.0,
                "budget_limit_usd": 0.5,
            },
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn("event: error", res.text)
        self.assertIn("budget_exceeded", res.text)

    def test_live_streaming_and_structured_json(self) -> None:
        if not llm_service.is_api_configured():
            self.skipTest("GEMINI_API_KEY not configured")

        # Live streaming test
        with self.client.stream(
            "POST",
            "/api/chat/stream",
            json={
                "messages": [{"role": "user", "content": "Reply with just: Stream OK"}],
                "max_tokens": 128,
            },
        ) as response:
            self.assertEqual(response.status_code, 200)
            body = "".join(response.iter_text())

        self.assertIn("event: meta", body)
        self.assertIn("event: delta", body)
        self.assertIn("event: done", body)

        # Extract done payload
        done_lines = [
            line[5:].strip()
            for block in body.split("\n\n")
            if "event: done" in block
            for line in block.split("\n")
            if line.startswith("data:")
        ]
        self.assertEqual(len(done_lines), 1)
        done_payload = json.loads(done_lines[0])
        self.assertTrue(done_payload["answer"])
        self.assertGreater(done_payload["usage"]["total_tokens"], 0)

        # Structured JSON mode test
        structured_res = self.client.post(
            "/api/chat",
            json={
                "messages": [{"role": "user", "content": "Explain REST APIs in 1 sentence."}],
                "response_mode": "structured",
                "max_tokens": 512,
            },
        )
        self.assertEqual(structured_res.status_code, 200)
        data = structured_res.json()
        self.assertIsInstance(data["structured"], dict)
        self.assertIn("summary", data["structured"])
        self.assertIn("confidence", data["structured"])
        self.assertGreater(data["usage"]["total_tokens"], 0)

    def test_live_weather_tool_in_stream(self) -> None:
        if not llm_service.is_api_configured():
            self.skipTest("GEMINI_API_KEY not configured")

        with self.client.stream(
            "POST",
            "/api/chat/stream",
            json={
                "messages": [{"role": "user", "content": "what is the weather now"}],
                "enable_live_tools": True,
                "max_tokens": 256,
            },
        ) as response:
            self.assertEqual(response.status_code, 200)
            body = "".join(response.iter_text())

        self.assertIn("event: tool", body)
        self.assertIn("get_live_weather", body)
        self.assertIn("event: done", body)
        done_lines = [
            line[5:].strip()
            for block in body.split("\n\n")
            if "event: done" in block
            for line in block.split("\n")
            if line.startswith("data:")
        ]
        done_payload = json.loads(done_lines[0])
        self.assertIn("get_live_weather", done_payload["usage"]["tools_used"])
        self.assertNotIn("don't have access", done_payload["answer"].lower())

    def test_auth_signup_login_profile_and_logout(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "test_users.db"
            with patch.object(auth_service, "DB_PATH", db_path):
                auth_service.init_auth_db()
                client = TestClient(main.app)

                # Initially unauthenticated
                me0 = client.get("/api/auth/me")
                self.assertEqual(me0.status_code, 200)
                self.assertFalse(me0.json()["authenticated"])

                # Sign up
                signup = client.post(
                    "/api/auth/signup",
                    json={
                        "name": "Sai Siddharth",
                        "email": "sai@example.com",
                        "password": "password123",
                        "city": "Chennai",
                    },
                )
                self.assertEqual(signup.status_code, 200)
                self.assertEqual(signup.json()["user"]["name"], "Sai Siddharth")

                # Duplicate signup fails with 409
                dup = client.post(
                    "/api/auth/signup",
                    json={
                        "name": "Other",
                        "email": "sai@example.com",
                        "password": "password123",
                    },
                )
                self.assertEqual(dup.status_code, 409)

                # Authenticated check
                me1 = client.get("/api/auth/me")
                self.assertTrue(me1.json()["authenticated"])
                self.assertEqual(me1.json()["user"]["city"], "Chennai")

                # Update profile
                prof = client.put(
                    "/api/auth/profile",
                    json={
                        "name": "Sai S.",
                        "role": "AI Engineer",
                        "city": "Coimbatore",
                        "color": "#4f46e5",
                    },
                )
                self.assertEqual(prof.status_code, 200)
                self.assertEqual(prof.json()["user"]["city"], "Coimbatore")

                # Logout
                logout = client.post("/api/auth/logout")
                self.assertEqual(logout.status_code, 200)
                self.assertFalse(client.get("/api/auth/me").json()["authenticated"])

                # Wrong password fails with 401
                bad_login = client.post(
                    "/api/auth/login",
                    json={"email": "sai@example.com", "password": "wrong"},
                )
                self.assertEqual(bad_login.status_code, 401)

                # Valid login succeeds
                good_login = client.post(
                    "/api/auth/login",
                    json={"email": "sai@example.com", "password": "password123"},
                )
                self.assertEqual(good_login.status_code, 200)
                self.assertEqual(good_login.json()["user"]["name"], "Sai S.")


class TestStreamlitApp(unittest.TestCase):
    def test_streamlit_initial_render_and_mocked_chat(self) -> None:
        app_path = str(PROJECT_DIR / "app.py")
        at = AppTest.from_file(app_path, default_timeout=15).run()
        self.assertFalse(at.exception)

        fake_events = [
            {"event": "meta", "model": llm_service.DEFAULT_MODEL},
            {"event": "delta", "text": "Hello "},
            {"event": "delta", "text": "from Nexa AI!"},
            {
                "event": "done",
                "answer": "Hello from Nexa AI!",
                "structured": None,
                "usage": {
                    "prompt_tokens": 10,
                    "output_tokens": 5,
                    "total_tokens": 15,
                    "estimated_cost_usd": 0.000003,
                    "model": llm_service.DEFAULT_MODEL,
                    "trimmed_messages": 0,
                },
            },
        ]

        with patch("llm_service.stream_chat_events", return_value=iter(fake_events)):
            at.chat_input[0].set_value("Hi Nexa").run()

        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["session_tokens"], 15)
        open_id = at.session_state["chat_id"]
        msgs = at.session_state["chats"][open_id]
        self.assertEqual(len(msgs), 2)
        self.assertEqual(msgs[1]["content"], "Hello from Nexa AI!")


if __name__ == "__main__":
    unittest.main(verbosity=2)
