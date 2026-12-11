import { useState, useRef, useEffect } from "react"
import { Send, Shield, Lock, Cpu, Zap } from "lucide-react"

export default function ChatWindow({ activePeer, messages, localUser, send, addMessage, status }) {
    const [inputText, setInputText] = useState("")
    const [sending, setSending] = useState(false)
    const scrollRef = useRef(null)

    useEffect(() => {
        if (scrollRef.current) {
            scrollRef.current.scrollTop = scrollRef.current.scrollHeight
        }
    }, [messages])

    const handleSend = (e) => {
        e.preventDefault()
        if (!inputText.trim() || !activePeer || status !== "connected") return
        const text = inputText.trim()

        send("send_message", { to: activePeer.did, msg: text })

        if (typeof addMessage === "function") {
            addMessage({
                msg_id: `local-${Date.now()}`,
                from_did: localUser?.did,
                to_did: activePeer.did,
                text,
                timestamp: Date.now() / 1000,
                status: "sending",
            })
        }
        setInputText("")
        setSending(true)
        setTimeout(() => setSending(false), 800)
    }

    const isPeerOnline = activePeer && (Date.now() / 1000 - activePeer.last_seen < 120)

    /* ── Empty state ── */
    if (!activePeer) {
        return (
            <div style={{
                flex: 1, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center",
                background: "var(--bg-base)",
                position: "relative", overflow: "hidden",
            }}>
                {/* Ambient glow circles */}
                <div style={{ position: "absolute", width: 500, height: 500, borderRadius: "50%", background: "radial-gradient(circle, rgba(61,126,255,0.05) 0%, transparent 70%)", top: "10%", left: "50%", transform: "translateX(-50%)", pointerEvents: "none" }} />
                <div style={{ position: "absolute", width: 400, height: 400, borderRadius: "50%", background: "radial-gradient(circle, rgba(0,201,167,0.04) 0%, transparent 70%)", bottom: "10%", left: "50%", transform: "translateX(-50%)", pointerEvents: "none" }} />

                <div style={{
                    width: 80, height: 80, borderRadius: 22,
                    background: "linear-gradient(135deg, rgba(61,126,255,0.15), rgba(0,201,167,0.1))",
                    border: "1px solid rgba(61,126,255,0.2)",
                    display: "flex", alignItems: "center", justifyContent: "center",
                    marginBottom: 24, boxShadow: "0 0 40px rgba(61,126,255,0.15)",
                }}>
                    <Shield size={32} color="#3d7eff" />
                </div>
                <div style={{ fontWeight: 600, fontSize: 18, color: "var(--text-primary)", marginBottom: 8 }}>
                    Mesh-Encrypted Messenger
                </div>
                <div style={{ fontSize: 13, color: "var(--text-secondary)", maxWidth: 280, textAlign: "center", lineHeight: 1.6 }}>
                    Select a peer from the sidebar to start an end-to-end encrypted session.
                </div>

                <div style={{ display: "flex", gap: 12, marginTop: 32 }}>
                    {[
                        { icon: <Shield size={14} />, label: "E2E Encrypted" },
                        { icon: <Cpu size={14} />, label: "Sharded Routing" },
                        { icon: <Zap size={14} />, label: "Zero Metadata" },
                    ].map(f => (
                        <div key={f.label} style={{
                            display: "flex", alignItems: "center", gap: 6,
                            background: "var(--bg-surface)", border: "1px solid rgba(255,255,255,0.06)",
                            borderRadius: 10, padding: "8px 12px",
                            fontSize: 12, color: "var(--text-secondary)",
                        }}>
                            <span style={{ color: "#3d7eff" }}>{f.icon}</span> {f.label}
                        </div>
                    ))}
                </div>
            </div>
        )
    }

    return (
        <div style={{
            flex: 1, display: "flex", flexDirection: "column", height: "100%",
            background: "var(--bg-base)",
            position: "relative",
        }}>
            {/* Subtle dot-grid pattern */}
            <div style={{
                position: "absolute", inset: 0, pointerEvents: "none", zIndex: 0,
                backgroundImage: "radial-gradient(circle, rgba(255,255,255,0.025) 1px, transparent 1px)",
                backgroundSize: "28px 28px",
            }} />

            {/* ── Header ── */}
            <div style={{
                height: 58, padding: "0 20px",
                display: "flex", alignItems: "center", justifyContent: "space-between",
                background: "rgba(13,17,23,0.85)", backdropFilter: "blur(24px)",
                borderBottom: "1px solid rgba(255,255,255,0.05)",
                flexShrink: 0, position: "relative", zIndex: 10,
            }}>
                <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
                    <div style={{ position: "relative" }}>
                        <div style={{
                            width: 36, height: 36, borderRadius: 10,
                            background: activePeer.peer_type === "relay"
                                ? "linear-gradient(135deg, #2a2a1a, #3d3200)"
                                : "linear-gradient(135deg, #1a2040, #2a3060)",
                            display: "flex", alignItems: "center", justifyContent: "center",
                            fontWeight: 700, fontSize: 16,
                            color: activePeer.peer_type === "relay" ? "#f0a500" : "#7b9eff",
                        }}>
                            {activePeer.alias.charAt(0).toUpperCase()}
                        </div>
                        <div style={{
                            position: "absolute", bottom: -1, right: -1, width: 10, height: 10,
                            borderRadius: "50%", border: "2px solid var(--bg-base)",
                            background: isPeerOnline ? "#00c9a7" : "#484f58",
                            boxShadow: isPeerOnline ? "0 0 8px rgba(0,201,167,0.7)" : "none",
                        }} />
                    </div>
                    <div>
                        <div style={{ fontWeight: 600, fontSize: 14, color: "var(--text-primary)", display: "flex", alignItems: "center", gap: 8 }}>
                            {activePeer.alias}
                            {activePeer.peer_type === "relay" && (
                                <span style={{
                                    fontSize: 9, fontWeight: 700, letterSpacing: "0.1em",
                                    background: "rgba(240,165,0,0.12)", border: "1px solid rgba(240,165,0,0.3)",
                                    color: "#f0a500", borderRadius: 5, padding: "1px 6px", fontFamily: "monospace"
                                }}>RELAY</span>
                            )}
                        </div>
                        <div style={{ fontSize: 11, color: "var(--text-muted)", fontFamily: "monospace", marginTop: 2 }}>
                            {activePeer.did.substring(0, 22)}…
                        </div>
                    </div>
                </div>

                <div style={{
                    display: "flex", alignItems: "center", gap: 6,
                    background: "rgba(0,201,167,0.07)", border: "1px solid rgba(0,201,167,0.2)",
                    borderRadius: 8, padding: "6px 10px",
                }}>
                    <Lock size={11} color="#00c9a7" />
                    <span style={{ fontSize: 11, color: "#00c9a7", fontWeight: 600, letterSpacing: "0.04em" }}>
                        E2E Encrypted
                    </span>
                </div>
            </div>

            {/* ── Messages ── */}
            <div
                ref={scrollRef}
                className="scrollbar-thin"
                style={{
                    flex: 1, overflowY: "auto", padding: "24px 20px",
                    display: "flex", flexDirection: "column", gap: 10,
                    position: "relative", zIndex: 1,
                }}
            >
                {messages.length === 0 ? (
                    <div style={{
                        margin: "auto", textAlign: "center",
                        display: "flex", flexDirection: "column", alignItems: "center", gap: 10
                    }}>
                        <div style={{
                            width: 50, height: 50, borderRadius: 14,
                            background: "var(--bg-surface)", border: "1px solid rgba(255,255,255,0.06)",
                            display: "flex", alignItems: "center", justifyContent: "center",
                        }}>
                            <Shield size={20} color="var(--text-muted)" />
                        </div>
                        <div style={{ color: "var(--text-secondary)", fontSize: 14, fontWeight: 500 }}>No messages yet</div>
                        <div style={{ color: "var(--text-muted)", fontSize: 12, maxWidth: 220, lineHeight: 1.6, textAlign: "center" }}>
                            Start an encrypted conversation with {activePeer.alias}.
                        </div>
                    </div>
                ) : (
                    messages.map((msg, idx) => {
                        const isMe = msg.from_did === localUser?.did || msg.sender_id === localUser?.did
                        const ts = new Date((msg.timestamp || Date.now() / 1000) * 1000)
                            .toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
                        return (
                            <div
                                key={msg.msg_id || idx}
                                className="msg-in"
                                style={{
                                    display: "flex", flexDirection: "column", alignSelf: isMe ? "flex-end" : "flex-start",
                                    maxWidth: "70%",
                                }}
                            >
                                <div style={{
                                    padding: "10px 14px",
                                    borderRadius: isMe ? "16px 16px 4px 16px" : "16px 16px 16px 4px",
                                    background: isMe
                                        ? "linear-gradient(135deg, #1a4fd8, #3d7eff)"
                                        : "var(--bg-raised)",
                                    border: isMe ? "1px solid rgba(61,126,255,0.3)" : "1px solid rgba(255,255,255,0.05)",
                                    boxShadow: isMe
                                        ? "0 4px 20px rgba(61,126,255,0.2)"
                                        : "0 2px 8px rgba(0,0,0,0.2)",
                                }}>
                                    <p style={{
                                        margin: 0, fontSize: 14, lineHeight: 1.55,
                                        color: isMe ? "#fff" : "var(--text-primary)",
                                        wordBreak: "break-word",
                                    }}>
                                        {msg.text}
                                    </p>

                                    <div style={{
                                        display: "flex", alignItems: "center", justifyContent: "flex-end",
                                        gap: 6, marginTop: 6,
                                        borderTop: isMe ? "1px solid rgba(255,255,255,0.1)" : "1px solid rgba(255,255,255,0.04)",
                                        paddingTop: 5,
                                    }}>
                                        {msg.via_shards && (
                                            <span style={{
                                                fontSize: 9, fontFamily: "monospace", fontWeight: 700,
                                                letterSpacing: "0.05em", color: isMe ? "rgba(255,255,255,0.7)" : "#f0a500",
                                                background: isMe ? "rgba(255,255,255,0.1)" : "rgba(240,165,0,0.1)",
                                                border: `1px solid ${isMe ? "rgba(255,255,255,0.15)" : "rgba(240,165,0,0.25)"}`,
                                                borderRadius: 4, padding: "1px 5px",
                                            }}>SHARDED</span>
                                        )}
                                        <span style={{ fontSize: 10, color: isMe ? "rgba(255,255,255,0.55)" : "var(--text-muted)" }}>
                                            {ts}
                                        </span>
                                    </div>
                                </div>
                            </div>
                        )
                    })
                )}
            </div>

            {/* ── Input ── */}
            <div style={{
                padding: "14px 16px",
                background: "rgba(13,17,23,0.9)", backdropFilter: "blur(24px)",
                borderTop: "1px solid rgba(255,255,255,0.05)",
                flexShrink: 0, position: "relative", zIndex: 10,
            }}>
                <form onSubmit={handleSend} style={{ display: "flex", gap: 10, alignItems: "center", maxWidth: 900, margin: "0 auto" }}>
                    <input
                        type="text"
                        value={inputText}
                        onChange={e => setInputText(e.target.value)}
                        placeholder={status !== "connected" ? "Connecting…" : `Message ${activePeer.alias}…`}
                        disabled={status !== "connected"}
                        autoFocus
                        style={{
                            flex: 1, background: "var(--bg-surface)",
                            border: "1px solid rgba(255,255,255,0.07)",
                            borderRadius: 12, padding: "12px 16px",
                            fontSize: 14, color: "var(--text-primary)",
                            outline: "none", transition: "border-color 0.2s, box-shadow 0.2s",
                            fontFamily: "inherit",
                        }}
                        onFocus={e => {
                            e.target.style.borderColor = "rgba(61,126,255,0.5)"
                            e.target.style.boxShadow = "0 0 0 3px rgba(61,126,255,0.12)"
                        }}
                        onBlur={e => {
                            e.target.style.borderColor = "rgba(255,255,255,0.07)"
                            e.target.style.boxShadow = "none"
                        }}
                    />
                    <button
                        type="submit"
                        disabled={!inputText.trim() || status !== "connected" || sending}
                        style={{
                            width: 46, height: 46, borderRadius: 12, flexShrink: 0,
                            background: (!inputText.trim() || sending) ? "var(--bg-surface)" : "linear-gradient(135deg, #1a4fd8, #3d7eff)",
                            border: "1px solid rgba(61,126,255,0.3)",
                            cursor: (!inputText.trim() || sending) ? "not-allowed" : "pointer",
                            display: "flex", alignItems: "center", justifyContent: "center",
                            color: (!inputText.trim() || sending) ? "var(--text-muted)" : "#fff",
                            transition: "all 0.2s",
                            transform: sending ? "scale(0.9)" : "scale(1)",
                            boxShadow: inputText.trim() ? "0 4px 16px rgba(61,126,255,0.35)" : "none",
                        }}
                    >
                        <Send size={17} />
                    </button>
                </form>
            </div>
        </div>
    )
}
