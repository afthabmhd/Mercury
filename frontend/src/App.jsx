import { useState, useEffect } from "react"
import { useWebSocket } from "./hooks/useWebSocket"
import { useNotifications } from "./hooks/useNotifications"
import LoginScreen from "./components/LoginScreen"
import Sidebar from "./components/Sidebar"
import ChatWindow from "./components/ChatWindow"
import NotificationBanner from "./components/NotificationBanner"

export default function App({ port = 8000 }) {
    const storageKey = `mercury_token_${port}`
    const [token, setToken] = useState(localStorage.getItem(storageKey))
    const [localUser, setLocalUser] = useState(null)
    const [activePeer, setActivePeer] = useState(null)
    const [peers, setPeers] = useState([])
    const { notifications, notify } = useNotifications()

    useEffect(() => {
        if (token && !localUser) {
            fetch(`http://localhost:${port}/me?token=${token}`)
                .then(res => {
                    if (!res.ok) throw new Error("Session expired")
                    return res.json()
                })
                .then(data => setLocalUser(data))
                .catch(() => {
                    handleLogout()
                })
        }
    }, [token, port])

    const { status, messages, send, on, addMessage } = useWebSocket(port, token)

    useEffect(() => {
        on("peer_update", (data) => setPeers(data.peers || []))
        on("peer_ready", (data) => {
            notify("info", `${data.alias} is now ready to message`)
        })
        on("error", (data) => {
            if (data.code === "SEND_FAILED") notify("error", data.message)
            if (data.code === "PEER_NOT_READY") notify("warning", "Waiting for peer key exchange...")
        })
        on("message_delivered", () => { })
    }, [on, notify])

    useEffect(() => {
        if (token && status === "connected") {
            send("get_peers")
        }
    }, [token, status, send])

    const handleLogin = (userData, jwtToken) => {
        setToken(jwtToken)
        setLocalUser(userData)
        localStorage.setItem(storageKey, jwtToken)
    }

    const handleLogout = () => {
        setToken(null)
        setLocalUser(null)
        localStorage.removeItem(storageKey)
    }

    if (!token) {
        return <LoginScreen port={port} onLogin={handleLogin} />
    }

    if (!localUser) {
        return (
            <div style={{ display: "flex", height: "100vh", alignItems: "center", justifyContent: "center", background: "#111b21", color: "#e9edef" }}>
                Restoring session...
            </div>
        )
    }

    return (
        <div style={{
            display: "flex",
            height: "100vh",
            background: "#111b21",
            color: "#e9edef",
            fontFamily: "system-ui, sans-serif",
            position: "relative",
        }}>
            <NotificationBanner notifications={notifications} />
            <Sidebar
                peers={peers}
                activePeer={activePeer}
                onSelectPeer={setActivePeer}
                send={send}
                status={status}
                localUser={localUser}
                onLogout={handleLogout}
                port={port}
                token={token}
            />
            <ChatWindow
                activePeer={activePeer}
                messages={messages.filter(m =>
                    m.from_did === activePeer?.did || m.to_did === activePeer?.did || (m.from_did === localUser.did && m.to_did === activePeer?.did)
                )}
                localUser={localUser}
                send={send}
                addMessage={addMessage}
                status={status}
            />
        </div>
    )
}
