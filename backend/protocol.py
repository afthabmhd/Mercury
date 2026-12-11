# backend/protocol.py

from pydantic import BaseModel, Field
from typing import Literal, Optional
import time
import uuid


class Packet(BaseModel):
    v: str = "1.0"
    type: Literal["text", "hello", "handshake", "ack"]
    sender_id: str
    sender_alias: Optional[str] = None
    target_id: Optional[str] = None
    payload: str = ""
    timestamp: float = Field(default_factory=time.time)
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    ttl: int = 3
    hops: int = 0
    seen_by: list[str] = []


class ShardPacket(BaseModel):
    v: str = "1.0"
    msg_id: str
    shard_index: int
    total_shards: int
    k_threshold: int
    shard_data: str                    # Shamir share string
    remaining_path: list[dict] = []   # [{to_did, channel}, ...]
    jitter_ms: int = 0
    sender_did: str = ""
    recipient_did: str = ""
    created_at: float = Field(default_factory=time.time)


class AckPacket(BaseModel):
    v: str = "1.0"
    type: Literal["shard_ack"] = "shard_ack"
    msg_id: str
    shard_index: int
    total_shards: int
    ack_target_did: str               # DID of original sender
    received_by: str
    timestamp: float = Field(default_factory=time.time)
