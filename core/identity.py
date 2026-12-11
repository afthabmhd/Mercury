"""Local accounts, contacts and message history for one node (SQLite)."""

import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from argon2.low_level import Type, hash_secret_raw
from nacl.exceptions import CryptoError
from nacl.secret import SecretBox

from core.crypto import CryptoManager, verify_key_from_did

ARGON2 = {"time_cost": 3, "memory_cost": 65536, "parallelism": 4}

SCHEMA = """
CREATE TABLE IF NOT EXISTS node_identity (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    seed BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS users (
    did TEXT PRIMARY KEY,
    alias TEXT UNIQUE NOT NULL COLLATE NOCASE,
    salt BLOB NOT NULL,
    sealed_seed BLOB NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS contacts (
    owner_did TEXT NOT NULL,
    did TEXT NOT NULL,
    alias TEXT NOT NULL,
    added_at REAL NOT NULL,
    PRIMARY KEY (owner_did, did)
);
CREATE TABLE IF NOT EXISTS messages (
    owner_did TEXT NOT NULL,
    msg_id TEXT NOT NULL,
    peer_did TEXT NOT NULL,
    outgoing INTEGER NOT NULL,
    body BLOB NOT NULL,
    status TEXT NOT NULL,
    degraded INTEGER NOT NULL DEFAULT 0,
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    PRIMARY KEY (owner_did, msg_id)
);
CREATE INDEX IF NOT EXISTS messages_by_peer ON messages (owner_did, peer_did, created_at);
"""


def _password_key(password: str, salt: bytes) -> bytes:
    return hash_secret_raw(password.encode(), salt, hash_len=32, type=Type.ID, **ARGON2)


