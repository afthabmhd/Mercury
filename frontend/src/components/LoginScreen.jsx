import { useState } from "react"
import { Lock, User, Shield, Wifi } from "lucide-react"

export default function LoginScreen({ port, onLogin }) {
    const [isRegister, setIsRegister] = useState(false)
    const [alias, setAlias] = useState("")
    const [password, setPassword] = useState("")
    const [error, setError] = useState("")
    const [loading, setLoading] = useState(false)

    const handleSubmit = async (e) => {
        e.preventDefault()
        setError("")
        setLoading(true)
        try {
            const res = await fetch(`http://localhost:${port}${isRegister ? "/register" : "/login"}`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ alias, password }),
            })
            const data = await res.json()
            if (!res.ok) throw new Error(data.detail || "Authentication failed")
            onLogin(data, data.token)
        } catch (err) {
            setError(err.message)
        } finally {
            setLoading(false)
        }
    }

    return (
        <div style={{
            width: "100%", height: "100%", display: "flex", alignItems: "center", justifyContent: "center",
            background: "var(--bg-deep)", position: "relative", overflow: "hidden",
        }}>
            {/* Background orbs */}
            <div style={{ position: "absolute", width: 600, height: 600, borderRadius: "50%", background: "radial-gradient(circle, rgba(61,126,255,0.06) 0%, transparent 65%)", top: "10%", left: "20%", pointerEvents: "none" }} />
            <div style={{ position: "absolute", width: 500, height: 500, borderRadius: "50%", background: "radial-gradient(circle, rgba(0,201,167,0.05) 0%, transparent 65%)", bottom: "5%", right: "15%", pointerEvents: "none" }} />

            {/* Card */}
            <div style={{
                width: 380, position: "relative",
                background: "rgba(22,27,34,0.85)", backdropFilter: "blur(32px)",
                border: "1px solid rgba(255,255,255,0.07)",
                borderRadius: 22, padding: "36px 32px",
                boxShadow: "0 32px 80px rgba(0,0,0,0.5), 0 0 0 0.5px rgba(255,255,255,0.05) inset",
            }}>
                {/* Header */}
                <div style={{ textAlign: "center", marginBottom: 32 }}>
                    <div style={{
                        width: 56, height: 56, borderRadius: 16, margin: "0 auto 16px",
                        background: "linear-gradient(135deg, #3d7eff 0%, #00c9a7 100%)",
                        display: "flex", alignItems: "center", justifyContent: "center",
                        boxShadow: "0 8px 32px rgba(61,126,255,0.4), 0 0 0 6px rgba(61,126,255,0.08)",
                    }}>
                        <Shield size={26} color="#fff" />
                    </div>
                    <div style={{
                        fontSize: 24, fontWeight: 800, letterSpacing: "0.04em",
                        background: "linear-gradient(90deg, #3d7eff, #00c9a7)",
                        WebkitBackgroundClip: "text", WebkitTextFillColor: "transparent",
                        marginBottom: 6,
                    }}>MERCURY</div>
                    <div style={{ fontSize: 12, color: "var(--text-muted)", letterSpacing: "0.12em", textTransform: "uppercase" }}>
                        {isRegister ? "Create Identity" : "Access Network"}
                    </div>
                </div>

                {/* Node indicator */}
                <div style={{
                    display: "flex", alignItems: "center", gap: 8, justifyContent: "center",
                    background: "var(--bg-raised)", border: "1px solid rgba(255,255,255,0.06)",
                    borderRadius: 10, padding: "7px 14px", marginBottom: 24,
                }}>
                    <Wifi size={13} color="#00c9a7" />
                    <span style={{ fontSize: 12, color: "var(--text-secondary)", fontFamily: "monospace" }}>
                        Node ::{port}
                    </span>
                </div>

                <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: 16 }}>
                    <Field label="Alias" icon={<User size={15} />}>
                        <input
                            type="text" required value={alias}
                            onChange={e => setAlias(e.target.value)}
                            placeholder="Enter your alias"
                            style={inputStyle}
                            onFocus={e => Object.assign(e.target.style, inputFocusStyle)}
                            onBlur={e => Object.assign(e.target.style, inputBlurStyle)}
                        />
                    </Field>

                    <Field label="Password" icon={<Lock size={15} />}>
                        <input
                            type="password" required value={password}
                            onChange={e => setPassword(e.target.value)}
                            placeholder="••••••••"
                            style={inputStyle}
                            onFocus={e => Object.assign(e.target.style, inputFocusStyle)}
                            onBlur={e => Object.assign(e.target.style, inputBlurStyle)}
                        />
                    </Field>

                    {error && (
                        <div style={{
                            background: "rgba(248,81,73,0.08)", border: "1px solid rgba(248,81,73,0.25)",
                            borderRadius: 10, padding: "10px 14px",
                            fontSize: 13, color: "#f85149",
                        }}>
                            {error}
                        </div>
                    )}

                    <button
                        type="submit" disabled={loading}
                        style={{
                            padding: "13px", borderRadius: 12, border: "none",
                            background: loading ? "var(--bg-hover)" : "linear-gradient(135deg, #1a4fd8, #3d7eff)",
                            color: loading ? "var(--text-muted)" : "#fff",
                            fontWeight: 600, fontSize: 14, cursor: loading ? "default" : "pointer",
                            letterSpacing: "0.04em", transition: "all 0.2s",
                            boxShadow: loading ? "none" : "0 4px 24px rgba(61,126,255,0.4)",
                            display: "flex", alignItems: "center", justifyContent: "center", gap: 8,
                        }}
                        onMouseEnter={e => !loading && (e.currentTarget.style.boxShadow = "0 6px 32px rgba(61,126,255,0.55)")}
                        onMouseLeave={e => !loading && (e.currentTarget.style.boxShadow = "0 4px 24px rgba(61,126,255,0.4)")}
                    >
                        {loading && (
                            <svg width={16} height={16} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2.5}>
                                <path d="M12 2v4M12 18v4M4.93 4.93l2.83 2.83M16.24 16.24l2.83 2.83M2 12h4M18 12h4M4.93 19.07l2.83-2.83M16.24 7.76l2.83-2.83">
                                    <animateTransform attributeName="transform" type="rotate" values="0 12 12;360 12 12" dur="0.8s" repeatCount="indefinite" />
                                </path>
                            </svg>
                        )}
                        {loading ? "Authenticating…" : isRegister ? "Create Identity" : "Access Network"}
                    </button>
                </form>

                <button
                    onClick={() => { setIsRegister(!isRegister); setError("") }}
                    style={{
                        marginTop: 20, width: "100%", background: "none", border: "none",
                        fontSize: 13, color: "var(--text-muted)", cursor: "pointer",
                        transition: "color 0.2s",
                    }}
                    onMouseEnter={e => e.currentTarget.style.color = "#3d7eff"}
                    onMouseLeave={e => e.currentTarget.style.color = "var(--text-muted)"}
                >
                    {isRegister ? "Already registered? Login" : "New node? Create an identity"}
                </button>
            </div>
        </div>
    )
}

