import { useState } from "react"
import { Users, Radio, UserPlus, QrCode, LogOut, X, ChevronRight, Wifi, WifiOff } from "lucide-react"

export default function Sidebar({ peers, activePeer, onSelectPeer, send, status, localUser, onLogout, port, token }) {
    const [showAddContact, setShowAddContact] = useState(false)
    const [showQR, setShowQR] = useState(false)
    const [newDid, setNewDid] = useState("")
    const [qrCode, setQrCode] = useState(null)

    const contacts = peers.filter(p => p.peer_type === "contact")
    const relays = peers.filter(p => p.peer_type === "relay")
    const isOnline = status === "connected"

    const handleAddContact = (e) => {
        e.preventDefault()
        if (newDid.trim()) {
            send("add_contact", { did: newDid.trim() })
            setNewDid("")
            setShowAddContact(false)
        }
    }

    const loadQR = async () => {
        try {
            const res = await fetch(`http://localhost:${port}/me/qr?token=${token}`)
            const data = await res.json()
            setQrCode(data.qr_b64)
            setShowQR(true)
        } catch { }
    }

    const formatTime = (ts) => {
        if (!ts) return ""
        const ms = Date.now() - ts * 1000
        if (ms < 10000) return "just now"
        if (ms < 60000) return `${Math.floor(ms / 1000)}s`
        if (ms < 3600000) return `${Math.floor(ms / 60000)}m`
        return new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
    }

    const initial = (name) => (name || "?").charAt(0).toUpperCase()

    return (
        <div style={{
            width: 280, flexShrink: 0, display: "flex", flexDirection: "column",
            background: "var(--bg-surface)",
            borderRight: "1px solid rgba(255,255,255,0.05)",
            height: "100%", position: "relative", zIndex: 10
        }}>
            {/* ── Profile Header ── */}
            <div style={{
                padding: "16px 16px 14px",
                background: "var(--bg-raised)",
                borderBottom: "1px solid rgba(255,255,255,0.05)",
                display: "flex", alignItems: "center", gap: 12,
            }}>
                {/* Avatar */}
                <div style={{ position: "relative" }}>
                    <div style={{
                        width: 40, height: 40, borderRadius: 12,
                        background: "linear-gradient(135deg, #3d7eff 0%, #7b61ff 100%)",
                        display: "flex", alignItems: "center", justifyContent: "center",
                        fontWeight: 700, fontSize: 18, color: "#fff",
                        boxShadow: "0 4px 12px rgba(61,126,255,0.35)",
                        flexShrink: 0,
                    }}>
                        {initial(localUser?.alias)}
                    </div>
                    <div style={{
                        position: "absolute", bottom: -1, right: -1, width: 11, height: 11,
                        borderRadius: "50%", border: "2px solid var(--bg-raised)",
                        background: isOnline ? "#00c9a7" : "#484f58",
                        boxShadow: isOnline ? "0 0 8px rgba(0,201,167,0.6)" : "none",
                        transition: "all 0.3s",
                    }} />
                </div>

                <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ fontWeight: 600, fontSize: 14, color: "var(--text-primary)", truncate: true }}>
                        {localUser?.alias || "Connecting…"}
                    </div>
                    <div style={{
                        fontSize: 11, color: isOnline ? "#00c9a7" : "var(--text-muted)",
                        display: "flex", alignItems: "center", gap: 4, marginTop: 2,
                        transition: "color 0.3s",
                    }}>
                        {isOnline ? <Wifi size={10} /> : <WifiOff size={10} />}
                        {status}
                    </div>
                </div>

                <div style={{ display: "flex", gap: 4 }}>
                    <IconBtn title="My QR Code" onClick={loadQR}><QrCode size={15} /></IconBtn>
                    <IconBtn title="Logout" danger onClick={onLogout}><LogOut size={15} /></IconBtn>
                </div>
            </div>

            {/* ── Add Contact ── */}
            <div style={{ padding: "10px 12px" }}>
                {!showAddContact ? (
                    <button
                        onClick={() => setShowAddContact(true)}
                        style={{
                            width: "100%", display: "flex", alignItems: "center", justifyContent: "center",
                            gap: 8, padding: "9px 12px",
                            background: "rgba(61,126,255,0.08)", border: "1px solid rgba(61,126,255,0.2)",
                            borderRadius: 10, cursor: "pointer",
                            color: "#3d7eff", fontSize: 13, fontWeight: 500,
                            transition: "all 0.18s",
                        }}
                        onMouseEnter={e => e.currentTarget.style.background = "rgba(61,126,255,0.15)"}
                        onMouseLeave={e => e.currentTarget.style.background = "rgba(61,126,255,0.08)"}
                    >
                        <UserPlus size={14} /> Add Contact
                    </button>
                ) : (
                    <form onSubmit={handleAddContact} style={{ display: "flex", gap: 6 }}>
                        <input
                            value={newDid} onChange={e => setNewDid(e.target.value)}
                            placeholder="did:key:…"
                            autoFocus
                            style={{
                                flex: 1, background: "var(--bg-raised)",
                                border: "1px solid var(--accent)", borderRadius: 9,
                                padding: "7px 10px", fontSize: 12, color: "var(--text-primary)",
                                outline: "none", fontFamily: "monospace",
                                boxShadow: "0 0 0 2px var(--accent-glow)",
                            }}
                        />
                        <button type="submit" style={{ ...btnStyle, background: "var(--accent)" }}>
                            <UserPlus size={14} />
                        </button>
                        <button type="button" onClick={() => setShowAddContact(false)}
                            style={{ ...btnStyle, background: "var(--bg-hover)" }}>
                            <X size={14} />
                        </button>
                    </form>
                )}
            </div>

            {/* ── Peer List ── */}
            <div style={{ flex: 1, overflowY: "auto", padding: "0 8px 12px" }} className="scrollbar-thin">
                {/* Contacts */}
                <SectionLabel icon={<Users size={12} />} label={`Direct (${contacts.length})`} />
                {contacts.length === 0
                    ? <EmptyState text="No contacts yet" />
                    : contacts.map(p => (
                        <PeerRow key={p.did} peer={p} isActive={activePeer?.did === p.did}
                            onClick={() => onSelectPeer(p)} time={formatTime(p.last_seen)} />
                    ))
                }

                {/* Relays */}
                <SectionLabel icon={<Radio size={12} />} label={`Mesh Nodes (${relays.length})`} />
                {relays.length === 0
                    ? <EmptyState text="No relay nodes discovered" />
                    : relays.map(p => (
                        <PeerRow key={p.did} peer={p} isActive={activePeer?.did === p.did}
                            onClick={() => onSelectPeer(p)} time={formatTime(p.last_seen)} isRelay />
                    ))
                }
            </div>

            {/* ── QR Modal ── */}
            {showQR && (
                <div style={{
                    position: "fixed", inset: 0, zIndex: 200,
                    background: "rgba(0,0,0,0.7)", backdropFilter: "blur(16px)",
                    display: "flex", alignItems: "center", justifyContent: "center",
                }}>
                    <div style={{
                        background: "var(--bg-surface)", borderRadius: 20,
                        border: "1px solid rgba(255,255,255,0.08)",
                        padding: 32, width: 320, position: "relative",
                        boxShadow: "0 40px 80px rgba(0,0,0,0.6)",
                    }}>
                        <button onClick={() => setShowQR(false)} style={{
                            position: "absolute", top: 14, right: 14,
                            background: "var(--bg-raised)", border: "none", borderRadius: 8,
                            width: 30, height: 30, cursor: "pointer",
                            color: "var(--text-secondary)", display: "flex", alignItems: "center", justifyContent: "center",
                        }}><X size={16} /></button>

                        <div style={{ textAlign: "center", marginBottom: 20 }}>
                            <div style={{
                                fontWeight: 700, fontSize: 16, color: "var(--text-primary)",
                                letterSpacing: "0.02em"
                            }}>Your Identity</div>
                            <div style={{ fontSize: 12, color: "var(--text-secondary)", marginTop: 4 }}>
                                Share this to let others add you
                            </div>
                        </div>

                        <div style={{
                            background: "#fff", borderRadius: 14,
                            padding: 16, display: "flex", alignItems: "center", justifyContent: "center", marginBottom: 16,
                            boxShadow: "0 0 0 4px rgba(255,255,255,0.05)",
                        }}>
                            {qrCode && <img src={`data:image/png;base64,${qrCode}`} alt="DID QR" style={{ width: 180, height: 180 }} />}
                        </div>

                        <div style={{
                            background: "var(--bg-raised)", borderRadius: 10,
                            padding: "10px 12px",
                            border: "1px solid rgba(255,255,255,0.05)",
                        }}>
                            <div style={{ fontSize: 10, color: "var(--text-muted)", marginBottom: 4, textTransform: "uppercase", letterSpacing: "0.08em" }}>DID</div>
                            <div style={{ fontSize: 11, fontFamily: "monospace", color: "var(--text-secondary)", wordBreak: "break-all", lineHeight: 1.5 }}>
                                {localUser?.did}
                            </div>
                        </div>
                    </div>
                </div>
            )}
        </div>
    )
}