class IdentityManager:
    """A node always has an identity. Until someone signs in it uses its own
    random one, so it can still relay. Signing in switches it to the user's."""

    def __init__(self, data_dir: str, label: str):
        Path(data_dir).mkdir(parents=True, exist_ok=True)
        self._db_path = Path(data_dir) / "mercury.db"
        self._label = label
        with self._db() as db:
            db.executescript(SCHEMA)
            row = db.execute("SELECT seed FROM node_identity").fetchone()
            seed = row["seed"] if row else secrets.token_bytes(32)
            if not row:
                db.execute("INSERT INTO node_identity VALUES (1, ?)", (seed,))
        self._node_crypto = CryptoManager(seed)
        self.crypto = self._node_crypto
        self.alias = label
        self.signed_in = False

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self._db_path)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    @property
    def did(self) -> str:
        return self.crypto.did

    # -- accounts ---------------------------------------------------------

    def create_user(self, alias: str, password: str) -> CryptoManager:
        crypto = CryptoManager()
        salt = secrets.token_bytes(16)
        sealed = bytes(SecretBox(_password_key(password, salt)).encrypt(crypto.seed))
        try:
            with self._db() as db:
                db.execute("INSERT INTO users VALUES (?,?,?,?,?)",
                           (crypto.did, alias, salt, sealed, time.time()))
        except sqlite3.IntegrityError:
            raise ValueError(f"“{alias}” is already registered on this node") from None
        return crypto

    def unlock_user(self, alias: str, password: str) -> tuple[CryptoManager, str]:
        with self._db() as db:
            row = db.execute("SELECT * FROM users WHERE alias = ?", (alias,)).fetchone()
        # Do the same work for unknown names so timing does not reveal them.
        salt = row["salt"] if row else bytes(16)
        key = _password_key(password, salt)
        try:
            if not row:
                raise CryptoError
            return CryptoManager(SecretBox(key).decrypt(row["sealed_seed"])), row["alias"]
        except CryptoError:
            raise ValueError("Wrong name or password") from None

    def activate(self, crypto: CryptoManager, alias: str) -> None:
        self.crypto, self.alias, self.signed_in = crypto, alias, True

    def sign_out(self) -> None:
        self.crypto, self.alias, self.signed_in = self._node_crypto, self._label, False

    # -- contacts ---------------------------------------------------------

    def add_contact(self, did: str, alias: str) -> None:
        verify_key_from_did(did)
        if did == self.did:
            raise ValueError("That is your own ID")
        with self._db() as db:
            db.execute(
                "INSERT INTO contacts VALUES (?,?,?,?) "
                "ON CONFLICT (owner_did, did) DO UPDATE SET alias = excluded.alias",
                (self.did, did, alias, time.time()))

    def remove_contact(self, did: str) -> None:
        with self._db() as db:
            db.execute("DELETE FROM contacts WHERE owner_did = ? AND did = ?", (self.did, did))

    def contacts(self) -> dict[str, str]:
        with self._db() as db:
            return {r["did"]: r["alias"] for r in db.execute(
                "SELECT did, alias FROM contacts WHERE owner_did = ?", (self.did,))}

    # -- messages ---------------------------------------------------------

    def _message(self, row: sqlite3.Row) -> dict:
        return {
            "msg_id": row["msg_id"], "peer_did": row["peer_did"],
            "outgoing": bool(row["outgoing"]), "text": self.crypto.open_local(row["body"]),
            "status": row["status"], "degraded": bool(row["degraded"]),
            "timestamp": row["created_at"],
        }

    def save_message(self, msg_id: str, peer_did: str, text: str, outgoing: bool,
                     status: str) -> dict | None:
        """Store a message. Returns None if it is already there."""
        with self._db() as db:
            cur = db.execute(
                "INSERT OR IGNORE INTO messages VALUES (?,?,?,?,?,?,0,?,?)",
                (self.did, msg_id, peer_did, outgoing, self.crypto.seal_local(text),
                 status, outgoing, time.time()))
        return self.get_message(msg_id) if cur.rowcount else None

    def get_message(self, msg_id: str) -> dict | None:
        with self._db() as db:
            row = db.execute("SELECT * FROM messages WHERE owner_did = ? AND msg_id = ?",
                             (self.did, msg_id)).fetchone()
        return self._message(row) if row else None

    def has_message(self, msg_id: str) -> bool:
        with self._db() as db:
            return db.execute("SELECT 1 FROM messages WHERE owner_did = ? AND msg_id = ?",
                              (self.did, msg_id)).fetchone() is not None

    def set_status(self, owner_did: str, msg_id: str, status: str, degraded: bool) -> None:
        with self._db() as db:
            db.execute("UPDATE messages SET status = ?, degraded = ? "
                       "WHERE owner_did = ? AND msg_id = ?", (status, degraded, owner_did, msg_id))

    def history(self, peer_did: str, limit: int = 500) -> list[dict]:
        with self._db() as db:
            rows = db.execute(
                "SELECT * FROM messages WHERE owner_did = ? AND peer_did = ? "
                "ORDER BY created_at DESC LIMIT ?", (self.did, peer_did, limit)).fetchall()
        return [self._message(r) for r in reversed(rows)]

    def unsent(self) -> list[dict]:
        with self._db() as db:
            rows = db.execute(
                "SELECT * FROM messages WHERE owner_did = ? AND outgoing = 1 "
                "AND status IN ('queued', 'sending') ORDER BY created_at", (self.did,)).fetchall()
        return [self._message(r) for r in rows]

    def mark_read(self, peer_did: str) -> None:
        with self._db() as db:
            db.execute("UPDATE messages SET is_read = 1 WHERE owner_did = ? AND peer_did = ?",
                       (self.did, peer_did))

    def conversations(self) -> dict[str, dict]:
        """Per peer: unread count and the latest message."""
        with self._db() as db:
            rows = db.execute(
                "SELECT m.*, (SELECT COUNT(*) FROM messages u WHERE u.owner_did = m.owner_did "
                "AND u.peer_did = m.peer_did AND u.is_read = 0) AS unread, MAX(m.created_at) "
                "FROM messages m WHERE m.owner_did = ? GROUP BY m.peer_did", (self.did,)).fetchall()
        return {r["peer_did"]: {"unread": r["unread"], "last": self._message(r)} for r in rows}
