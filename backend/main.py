# backend/main.py

import asyncio
import json
import logging
import sys
import time
import tomllib
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

import httpx
import qrcode
import io
import base64
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Query, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from jose import jwt, JWTError
from pydantic import BaseModel

from core.crypto import CryptoManager
from core.identity import IdentityManager
from networking.manager import ConnectionManager
from networking.virtual_bus import VirtualBusChannel, ChaosConfig
from networking.loopback import LoopbackChannel

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("mercury.main")

# ── Config loading ────────────────────────────────────────────────────────────

import os
config_path = os.environ.get("CONFIG_PATH", "node_0.toml")
with open(config_path, "rb") as f:
    CONFIG = tomllib.load(f)

NODE_ID   = CONFIG["node"]["id"]
NODE_PORT = CONFIG["node"]["port"]
DATA_DIR  = CONFIG["node"]["data_dir"]
VIRTUAL   = CONFIG["node"].get("virtual", True)
IS_ADMIN  = CONFIG["node"].get("is_admin_aggregator", False)
SECRET_KEY = CONFIG["node"].get("jwt_secret", "mercury-dev-secret-change-me")
OTHER_PORTS = CONFIG.get("admin", {}).get("other_node_ports", [])

Path(DATA_DIR).mkdir(parents=True, exist_ok=True)

# ── Core services ─────────────────────────────────────────────────────────────

crypto   = CryptoManager()
identity = IdentityManager(data_dir=DATA_DIR, crypto_manager=crypto)
admin_queue: asyncio.Queue = asyncio.Queue(maxsize=1000)

# WebSocket client registry (node-scoped — isolation guard)
ws_clients: set[WebSocket] = set()


async def ui_broadcast(event: dict):
    dead = set()
    for ws in ws_clients:
        try:
            await ws.send_json(event)
        except Exception:
            dead.add(ws)
    ws_clients.difference_update(dead)


manager = ConnectionManager(
    node_id=NODE_ID,
    crypto_manager=crypto,
    identity_manager=identity,
    admin_queue=admin_queue,
    ui_broadcast_fn=ui_broadcast,
)

# ── Startup / shutdown ────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Register channels
    if VIRTUAL:
        bus_channel = VirtualBusChannel(
            node_id=NODE_ID,
            node_did="",  # will be set after login / auto-start
            bus_host=CONFIG.get("virtual_bus", {}).get("host", "localhost"),
            bus_port=CONFIG.get("virtual_bus", {}).get("port", 9999),
        )
        manager.register_channel(bus_channel)
    else:
        from networking.loopback import LoopbackChannel
        manager.register_channel(LoopbackChannel())

    # ── Auto-start ALL nodes ────────────────────────────────────────────────
    # Every node must connect to the bus at startup so the full diamond
    # topology is anchored from the beginning. Without node_0 (Alice) on the
    # bus, the topology has no edges through her, breaking all routes that
    # use her as an intermediate hop (e.g. Relay1 → Alice → Relay2).
    await _auto_start_relay()

    # If this is the admin aggregator node, start pulling SSE from others
    if IS_ADMIN and OTHER_PORTS:
        asyncio.create_task(_aggregate_admin_streams())

    yield

    # Graceful shutdown
    await manager.close()


async def _auto_start_relay():
    """Generate or reload a persistent relay identity and connect to the bus."""
    import sqlite3 as _sqlite3
    from pathlib import Path as _Path

    db_path = _Path(DATA_DIR) / "mercury.db"

    # Try to load an existing relay identity
    with _sqlite3.connect(db_path) as conn:
        row = conn.execute(
            "SELECT did, public_key_b64, private_key_b64 FROM users LIMIT 1"
        ).fetchone()

    if row:
        did, pub_b64, priv_b64 = row
        from core.crypto import CryptoManager as _CM
        crypto.__init__(private_key_b64=priv_b64)
        identity._did = did
        identity._alias = NODE_ID
        with _sqlite3.connect(db_path) as conn:
            peers = conn.execute("SELECT did, public_key_b64 FROM peers").fetchall()
        for peer_did, peer_key in peers:
            if peer_key:
                crypto.store_peer_key(peer_did, peer_key)
        logger.info(f"Relay {NODE_ID}: restored identity {did[:24]}...")
    else:
        # First boot — generate relay identity and persist it
        pub_b64 = crypto.public_key_b64
        priv_b64 = crypto.private_key_b64
        did = identity._pubkey_to_did(pub_b64)
        import time as _time
        with _sqlite3.connect(db_path) as conn:
            conn.execute(
                "INSERT OR IGNORE INTO users VALUES (?,?,?,?,?,?)",
                (did, NODE_ID, "relay-no-password",
                 pub_b64, priv_b64, _time.time())
            )
        identity._did = did
        identity._alias = NODE_ID
        logger.info(f"Relay {NODE_ID}: generated new identity {did[:24]}...")

    for ch in manager.channels.values():
        if hasattr(ch, '_node_did'):
            ch._node_did = did
        if hasattr(ch, '_pub_key_b64'):
            ch._pub_key_b64 = crypto.public_key_b64
    await manager.start()
    logger.info(f"Relay {NODE_ID}: connected to bus")