/* ── Sub-components ── */

function SectionLabel({ icon, label }) {
    return (
        <div style={{
            display: "flex", alignItems: "center", gap: 6, padding: "14px 8px 6px",
            fontSize: 11, fontWeight: 600, color: "var(--text-muted)",
            textTransform: "uppercase", letterSpacing: "0.08em",
        }}>
            {icon}{label}
        </div>
    )
}

function EmptyState({ text }) {
    return (
        <div style={{ padding: "8px 12px", fontSize: 12, color: "var(--text-muted)", textAlign: "center", fontStyle: "italic" }}>
            {text}
        </div>
    )
}

function PeerRow({ peer, isActive, onClick, time, isRelay }) {
    const isOnline = Date.now() / 1000 - peer.last_seen < 120

    return (
        <button
            onClick={onClick}
            className="peer-row"
            style={{
                width: "100%", display: "flex", alignItems: "center", gap: 10,
                padding: "9px 10px", borderRadius: 10, cursor: "pointer",
                border: isActive ? "1px solid rgba(61,126,255,0.3)" : "1px solid transparent",
                background: isActive
                    ? "linear-gradient(120deg, rgba(61,126,255,0.12), rgba(123,97,255,0.07))"
                    : "transparent",
                textAlign: "left", marginBottom: 2,
                boxShadow: isActive ? "inset 0 1px 0 rgba(255,255,255,0.04)" : "none",
            }}
        >
            {/* Avatar */}
            <div style={{ position: "relative", flexShrink: 0 }}>
                <div style={{
                    width: 36, height: 36, borderRadius: 10,
                    background: isRelay
                        ? "linear-gradient(135deg, #2a2a1a, #3d3200)"
                        : "linear-gradient(135deg, #1a2040, #2a3060)",
                    display: "flex", alignItems: "center", justifyContent: "center",
                    fontWeight: 700, fontSize: 15, color: isRelay ? "#f0a500" : "#7b9eff",
                    border: `1px solid ${isRelay ? "rgba(240,165,0,0.2)" : "rgba(61,126,255,0.2)"}`,
                }}>
                    {peer.alias.charAt(0).toUpperCase()}
                </div>
                <div style={{
                    position: "absolute", bottom: -1, right: -1, width: 10, height: 10,
                    borderRadius: "50%", border: "2px solid var(--bg-surface)",
                    background: isOnline ? "#00c9a7" : "#484f58",
                    transition: "all 0.3s",
                }} />
            </div>

            {/* Info */}
            <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", marginBottom: 2 }}>
                    <span style={{
                        fontSize: 13, fontWeight: 500,
                        color: isActive ? "#7b9eff" : "var(--text-primary)",
                        overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap",
                        maxWidth: 130,
                    }}>{peer.alias}</span>
                    <span style={{ fontSize: 10, color: "var(--text-muted)", flexShrink: 0, marginLeft: 4 }}>{time}</span>
                </div>
                <div style={{ fontSize: 10, color: "var(--text-muted)", fontFamily: "monospace", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                    {peer.did.substring(0, 20)}…
                </div>
            </div>

            {isActive && <ChevronRight size={13} color="#3d7eff" style={{ flexShrink: 0 }} />}
        </button>
    )
}

function IconBtn({ onClick, title, danger, children }) {
    const [hover, setHover] = useState(false)
    return (
        <button
            title={title} onClick={onClick}
            onMouseEnter={() => setHover(true)} onMouseLeave={() => setHover(false)}
            style={{
                background: hover ? "var(--bg-hover)" : "transparent",
                border: "none", borderRadius: 8,
                width: 30, height: 30, cursor: "pointer",
                display: "flex", alignItems: "center", justifyContent: "center",
                color: hover ? (danger ? "#f85149" : "#3d7eff") : "var(--text-muted)",
                transition: "all 0.18s",
            }}
        >{children}</button>
    )
}

const btnStyle = {
    border: "none", borderRadius: 9, padding: "7px 10px",
    cursor: "pointer", color: "#fff", display: "flex", alignItems: "center",
}
