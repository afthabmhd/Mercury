# Mercury

A simulated peer-to-peer messenger. Each message is encrypted, split into two shares, and sent through two different relays, so neither relay normally holds the whole ciphertext. You can break the network while you use it and watch messages find another way.

![Two messengers with the live network between them](screenshots/side-by-side.png)

> **Experimental.** The network is a local message bus joining four simulated nodes on one computer. Mercury has not been security reviewed. Do not use it for anything private.

| Network and fault controls | Sign in |
|:---:|:---:|
| ![Network view with a relay disconnected](screenshots/network.png) | ![Creating an identity on two nodes](screenshots/sign-in.png) |

## Run it

You need Python 3.11 or newer and a current Node.js LTS release.

```bash
python -m venv .venv
.venv\Scripts\activate          # macOS and Linux: source .venv/bin/activate
pip install -r requirements.txt
cd frontend && npm ci && npm run build && cd ..
python demo.py
```

Open http://localhost:8000, create an identity on Node 0 and another on Node 3, then send a message. For a desktop window, run `npm run electron` in `frontend` while the demo is running.

Things to try:

- **Disconnect one relay**, then send. The message is delivered through the other one and marked "one relay".
- **Disconnect both relays**, then send. The message waits and goes out when one returns.
- **Sign out of one node** and message it from the other. It arrives after signing back in.
- **Raise packet loss or delay** on a relay and watch the retries.

## How a message travels

1. The text is padded to a multiple of 256 bytes and encrypted with PyNaCl `Box` (Curve25519, XSalsa20-Poly1305) using a random nonce.
2. Shamir's secret sharing over GF(2⁸) splits the ciphertext into two shares. Both are needed to rebuild it.
3. The shares leave on paths with no relay in common when such paths exist.
4. The receiver rebuilds, authenticates and decrypts the message, and returns signed receipts.
5. If receipts do not arrive, the message is split afresh and retried, avoiding relays that failed. If only one relay is left, it carries both shares. It still cannot decrypt them, and the interface says so.

## Features

- **Identity without a server.** An identity is one Ed25519 key. Its `did:key` contains the public key, and the encryption key is derived from it, so no separate key exchange can be tampered with.
- **Locked storage.** A key derived with Argon2id (time cost 3, 64 MB, parallelism 4) seals the private key. Message text is encrypted in SQLite. There is no password reset.
- **Contacts by ID or QR code.** Show, save, scan or upload a code.
- **Delivery status.** Sending, waiting, delivered or failed, with retry.
- **Live network view.** Packet animation, share routes, and delay and loss for every link.
- **Fault controls.** Packet loss, added delay and disconnection for each node.

## Structure

```
frontend/     React interface and Electron window
backend/      FastAPI app, one instance per node
core/         Encryption, secret sharing, identity storage, path selection
networking/   Message bus, fault simulation, delivery and retries
demo.py       Starts the bus (9999, control API 9998) and nodes (8000 to 8003)
```

Nodes form a diamond: Node 0 and Node 3 are users, and Nodes 1 and 2 are the relays between them.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

The tests cover the cryptography, storage, delivery under faults, and the API's access rules.

## Limitations

- **Metadata is visible.** The bus and relays see who is messaging whom, when, and roughly how much.
- **No forward secrecy.** Someone who obtains a private key can decrypt earlier ciphertext they recorded for it.
- **Splitting is an extra layer.** Confidentiality rests on the encryption. Two relays working together can rebuild the ciphertext, but not read it.
- **Trust the ID, not the name.** Names are chosen by their owners. Compare IDs in person or by QR code.
- **One computer only.** There is no internet peer discovery, NAT traversal, Bluetooth or Wi-Fi Direct, or sync between devices.

## Stack

Python, FastAPI, WebSockets, PyNaCl, Argon2, NetworkX, SQLite, React, Vite, Electron.