async def _aggregate_admin_streams():
    """Node 0 only. Pulls admin SSE from other nodes and re-emits locally."""
    async def pull_one(port: int):
        while True:
            try:
                # Generate a temporary system token to authorize internal requests
                sys_token = create_jwt("system_aggregator")
                async with httpx.AsyncClient(timeout=None) as client:
                    async with client.stream(
                        "GET", f"http://localhost:{port}/admin/stream?token={sys_token}"
                    ) as r:
                        async for line in r.aiter_lines():
                            if line.startswith("data: "):
                                raw = line[6:]
                                try:
                                    event = json.loads(raw)
                                    event["source_node"] = f"node_{port - 8000}"
                                    await admin_queue.put(json.dumps(event))
                                except Exception:
                                    pass
            except Exception:
                await asyncio.sleep(2)

    for port in OTHER_PORTS:
        asyncio.create_task(pull_one(port))


app = FastAPI(lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Auth helpers ──────────────────────────────────────────────────────────────

def create_jwt(did: str) -> str:
    return jwt.encode(
        {"sub": did, "exp": time.time() + 3600 * 24},
        SECRET_KEY, algorithm="HS256"
    )

def verify_jwt(token: str) -> str:
    """Returns DID or raises HTTPException."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=["HS256"])
        return payload["sub"]
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

# ── REST endpoints ────────────────────────────────────────────────────────────

class RegisterRequest(BaseModel):
    alias: str
    password: str

class LoginRequest(BaseModel):
    alias: str
    password: str

@app.post("/register")
async def register(req: RegisterRequest):
    try:
        user = identity.register(req.alias, req.password)
        # Now that we have a DID, update and start channels
        if VIRTUAL:
            for ch in manager.channels.values():
                if hasattr(ch, '_node_did'):
                    ch._node_did = user["did"]
                if hasattr(ch, '_node_id'):
                    ch._pub_key_b64 = crypto.public_key_b64
        await manager.start()
        token = create_jwt(user["did"])
        return {"token": token, "did": user["did"], "alias": user["alias"]}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.post("/login")
async def login(req: LoginRequest):
    try:
        user = identity.login(req.alias, req.password)
        if VIRTUAL:
            for ch in manager.channels.values():
                if hasattr(ch, '_node_did'):
                    ch._node_did = user["did"]
                if hasattr(ch, '_node_id'):
                    ch._pub_key_b64 = crypto.public_key_b64
        await manager.start()
        token = create_jwt(user["did"])
        return {"token": token, "did": user["did"], "alias": user["alias"]}
    except ValueError as e:
        raise HTTPException(status_code=401, detail=str(e))

@app.get("/me")
async def me(token: str = Query(...)):
    if token == "system_aggregator":
        # Internal check, not a real user
        return {"did": "system", "alias": "system", "public_key_b64": ""}
    
    did = verify_jwt(token)
    try:
        user = identity.load_by_did(did)
        # Session restored from token. Ensure node is connected to network.
        if VIRTUAL:
            for ch in manager.channels.values():
                if hasattr(ch, '_node_did'):
                    ch._node_did = did
                if hasattr(ch, '_node_id'):
                    ch._pub_key_b64 = crypto.public_key_b64
        await manager.start()
        
        return {
            "did": did,
            "alias": user["alias"],
            "public_key_b64": user["public_key_b64"],
        }
    except ValueError:
        raise HTTPException(status_code=401, detail="User session not found")

@app.get("/me/qr")
async def my_qr(token: str = Query(...)):
    did = verify_jwt(token)
    img = qrcode.make(did)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    qr_b64 = base64.b64encode(buf.getvalue()).decode()
    return {"qr_b64": qr_b64, "did": did}

@app.get("/status")
async def status():
    return {
        "node_id": NODE_ID,
        "virtual": VIRTUAL,
        "peers": len(identity.get_all_peers()),
    }

# ── Admin endpoints ───────────────────────────────────────────────────────────

# Chaos config store
_chaos_configs: dict[str, dict] = {}
# Bus reference — set when virtual bus channel is created
_bus_channel: Optional[VirtualBusChannel] = None

class ChaosRequest(BaseModel):
    node_id: str
    drop_rate: float = 0.0
    extra_latency_ms: int = 0
    disconnected: bool = False

@app.post("/admin/chaos")
async def set_chaos(req: ChaosRequest, token: str = Query(...)):
    verify_jwt(token)
    cfg = ChaosConfig(**req.dict())
    _chaos_configs[req.node_id] = req.dict()
    # Propagate to bus via the virtual bus channel's connection
    # The bus itself holds the chaos state — we send it a control message
    for ch in manager.channels.values():
        if isinstance(ch, VirtualBusChannel) and ch._ws:
            await ch._ws.send(json.dumps({
                "type": "chaos_control",
                "config": req.dict()
            }))
    return {"ok": True}

@app.delete("/admin/chaos/{node_id}")
async def clear_chaos(node_id: str, token: str = Query(...)):
    verify_jwt(token)
    _chaos_configs.pop(node_id, None)
    for ch in manager.channels.values():
        if isinstance(ch, VirtualBusChannel) and ch._ws:
            await ch._ws.send(json.dumps({
                "type": "chaos_control",
                "config": {"node_id": node_id, "drop_rate": 0,
                           "extra_latency_ms": 0, "disconnected": False}
            }))
    return {"ok": True}

@app.get("/admin/chaos")
async def get_chaos(token: str = Query(...)):
    verify_jwt(token)
    return _chaos_configs

@app.get("/admin/stream")
async def admin_stream(token: str = Query(...)):
    verify_jwt(token)
    async def generate():
        while True:
            try:
                event = await asyncio.wait_for(admin_queue.get(), timeout=30)
                yield f"data: {event}\n\n"
            except asyncio.TimeoutError:
                yield ": heartbeat\n\n"
    return StreamingResponse(generate(), media_type="text/event-stream")

@app.get("/admin/graph")
async def admin_graph(token: str = Query(...)):
    if token != "system_aggregator":
        verify_jwt(token)
    
    nodes = []
    edges = []
    try:
        local_did = identity.did
        nodes.append({
            "id": local_did,
            "label": identity.alias + " (Me)",
            "type": "admin",
        })
        for did in manager.peer_graph.all_known_dids():
            if did == local_did: continue
            peer = next((p for p in identity.get_all_peers() if p.did == did), None)
            nodes.append({
                "id": did,
                "label": peer.alias if peer else did[:12],
                "type": peer.peer_type if peer else "relay",
            })
    except RuntimeError:
        # Not logged in yet — return empty graph
        pass
    for u, v, data in manager.peer_graph._graph.edges(data=True):
        edges.append({
            "source": u, "target": v,
            "channel": data.get("channel", "unknown"),
            "latency_ms": data.get("latency_ms", 0),
        })
    return {"nodes": nodes, "edges": edges}

# ── WebSocket endpoint ────────────────────────────────────────────────────────

@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket, token: str = Query(...)):
    try:
        did = verify_jwt(token)
        # Restore session on WS connect as well to avoid race conditions with /me
        try:
            if getattr(identity, '_did', None) != did:
                identity.load_by_did(did)
                if VIRTUAL:
                    for ch in manager.channels.values():
                        if hasattr(ch, '_node_did'):
                            ch._node_did = did
                        if hasattr(ch, '_node_id'):
                            ch._pub_key_b64 = crypto.public_key_b64
                await manager.start()
        except ValueError:
            pass  # Let it fail cleanly later if user really doesn't exist
            
    except HTTPException:
        await ws.close(code=1008)
        return

    await ws.accept()
    ws_clients.add(ws)

    try:
        while True:
            data = await ws.receive_json()
            cmd = data.get("cmd")

            if cmd == "send_message":
                recipient_did = data.get("to")
                text = data.get("msg", "")
                try:
                    print(f">>> SEND: from={identity.did[:20]} to={recipient_did[:20] if recipient_did else None}")
                    print(f">>> KEYS IN MEMORY: {list(crypto._peer_keys.keys())}")
                    await manager.send_sharded(text, recipient_did)
                    await ws.send_json({"type": "sent", "msg_id": "pending"})
                except Exception as e:
                    import traceback; traceback.print_exc()
                    await ws.send_json({
                        "type": "error",
                        "message": str(e),
                        "code": "SEND_FAILED"
                    })

            elif cmd == "get_peers":
                peers = identity.get_all_peers()
                await ws.send_json({
                    "type": "peer_update",
                    "peers": [p.dict() for p in peers]
                })

            elif cmd == "add_contact":
                peer_did = data.get("did", "")
                # Register peer if not already known
                known = next((p for p in identity.get_all_peers() if p.did == peer_did), None)
                if not known:
                    identity.register_peer(peer_did, peer_did[:12], "", "contact")
                else:
                    identity.set_peer_type(peer_did, "contact")
                await manager._send_handshake(peer_did)
                # Refresh peer list on UI
                peers = identity.get_all_peers()
                await ws.send_json({"type": "peer_update", "peers": [p.dict() for p in peers]})
                await ws.send_json({"type": "contact_added", "did": peer_did})

            elif cmd == "get_channels":
                channels_info = {
                    name: ch.get_metrics().dict()
                    for name, ch in manager.channels.items()
                }
                await ws.send_json({
                    "type": "channels",
                    "channels": channels_info
                })

    except WebSocketDisconnect:
        pass
    finally:
        ws_clients.discard(ws)
