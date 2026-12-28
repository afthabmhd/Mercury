<div align="center">

<img src="docs/logo.svg" width="80" alt="">

<h1>Mercury</h1>

<p>A simulated peer-to-peer messenger you can break while you use it.<br>Each message is encrypted, split in two and sent through two different relays.</p>

<p><a href="#getting-started"><b>Get started</b></a> &nbsp;·&nbsp; <a href="#what-it-does">What it does</a> &nbsp;·&nbsp; <a href="#more-detail">More detail</a></p>

<img src="docs/carousel.svg" width="100%" alt="Slideshow of two messengers side by side, the live network, a disconnected relay, identity creation and the QR code">

<sub>Full size: <a href="docs/screenshots/chat.webp">Chat</a> · <a href="docs/screenshots/network.webp">Network</a> · <a href="docs/screenshots/relay-down.webp">One relay down</a> · <a href="docs/screenshots/reroute.webp">Reroute</a> · <a href="docs/screenshots/identity.webp">Create an identity</a> · <a href="docs/screenshots/qr-code.webp">QR code</a> · <a href="docs/screenshots/add-contact.webp">Add a contact</a></sub>

</div>

<br>

> [!WARNING]
> **Experimental.** The network is four simulated nodes on one computer, and Mercury has not been security reviewed. Do not use it for anything private.

## What it does

<table>
<tr>
<td width="33%" valign="top"><h3>Identity without a server</h3>An identity is one Ed25519 key. Its <code>did:key</code> contains the public key, so there is no separate key exchange to tamper with.</td>
<td width="33%" valign="top"><h3>Two routes per message</h3>The ciphertext is split into two shares that leave on paths with no relay in common, when such paths exist.</td>
<td width="33%" valign="top"><h3>Delivery you can see</h3>Sending, waiting, delivered or failed, with retries. If one relay carries both shares, the message says so.</td>
</tr>
<tr>
<td valign="top"><h3>Live network view</h3>Packets, share routes, and the delay and loss on every link.</td>
<td valign="top"><h3>Fault controls</h3>Drop packets, add delay or disconnect any node, then watch messages find another way.</td>
<td valign="top"><h3>Locked storage</h3>Your password seals the private key with Argon2id, and message text is encrypted on disk. There is no password reset.</td>
</tr>
</table>

<br>

<img src="docs/banner.svg" width="100%" alt="Two shares of a message travel from you to a friend through different relays">

<br>

## Getting started

You need Python 3.11 or newer and a current Node.js LTS release. From the project folder:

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

## More detail

<details>
<summary><b>How a message travels</b></summary>
<br>

1. The text is padded to a multiple of 256 bytes and encrypted with PyNaCl `Box` (Curve25519, XSalsa20-Poly1305) using a random nonce.
2. Shamir's secret sharing over GF(2⁸) splits the ciphertext into two shares. Both are needed to rebuild it.
3. The shares leave on paths with no relay in common when such paths exist.
4. The receiver rebuilds, authenticates and decrypts the message, and returns signed receipts.
5. If receipts do not arrive, the message is split afresh and retried, avoiding relays that failed. If only one relay is left, it carries both shares. It still cannot decrypt them, and the interface says so.

</details>

<details>
<summary><b>How the code is organised</b></summary>
<br>

```
frontend/     React interface and Electron window
backend/      FastAPI app, one instance per node
core/         Encryption, secret sharing, identity storage, path selection
networking/   Message bus, fault simulation, delivery and retries
demo.py       Starts the bus (9999, control API 9998) and nodes (8000 to 8003)
```

Nodes form a diamond: Node 0 and Node 3 are users, and Nodes 1 and 2 are the relays between them.

</details>

<details>
<summary><b>Tests</b></summary>
<br>

```bash
pip install -r requirements-dev.txt
python -m pytest
```

The tests cover the cryptography, storage, delivery under faults, and the API's access rules.

</details>

<details>
<summary><b>Known bugs and improvements</b></summary>
<br>

- **Bug: a message can be marked "failed" when one relay silently drops everything.** It should be rerouted through the other relay, and usually is, but sometimes the retries run out first. Retry the message to send it again. `test_reroutes_when_one_relay_silently_drops_everything` fails now and then for this reason.
- **To improve:** make rerouting reliable when a relay loses packets without disconnecting.

</details>

<details>
<summary><b>Limitations</b></summary>
<br>

- **Metadata is visible.** The bus and relays see who is messaging whom, when, and roughly how much.
- **No forward secrecy.** Someone who obtains a private key can decrypt earlier ciphertext they recorded for it.
- **Splitting is an extra layer.** Confidentiality rests on the encryption. Two relays working together can rebuild the ciphertext, but not read it.
- **Trust the ID, not the name.** Names are chosen by their owners. Compare IDs in person or by QR code.
- **One computer only.** There is no internet peer discovery, NAT traversal, Bluetooth or Wi-Fi Direct, or sync between devices.

</details>

<br>

<div align="center"><sub>Built with Python, FastAPI, PyNaCl, SQLite, React, Vite and Electron</sub></div>
