import asyncio
import json
import logging
from aiohttp import web
from networking.virtual_bus import VirtualNetworkBus, ChaosConfig

logging.basicConfig(level=logging.INFO)

BUS_ADMIN_PORT = 9998


async def main():
    bus = VirtualNetworkBus()
    await bus.start()
    print("VirtualBus running on ws://localhost:9999")

    # ── Simple HTTP admin server ──────────────────────────────────────────────
    # Serves the bus's authoritative network graph so the AdminDashboard
    # can show the TRUE network state rather than Alice's partial view.

    async def handle_graph(request):
        topo = bus._build_topo_packet()
        # Build nodes list from all known DIDs
        alias_map = {"node_0": "Alice", "node_1": "Relay 1", "node_2": "Relay 2", "node_3": "Bob"}
        nodes = []
        for did, node_id in topo["dids"].items():
            nodes.append({
                "id": did,
                "label": alias_map.get(node_id, node_id),
                "type": "relay" if "relay" in alias_map.get(node_id, "").lower() else
                        "admin" if node_id == "node_0" else "contact",
                "color": "#25D366" if node_id == "node_0" else
                         "#F0A500" if node_id in ("node_1", "node_2") else "#5B8DEF",
            })
        edges = []
        for edge in topo["edges"]:
            edges.append({
                "source": edge["from"],
                "target": edge["to"],
                "channel": "virtual",
                "latency_ms": 10,
                "color": "#F0A500",
            })
        response_data = {"nodes": nodes, "edges": edges}
        return web.Response(
            text=json.dumps(response_data),
            content_type="application/json",
            headers={"Access-Control-Allow-Origin": "*"},
        )

    async def handle_health(request):
        return web.Response(text=json.dumps({"status": "ok", "nodes": len(bus._connections)}),
                            content_type="application/json",
                            headers={"Access-Control-Allow-Origin": "*"})

    app = web.Application()
    app.router.add_get("/graph", handle_graph)
    app.router.add_get("/health", handle_health)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "localhost", BUS_ADMIN_PORT)
    await site.start()
    print(f"Bus admin HTTP at http://localhost:{BUS_ADMIN_PORT}/graph")

    print("Press Ctrl+C to stop")
    try:
        await asyncio.Future()  # run forever
    except KeyboardInterrupt:
        await bus.stop()
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
