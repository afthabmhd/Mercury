# core/identity.py

import sqlite3
import time
from pathlib import Path
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from pydantic import BaseModel
from typing import Literal

ph = PasswordHasher()


class PeerRecord(BaseModel):
    did: str
    alias: str
    public_key_b64: str
    peer_type: Literal["contact", "relay"] = "relay"
    added_at: float = 0.0
    last_seen: float = 0.0


class IdentityManager:
    def __init__(self, data_dir: str, crypto_manager):
        self._db_path = Path(data_dir) / "mercury.db"
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._crypto = crypto_manager
        self._did: str | None = None
        self._alias: str | None = None
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self._db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    did TEXT PRIMARY KEY,
                    alias TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    public_key_b64 TEXT NOT NULL,
                    private_key_b64 TEXT NOT NULL,
                    created_at REAL NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS peers (
                    did TEXT PRIMARY KEY,
                    alias TEXT NOT NULL,
                    public_key_b64 TEXT NOT NULL,
                    peer_type TEXT NOT NULL DEFAULT 'relay',
                    added_at REAL NOT NULL,
                    last_seen REAL NOT NULL
                )
            """)

    # ── DID generation ───────────────────────────────────────────────────

    def _pubkey_to_did(self, public_key_b64: str) -> str:
        """Derive a did:key from a base64 nacl public key."""
        import base64
        key_bytes = base64.b64decode(public_key_b64)
        # did:key uses multicodec prefix 0xed01 for ed25519
        # For nacl curve25519 keys, use raw base58btc encoding
        import hashlib
        key_b58 = _base58_encode(b'\xed\x01' + key_bytes)
        return f"did:key:z{key_b58}"

    # ── Registration / Login ─────────────────────────────────────────────

    def register(self, alias: str, password: str) -> dict:
        """
        Create a new user. Generates key pair, derives DID.
        Returns user info dict. Raises ValueError if alias taken.
        """
        pub_b64 = self._crypto.public_key_b64
        priv_b64 = self._crypto.private_key_b64
        did = self._pubkey_to_did(pub_b64)
        password_hash = ph.hash(password)

        with sqlite3.connect(self._db_path) as conn:
            try:
                conn.execute(
                    "INSERT INTO users VALUES (?,?,?,?,?,?)",
                    (did, alias, password_hash, pub_b64, priv_b64, time.time())
                )
            except sqlite3.IntegrityError:
                raise ValueError(f"Alias '{alias}' is already taken")

        self._did = did
        self._alias = alias
        return {"did": did, "alias": alias, "public_key_b64": pub_b64}

    def login(self, alias: str, password: str) -> dict:
        """
        Authenticate user. Loads their keys into CryptoManager.
        Returns user info dict. Raises ValueError on bad credentials.
        """
        with sqlite3.connect(self._db_path) as conn:
            row = conn.execute(
                "SELECT did, password_hash, public_key_b64, private_key_b64 "
                "FROM users WHERE alias = ?", (alias,)
            ).fetchone()

        if row is None:
            raise ValueError("User not found")

        did, password_hash, pub_b64, priv_b64 = row

        try:
            ph.verify(password_hash, password)
        except VerifyMismatchError:
            raise ValueError("Incorrect password")

        # Reload keys into CryptoManager
        from core.crypto import CryptoManager
        self._crypto.__init__(private_key_b64=priv_b64)
        self._did = did
        self._alias = alias
        
        # Restore peer keys into crypto registry
        for peer in self.get_all_peers():
            if peer.public_key_b64:
                self._crypto.store_peer_key(peer.did, peer.public_key_b64)
                
        return {"did": did, "alias": alias, "public_key_b64": pub_b64}

    def load_by_did(self, did: str) -> dict:
        """
        Restore user session using only DID (e.g., from valid JWT).
        Loads keys into CryptoManager.
        """
        with sqlite3.connect(self._db_path) as conn:
            row = conn.execute(
                "SELECT alias, public_key_b64, private_key_b64 "
                "FROM users WHERE did = ?", (did,)
            ).fetchone()

        if row is None:
            raise ValueError("User not found")

        alias, pub_b64, priv_b64 = row
        from core.crypto import CryptoManager
        self._crypto.__init__(private_key_b64=priv_b64)
        self._did = did
        self._alias = alias
        
        # Restore peer keys into crypto registry
        for peer in self.get_all_peers():
            if peer.public_key_b64:
                self._crypto.store_peer_key(peer.did, peer.public_key_b64)
                
        return {"did": did, "alias": alias, "public_key_b64": pub_b64}

    @property
    def did(self) -> str:
        if self._did is None:
            raise RuntimeError("Not logged in")
        return self._did

    @property
    def alias(self) -> str:
        return self._alias or "unknown"

    # ── Peer registry ────────────────────────────────────────────────────

    def register_peer(self, did: str, alias: str, public_key_b64: str,
                      peer_type: str = "relay"):
        with sqlite3.connect(self._db_path) as conn:
            if public_key_b64:
                conn.execute("""
                    INSERT INTO peers (did, alias, public_key_b64, peer_type, added_at, last_seen)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(did) DO UPDATE SET
                        alias=excluded.alias,
                        public_key_b64=excluded.public_key_b64,
                        last_seen=excluded.last_seen
                """, (did, alias, public_key_b64, peer_type, time.time(), time.time()))
            else:
                conn.execute("""
                    INSERT INTO peers (did, alias, public_key_b64, peer_type, added_at, last_seen)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(did) DO UPDATE SET
                        alias=excluded.alias,
                        last_seen=excluded.last_seen
                """, (did, alias, public_key_b64, peer_type, time.time(), time.time()))

        # Store their public key in CryptoManager
        self._crypto.store_peer_key(did, public_key_b64)

    def set_peer_type(self, did: str, peer_type: str):
        with sqlite3.connect(self._db_path) as conn:
            conn.execute(
                "UPDATE peers SET peer_type = ? WHERE did = ?",
                (peer_type, did)
            )

    def get_all_peers(self) -> list[PeerRecord]:
        with sqlite3.connect(self._db_path) as conn:
            rows = conn.execute(
                "SELECT did, alias, public_key_b64, peer_type, added_at, last_seen "
                "FROM peers ORDER BY peer_type, alias"
            ).fetchall()
        return [
            PeerRecord(did=r[0], alias=r[1], public_key_b64=r[2],
                       peer_type=r[3], added_at=r[4], last_seen=r[5])
            for r in rows
        ]

    def touch_peer(self, did: str):
        """Update last_seen timestamp for a peer."""
        with sqlite3.connect(self._db_path) as conn:
            conn.execute(
                "UPDATE peers SET last_seen = ? WHERE did = ?",
                (time.time(), did)
            )


def _base58_encode(data: bytes) -> str:
    """Simple base58btc encoding used for did:key generation."""
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    n = int.from_bytes(data, "big")
    result = ""
    while n > 0:
        n, remainder = divmod(n, 58)
        result = alphabet[remainder] + result
    for byte in data:
        if byte == 0:
            result = "1" + result
        else:
            break
    return result
