import os
from dataclasses import dataclass

from aiohttp import web


DEFAULT_PORT = 8000
HEALTH_RESPONSE = {"status": "ok", "service": "morning-coach"}


def get_port(environ: dict[str, str] | None = None) -> int:
    source = os.environ if environ is None else environ
    value = source.get("PORT", "").strip()
    if not value:
        return DEFAULT_PORT
    try:
        port = int(value)
    except ValueError as error:
        raise RuntimeError("PORT должен быть целым числом.") from error
    if not 1 <= port <= 65535:
        raise RuntimeError("PORT должен быть в диапазоне от 1 до 65535.")
    return port


async def health_handler(_: web.Request) -> web.Response:
    return web.json_response(HEALTH_RESPONSE)


def create_health_app() -> web.Application:
    application = web.Application()
    application.router.add_get("/", health_handler)
    application.router.add_get("/health", health_handler)
    return application


@dataclass(slots=True)
class HealthServer:
    host: str = "0.0.0.0"
    port: int = DEFAULT_PORT
    runner: web.AppRunner | None = None

    async def start(self) -> None:
        if self.runner is not None:
            raise RuntimeError("Health server уже запущен.")
        runner = web.AppRunner(create_health_app())
        await runner.setup()
        try:
            await web.TCPSite(runner, self.host, self.port).start()
        except BaseException:
            await runner.cleanup()
            raise
        self.runner = runner

    async def stop(self) -> None:
        if self.runner is not None:
            runner, self.runner = self.runner, None
            await runner.cleanup()
