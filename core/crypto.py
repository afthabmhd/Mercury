# core/crypto.py

import base64
from nacl.public import PrivateKey, PublicKey, Box
from nacl.encoding import Base64Encoder
from nacl.exceptions import CryptoError


class PeerNotReadyError(Exception):
    """Raised when encrypting to a peer whose public key is not yet known."""
    pass


class CryptoManager:
    def __init__(self, private_key_b64: str | None = None):
        if private_key_b64:
            raw = base64.b64decode(private_key_b64)
            self._private_key = PrivateKey(raw)
        else:
            self._private_key = PrivateKey.generate()

        self._peer_keys: dict[str, PublicKey] = {}
        # did -> nacl.public.PublicKey

    # ── Identity ─────────────────────────────────────────────────────────

    @property
    def public_key_b64(self) -> str:
        return base64.b64encode(bytes(self._private_key.public_key)).decode()

    @property
    def private_key_b64(self) -> str:
        return base64.b64encode(bytes(self._private_key)).decode()

    def local_private_key_bytes(self) -> bytes:
        return bytes(self._private_key)

    # ── Peer key registry ────────────────────────────────────────────────

    def store_peer_key(self, peer_did: str, public_key_b64: str):
        if not public_key_b64 or not public_key_b64.strip():
            return  # Skip empty keys
        raw = base64.b64decode(public_key_b64)
        self._peer_keys[peer_did] = PublicKey(raw)

    def has_peer_key(self, peer_did: str) -> bool:
        return peer_did in self._peer_keys

    def get_peer_key_b64(self, peer_did: str) -> str | None:
        key = self._peer_keys.get(peer_did)
        if key is None:
            return None
        return base64.b64encode(bytes(key)).decode()

    # ── Encryption / Decryption ──────────────────────────────────────────

    def encrypt(self, plaintext: str, recipient_did: str) -> str:
        """
        Encrypt plaintext for recipient. Returns base64 ciphertext.
        Raises PeerNotReadyError if recipient public key not in registry.
        """
        peer_key = self._peer_keys.get(recipient_did)
        if peer_key is None:
            print(f">>> ENCRYPT ERROR: requested recipient={recipient_did}")
            print(f">>> ENCRYPT ERROR: available keys={list(self._peer_keys.keys())}")
            raise PeerNotReadyError(
                f"No public key known for {recipient_did}. "
                f"Wait for handshake to complete."
            )
        box = Box(self._private_key, peer_key)
        encrypted = box.encrypt(plaintext.encode(), encoder=Base64Encoder)
        return encrypted.decode()

    def decrypt(self, ciphertext_b64: str, sender_did: str) -> str:
        """
        Decrypt ciphertext from sender. Returns plaintext string.
        Raises CryptoError if decryption fails (tampered or wrong key).
        """
        peer_key = self._peer_keys.get(sender_did)
        if peer_key is None:
            raise PeerNotReadyError(f"No public key for sender {sender_did}")
        box = Box(self._private_key, peer_key)
        raw = box.decrypt(ciphertext_b64.encode(), encoder=Base64Encoder)
        return raw.decode()
