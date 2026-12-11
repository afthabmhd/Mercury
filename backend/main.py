"""HTTP and WebSocket API for one node.

    CONFIG_PATH=node_0.toml uvicorn --factory backend.main:create_app --port 8000
"""

import asyncio
import io
import logging
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import aiohttp
import jwt
import qrcode
from fastapi import Depends, FastAPI, Header, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.config import NodeConfig, cluster_secret, load_config
from core.identity import IdentityManager
from networking.manager import ConnectionManager
from networking.virtual_bus import VirtualBusChannel

logging.basicConfig(level=logging.INFO)

SESSION_SECONDS = 24 * 3600
LOCAL_ORIGIN = r"http://(localhost|127\.0\.0\.1)(:\d+)?"
FRONTEND = Path(__file__).parent.parent / "frontend" / "dist"


class Credentials(BaseModel):
    alias: str = Field(min_length=1, max_length=32, pattern=r"^\S(.*\S)?$")
    password: str = Field(min_length=8, max_length=128)


class Chaos(BaseModel):
    drop_rate: float = Field(0.0, ge=0.0, le=1.0)
    extra_latency_ms: int = Field(0, ge=0, le=5000)
    disconnected: bool = False


def create_app(config: NodeConfig | None = None) -> FastAPI:
    config = config or load_config()
    identity = IdentityManager(config.data_dir, config.label)
    sockets: set[WebSocket] = set()
    secret = config.jwt_secret
    auth_lock = asyncio.Lock()

    async def notify_ui(event: dict) -> None:
        for ws in list(sockets):
            try:
                await ws.send_json(event)
            except (RuntimeError, WebSocketDisconnect):
                sockets.discard(ws)

    manager = ConnectionManager(
        config.id, config.label, config.role, identity,
        VirtualBusChannel(config.id, config.bus_host, config.bus_port), notify_ui)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        manager.start()
        yield
        await manager.close()

    app = FastAPI(title=f"Mercury {config.label}", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origin_regex=LOCAL_ORIGIN,
                       allow_methods=["*"], allow_headers=["*"])
    # Stops a web page from reaching this API by pointing its own domain here.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    # -- sessions ---------------------------------------------------------

    def issue(subject: str, scope: str) -> str:
        return jwt.encode({"sub": subject, "scope": scope, "exp": time.time() + SESSION_SECONDS},
                          secret, algorithm="HS256")

    def check(token: str, scope: str) -> None:
        try:
            claims = jwt.decode(token, secret, algorithms=["HS256"])
        except jwt.PyJWTError:
            raise HTTPException(401, "Your session has expired") from None
        if claims.get("scope") != scope:
            raise HTTPException(403, "This token cannot be used here")
        if scope == "user" and not (identity.signed_in and claims["sub"] == identity.did):
            raise HTTPException(401, "Please sign in again")

    def bearer(authorization: Annotated[str, Header()] = "") -> str:
        return authorization.removeprefix("Bearer ")

    def require_user(token: Annotated[str, Depends(bearer)]) -> None:
        check(token, "user")

    def require_operator(token: Annotated[str, Depends(bearer)]) -> None:
        check(token, "operator")

    async def disconnect_clients() -> None:
        for ws in list(sockets):
            sockets.discard(ws)
            try:
                await ws.close(code=4401)
            except RuntimeError:
                pass

    def profile() -> dict:
        return {"did": identity.did, "alias": identity.alias}

    async def sign_in(crypto, alias: str) -> dict:
        if not (identity.signed_in and crypto.did == identity.did):
            await disconnect_clients()
            identity.activate(crypto, alias)
            await manager.identity_changed()
        return {"token": issue(identity.did, "user"), **profile()}

    @app.post("/register", status_code=201)
    async def register(body: Credentials):
        async with auth_lock:
            try:
                crypto = await asyncio.to_thread(identity.create_user, body.alias, body.password)
            except ValueError as e:
                raise HTTPException(409, str(e)) from None
            return await sign_in(crypto, body.alias)

    @app.post("/login")
    async def login(body: Credentials):
        async with auth_lock:
            try:
                crypto, alias = await asyncio.to_thread(
                    identity.unlock_user, body.alias, body.password)
            except ValueError as e:
                raise HTTPException(401, str(e)) from None
            return await sign_in(crypto, alias)

    @app.post("/logout", status_code=204, dependencies=[Depends(require_user)])
    async def logout():
        async with auth_lock:
            identity.sign_out()
            await disconnect_clients()
            await manager.identity_changed()

    @app.get("/me", dependencies=[Depends(require_user)])
    async def me():
        return profile()

    @app.get("/me/qr", dependencies=[Depends(require_user)])
    async def my_qr():
        buffer = io.BytesIO()
        qrcode.make(identity.did).save(buffer, format="PNG")
        return Response(buffer.getvalue(), media_type="image/png")

    @app.get("/messages", dependencies=[Depends(require_user)])
    async def messages(peer: str):
        return identity.history(peer)

    @app.get("/status")
    async def status():
        return {"node_id": config.id, "label": config.label, "signed_in": identity.signed_in,
                "nodes_visible": len(manager.peers)}

    # -- live updates -----------------------------------------------------

    @app.websocket("/ws")
    async def websocket(ws: WebSocket, token: str = Query("")):
        await ws.accept()
        origin = ws.headers.get("origin")
        try:
            if origin and not re.fullmatch(LOCAL_ORIGIN, origin):
                raise HTTPException(403)
            check(token, "user")
        except HTTPException:
            await ws.close(code=4401)
            return

        sockets.add(ws)
        try:
            await ws.send_json({"type": "peers", "peers": manager.peer_list()})
            while True:
                command = await ws.receive_json()
                if ws not in sockets:
                    return
                try:
                    await handle(ws, command)
                except (ValueError, KeyError, TypeError, AttributeError) as e:
                    text = str(e) if isinstance(e, ValueError) else "Malformed request"
                    await ws.send_json({"type": "error", "message": text})
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            sockets.discard(ws)

    async def handle(ws: WebSocket, command: dict) -> None:
        kind = command["cmd"]
        if kind == "send_message":
            message = await manager.send_message(str(command["text"]), command["to"])
            await notify_ui({"type": "message", "message": message})
        elif kind == "retry":
            await manager.retry(command["msg_id"])
        elif kind == "mark_read":
            identity.mark_read(command["did"])
        elif kind == "add_contact":
            did = str(command["did"]).strip()
            known = manager.peers.get(did)
            alias = str(command.get("alias") or "").strip()[:32]
            identity.add_contact(did, alias or (known["alias"] if known else did[:20] + "…"))
            await ws.send_json({"type": "contact_added", "did": did})
        elif kind == "remove_contact":
            identity.remove_contact(command["did"])
        else:
            raise ValueError("Unknown command")
        if kind != "retry":
            await manager.push_peers()

    # -- network dashboard ------------------------------------------------

    if config.dashboard:
        bus_url = f"http://{config.bus_host}:{config.bus_api_port}"
        headers = {"X-Cluster-Secret": cluster_secret()}

        async def bus(method: str, path: str, body: dict | None = None) -> dict:
            try:
                async with aiohttp.ClientSession(headers=headers) as http:
                    async with http.request(method, bus_url + path, json=body) as r:
                        if r.status != 200:
                            raise HTTPException(502, "The network bus refused the request")
                        return await r.json()
            except aiohttp.ClientError:
                raise HTTPException(503, "The network bus is not running") from None

        @app.post("/admin/session")
        async def operator_session():
            """The dashboard controls a local simulation and shows no message
            content, so being on this machine is the only requirement."""
            return {"token": issue("operator", "operator")}

        @app.get("/admin/graph", dependencies=[Depends(require_operator)])
        async def graph():
            return await bus("GET", "/graph")

        @app.put("/admin/chaos/{node_id}", dependencies=[Depends(require_operator)])
        async def chaos(node_id: str, body: Chaos):
            if not re.fullmatch(r"\w+", node_id):
                raise HTTPException(404, "No such node")
            return await bus("PUT", f"/chaos/{node_id}", body.model_dump())

        @app.get("/admin/stream")
        async def stream(token: str = Query("")):
            check(token, "operator")

            async def relay():
                timeout = aiohttp.ClientTimeout(total=None, sock_connect=5)
                try:
                    async with aiohttp.ClientSession(headers=headers, timeout=timeout) as http:
                        async with http.get(bus_url + "/events") as r:
                            async for chunk in r.content.iter_any():
                                yield chunk
                except aiohttp.ClientError:
                    return  # the browser's EventSource reconnects by itself

            return StreamingResponse(relay(), media_type="text/event-stream",
                                     headers={"Cache-Control": "no-cache"})

    if FRONTEND.is_dir():
        app.mount("/", StaticFiles(directory=FRONTEND, html=True))
    return app
