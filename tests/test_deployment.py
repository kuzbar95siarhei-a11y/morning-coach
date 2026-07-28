import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp.test_utils import TestClient, TestServer

import app
import config
import google_sheets
from health_server import (
    DEFAULT_PORT,
    HEALTH_RESPONSE,
    HealthServer,
    create_health_app,
    get_port,
)


class HealthServerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.server = TestServer(create_health_app())
        self.client = TestClient(self.server)
        await self.client.start_server()

    async def asyncTearDown(self) -> None:
        await self.client.close()

    async def test_root_and_health_are_safe(self) -> None:
        for route in ("/", "/health"):
            response = await self.client.get(route)
            self.assertEqual(response.status, 200)
            payload = await response.json()
            self.assertEqual(payload, HEALTH_RESPONSE)
            serialized = json.dumps(payload)
            for secret_name in (
                "BOT_TOKEN",
                "GOOGLE_SHEET_ID",
                "GOOGLE_CREDENTIALS_JSON",
                "ALLOWED_TELEGRAM_USER_ID",
            ):
                self.assertNotIn(secret_name, serialized)

    def test_port_from_environment_and_default(self) -> None:
        self.assertEqual(get_port({"PORT": "9123"}), 9123)
        self.assertEqual(get_port({}), DEFAULT_PORT)

    async def test_server_listens_on_all_interfaces_and_stops(self) -> None:
        fake_runner = AsyncMock()
        fake_site = AsyncMock()
        server = HealthServer(port=9000)
        with (
            patch("health_server.web.AppRunner", return_value=fake_runner),
            patch("health_server.web.TCPSite", return_value=fake_site) as site,
        ):
            await server.start()
            site.assert_called_once_with(fake_runner, "0.0.0.0", 9000)
            await server.stop()
        fake_runner.cleanup.assert_awaited_once()
        self.assertIsNone(server.runner)

    async def test_polling_and_health_share_event_loop(self) -> None:
        seen_loops = []
        server = HealthServer(host="127.0.0.1", port=0)

        async def fake_polling() -> None:
            seen_loops.append(asyncio.get_running_loop())
            await asyncio.sleep(0)

        await server.start()
        seen_loops.append(asyncio.get_running_loop())
        await fake_polling()
        await server.stop()
        self.assertIs(seen_loops[0], seen_loops[1])


class ShutdownTests(unittest.IsolatedAsyncioTestCase):
    async def test_graceful_shutdown_stops_scheduler_and_health(self) -> None:
        dispatcher = MagicMock()
        dispatcher._running_lock.locked.return_value = True
        dispatcher.stop_polling = AsyncMock()
        bot = MagicMock()
        bot.session.close = AsyncMock()
        health = MagicMock()
        health.stop = AsyncMock()
        with patch.object(app, "stop_scheduler") as stop_scheduler:
            await app.shutdown_application(dispatcher, bot, health)
        dispatcher.stop_polling.assert_awaited_once()
        stop_scheduler.assert_called_once()
        health.stop.assert_awaited_once()
        bot.session.close.assert_awaited_once()

    def test_scheduler_start_is_idempotent(self) -> None:
        fake_scheduler = MagicMock()
        fake_scheduler.running = False
        with patch("scheduler.scheduler", fake_scheduler):
            import scheduler

            scheduler.start_scheduler()
            fake_scheduler.running = True
            scheduler.start_scheduler()
        fake_scheduler.start.assert_called_once()


class CredentialsAndConfigTests(unittest.TestCase):
    def test_credentials_json_and_escaped_private_key(self) -> None:
        parsed = google_sheets.parse_credentials_json(
            '{"type":"service_account","private_key":"line1\\\\nline2"}'
        )
        self.assertEqual(parsed["private_key"], "line1\nline2")

    def test_credentials_file_is_local_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "credentials.json"
            path.write_text("{}", encoding="utf-8")
            with patch.dict(
                config.os.environ,
                {
                    "GOOGLE_CREDENTIALS_JSON": "",
                    "GOOGLE_CREDENTIALS_FILE": str(path),
                    "KOYEB_APP_NAME": "",
                },
                clear=False,
            ):
                config.validate_google_credentials_source()

    def test_required_environment_variables(self) -> None:
        with (
            patch.object(config, "load_dotenv"),
            patch.dict(config.os.environ, {}, clear=True),
        ):
            with self.assertRaisesRegex(RuntimeError, "BOT_TOKEN"):
                config.load_config()


class DeploymentFilesTests(unittest.TestCase):
    def test_procfile_and_gitignore(self) -> None:
        root = Path(__file__).resolve().parents[1]
        self.assertEqual(
            (root / "Procfile").read_text(encoding="utf-8").strip(),
            "web: python app.py",
        )
        ignored = (root / ".gitignore").read_text(encoding="utf-8-sig")
        for pattern in (".env", ".env.*", "credentials.json", "*.pem", "*.key"):
            self.assertIn(pattern, ignored)
        self.assertIn("!.env.example", ignored)


if __name__ == "__main__":
    unittest.main()
