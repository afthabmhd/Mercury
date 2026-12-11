"""Turns a message into shares that travel separately, and back again."""

import base64
import time
import uuid

from nacl.exceptions import CryptoError

from core import shamir
from core.crypto import CryptoManager, InvalidDID

ASSEMBLY_TTL = 120.0
MAX_PENDING = 1000


def shred(crypto: CryptoManager, text: str, recipient_did: str, msg_id: str,
          k: int, n: int) -> list[dict]:
    """Encrypt for the recipient, then split the ciphertext into n shares."""
    shares = shamir.split(crypto.encrypt(text, recipient_did), k, n)
    split_id = uuid.uuid4().hex
    return [{
        "type": "shard",
        "msg_id": msg_id,
        "split_id": split_id,
        "shard_index": x - 1,
        "total_shards": n,
        "k_threshold": k,
        "data": base64.b64encode(data).decode(),
        "sender_did": crypto.did,
        "recipient_did": recipient_did,
    } for x, data in shares]


class ShardAssembler:
    """Collects shares until there are enough to rebuild the message.

    Every attempt at a message is split afresh, and shares of two different
    splits cannot be combined, so each split carries its own `split_id`.
    """

    def __init__(self):
        self._pending: dict[tuple, dict] = {}

    def clear(self) -> None:
        self._pending.clear()

    def add(self, crypto: CryptoManager, shard: dict) -> str | None:
        """Returns the plaintext once k shares have arrived, else None.

        Raises CryptoError if the rebuilt message fails authentication.
        """
        self._expire()
        k, n, index = shard["k_threshold"], shard["total_shards"], shard["shard_index"]
        if not (2 <= k <= n <= 255 and 0 <= index < n):
            raise CryptoError("malformed shard")
        key = (shard["sender_did"], shard["msg_id"], shard["split_id"], k, n)
        if key not in self._pending and len(self._pending) >= MAX_PENDING:
            self._pending.pop(next(iter(self._pending)))
        entry = self._pending.setdefault(key, {"at": time.monotonic(), "shares": {}})
        entry["shares"][index] = base64.b64decode(shard["data"])
        if len(entry["shares"]) < k:
            return None

        del self._pending[key]
        try:
            ciphertext = shamir.combine([(i + 1, d) for i, d in list(entry["shares"].items())[:k]])
            return crypto.decrypt(ciphertext, shard["sender_did"])
        except (InvalidDID, ValueError) as e:
            raise CryptoError(str(e)) from e

    def _expire(self) -> None:
        cutoff = time.monotonic() - ASSEMBLY_TTL
        for key in [k for k, e in self._pending.items() if e["at"] < cutoff]:
            del self._pending[key]
