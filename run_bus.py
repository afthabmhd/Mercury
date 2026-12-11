"""Runs the simulated network, plus a small HTTP API to watch and disturb it."""

import asyncio
import hmac
import json
import logging

from aiohttp import web

from backend.config import BUS_API_PORT, cluster_secret
from networking.virtual_bus import ChaosConfig, VirtualNetworkBus


def build_app(bus: VirtualNetworkBus, secret: str) -> web.Application:
    @web.middleware
    async def require_secret(request, handler):
        given = request.headers.get("X-Cluster-Secret", "")
        if request.path != "/health" and not hmac.compare_digest(given.encode(), secret.encode()):
            raise web.HTTPUnauthorized()
        return await handler(request)

    async def health(_):
        return web.json_response({"status": "ok"})

    async def graph(_):
        return web.json_response(bus.graph())

    async def chaos(request):
        try:
            await bus.set_chaos(request.match_info["node_id"], ChaosConfig(**await request.json()))
        except KeyError:
            raise web.HTTPNotFound()
        return web.json_response(bus.graph())

    async def events(request):
        response = web.StreamResponse(headers={"Content-Type": "text/event-stream"})
        await response.prepare(request)
        queue = bus.events.subscribe()
        try:
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), 15)
                    await response.write(f"data: {json.dumps(event)}\n\n".encode())
                except asyncio.TimeoutError:
                    await response.write(b": keep-alive\n\n")
        except ConnectionError:
            pass
        finally:
            bus.events.unsubscribe(queue)
        return response

    app = web.Application(middlewares=[require_secret])
    app.router.add_get("/health", health)
    app.router.add_get("/graph", graph)
    app.router.add_get("/events", events)
    app.router.add_put("/chaos/{node_id}", chaos)
    return app


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)
    bus = VirtualNetworkBus(link_latency_ms=(8, 30))
    await bus.start()
    runner = web.AppRunner(build_app(bus, cluster_secret()), shutdown_timeout=1)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", BUS_API_PORT).start()
    try:
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()
        await bus.stop()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