function Field({ label, icon, children }) {
    return (
        <div>
            <label style={{ display: "block", fontSize: 12, fontWeight: 500, color: "var(--text-secondary)", marginBottom: 7, letterSpacing: "0.04em" }}>
                {label}
            </label>
            <div style={{ position: "relative" }}>
                <div style={{ position: "absolute", left: 12, top: "50%", transform: "translateY(-50%)", color: "var(--text-muted)", pointerEvents: "none" }}>
                    {icon}
                </div>
                {children}
            </div>
        </div>
    )
}

const inputStyle = {
    width: "100%", paddingLeft: 38, paddingRight: 14, paddingTop: 11, paddingBottom: 11,
    background: "var(--bg-raised)", border: "1px solid rgba(255,255,255,0.07)",
    borderRadius: 11, fontSize: 14, color: "var(--text-primary)",
    outline: "none", fontFamily: "inherit", transition: "border-color 0.2s, box-shadow 0.2s",
    boxSizing: "border-box",
}

const inputFocusStyle = {
    borderColor: "rgba(61,126,255,0.5)",
    boxShadow: "0 0 0 3px rgba(61,126,255,0.12)",
}

const inputBlurStyle = {
    borderColor: "rgba(255,255,255,0.07)",
    boxShadow: "none",
}
