import { useState, useEffect } from "react"
import App from "../App"
import AdminDashboard from "./AdminDashboard"
import { LayoutGrid, MessageSquare, Radio, Shield } from "lucide-react"

const TABS = [
    { id: "admin", label: "Network", port: 8000, type: "admin", icon: LayoutGrid },
    { id: "node0", label: "Alice", port: 8000, type: "app", icon: MessageSquare },
    { id: "node1", label: "Relay 1", port: 8001, type: "app", icon: Radio },
    { id: "node2", label: "Relay 2", port: 8002, type: "app", icon: Radio },
    { id: "node3", label: "Bob", port: 8003, type: "app", icon: MessageSquare },
]

export default function DesktopShell() {
    const [activeTab, setActiveTab] = useState(TABS[0].id)
    const [adminToken, setAdminToken] = useState(localStorage.getItem("mercury_token_8000"))

    useEffect(() => {
        const interval = setInterval(() => {
            const t = localStorage.getItem("mercury_token_8000")
            if (t && t !== adminToken) setAdminToken(t)
        }, 1000)
        return () => clearInterval(interval)
    }, [adminToken])

    return (
        <div style={{
            display: "flex", flexDirection: "column", height: "100vh",
            background: "var(--bg-deep)",
            fontFamily: "'Inter', system-ui, sans-serif"
        }}>
            {/* ─── Tab Bar ─────────────────────────────────────────── */}
            <div style={{
                display: "flex",
                alignItems: "center",
                background: "rgba(13,17,23,0.9)",
                backdropFilter: "blur(24px)",
                WebkitBackdropFilter: "blur(24px)",
                borderBottom: "1px solid rgba(255,255,255,0.06)",
                padding: "0 8px",
                gap: "2px",
                height: "46px",
                flexShrink: 0,
                WebkitAppRegion: "drag",
                position: "relative",
                zIndex: 100,
            }}>
                {/* Logo / App name */}
                <div style={{
                    display: "flex", alignItems: "center", gap: "8px",
                    padding: "0 16px 0 8px", marginRight: "8px",
                    borderRight: "1px solid rgba(255,255,255,0.07)",
                    WebkitAppRegion: "no-drag",
                }}>
                    <div style={{
                        width: 26, height: 26, borderRadius: 8,
                        background: "linear-gradient(135deg, #3d7eff, #00c9a7)",
                        display: "flex", alignItems: "center", justifyContent: "center",
                        boxShadow: "0 0 16px rgba(61,126,255,0.4)",
                    }}>
                        <Shield size={14} color="white" />
                    </div>
                    <span style={{
                        fontWeight: 700, fontSize: 13, letterSpacing: "0.04em",
                        background: "linear-gradient(90deg, #3d7eff, #00c9a7)",
                        WebkitBackgroundClip: "text", WebkitTextFillColor: "transparent",
                    }}>MERCURY</span>
                </div>

                {/* Tabs */}
                {TABS.map(tab => {
                    const Icon = tab.icon
                    const isActive = activeTab === tab.id
                    const isRelay = tab.id.startsWith("node1") || tab.id.startsWith("node2")
                    return (
                        <div
                            key={tab.id}
                            onClick={() => setActiveTab(tab.id)}
                            style={{
                                position: "relative",
                                display: "flex", alignItems: "center", gap: "6px",
                                padding: "0 14px",
                                height: "100%",
                                cursor: "pointer",
                                fontSize: 13,
                                fontWeight: isActive ? 500 : 400,
                                color: isActive ? "#e6edf3" : "#6e7681",
                                transition: "color 0.15s ease",
                                WebkitAppRegion: "no-drag",
                                userSelect: "none",
                            }}
                        >
                            <Icon size={13} color={isActive ? (isRelay ? "#f0a500" : "#3d7eff") : "#6e7681"} />
                            {tab.label}
                            {isActive && (
                                <div style={{
                                    position: "absolute", bottom: 0, left: 10, right: 10, height: 2,
                                    borderRadius: "2px 2px 0 0",
                                    background: isRelay
                                        ? "linear-gradient(90deg, #f0a500, #ffcc55)"
                                        : tab.id === "admin"
                                            ? "linear-gradient(90deg, #3d7eff, #00c9a7)"
                                            : "linear-gradient(90deg, #3d7eff, #7b61ff)",
                                    boxShadow: isRelay ? "0 0 8px #f0a50066" : "0 0 8px rgba(61,126,255,0.5)",
                                }} />
                            )}
                        </div>
                    )
                })}
            </div>

            {/* ─── Tab Content ─────────────────────────────────────── */}
            <div style={{ flex: 1, position: "relative", overflow: "hidden" }}>
                {TABS.map(tab => {
                    const isActive = activeTab === tab.id
                    return (
                        <div
                            key={tab.id}
                            style={{
                                display: isActive ? "flex" : "none",
                                width: "100%", height: "100%",
                                position: "absolute", top: 0, left: 0,
                                flexDirection: "column",
                            }}
                        >
                            {tab.type === "admin" ? (
                                <AdminDashboard token={adminToken || "system_aggregator"} />
                            ) : (
                                <App port={tab.port} />
                            )}
                        </div>
                    )
                })}
            </div>
        </div>
    )
}
