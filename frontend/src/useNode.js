import { useCallback, useEffect, useRef, useState } from 'react'
import { request, wsUrl } from './api'

/** Everything the interface knows about one node: session, peers, messages. */
export function useNode(port) {
    const key = `mercury.session.${port}`
    const [token, setToken] = useState(() => localStorage.getItem(key))
    const [user, setUser] = useState(null)
    const [connected, setConnected] = useState(false)
    const [peers, setPeers] = useState([])
    const [chats, setChats] = useState({}) // peer did -> messages, oldest first
    const [error, setError] = useState(null)
    const socket = useRef(null)
    const activePeer = useRef(null)

    const clear = useCallback(() => {
        localStorage.removeItem(key)
        setToken(null)
        setUser(null)
        setPeers([])
        setChats({})
        activePeer.current = null
    }, [key])

    const send = useCallback((cmd, fields = {}) => {
        if (socket.current?.readyState !== WebSocket.OPEN) return false
        socket.current.send(JSON.stringify({ cmd, ...fields }))
        return true
    }, [])

    const loadChat = useCallback(async (did) => {
        const res = await request(port, `/messages?peer=${encodeURIComponent(did)}`, { token })
        const history = await res.json()
        setChats(all => ({ ...all, [did]: history }))
    }, [port, token])

    useEffect(() => {
        if (!token) return
        let stopped = false
        let timer
        let attempt = 0

        const receive = (event) => {
            if (event.type === 'peers') setPeers(event.peers)
            if (event.type === 'error') setError({ text: event.message, at: Date.now() })
            if (event.type === 'contact_added') setError(null)
            if (event.type === 'message') {
                const m = event.message
                setChats(all => {
                    const chat = all[m.peer_did] ?? []
                    return chat.some(x => x.msg_id === m.msg_id) ? all : { ...all, [m.peer_did]: [...chat, m] }
                })
                if (!m.outgoing && m.peer_did === activePeer.current && document.hasFocus()) {
                    send('mark_read', { did: m.peer_did })
                }
            }
            if (event.type === 'status') {
                setChats(all => all[event.peer_did] ? {
                    ...all,
                    [event.peer_did]: all[event.peer_did].map(m => m.msg_id === event.msg_id
                        ? { ...m, status: event.status, degraded: event.degraded } : m),
                } : all)
            }
        }

        const connect = () => {
            const ws = new WebSocket(wsUrl(port, token))
            socket.current = ws
            ws.onmessage = e => {
                attempt = 0
                setConnected(true)
                receive(JSON.parse(e.data))
            }
            ws.onopen = () => activePeer.current && loadChat(activePeer.current).catch(() => {})
            ws.onclose = e => {
                setConnected(false)
                if (stopped) return
                if (e.code === 4401) return clear()
                timer = setTimeout(connect, Math.min(500 * 2 ** attempt++, 8000))
            }
        }

        const open = () => request(port, '/me', { token })
            .then(res => res.json())
            .then(me => { if (!stopped) { setUser(me); connect() } })
            .catch(e => {
                if (stopped) return
                if (e.status) clear()
                else timer = setTimeout(open, 2000) // node not up yet
            })
        open()

        return () => {
            stopped = true
            clearTimeout(timer)
            socket.current?.close()
        }
    }, [port, token, clear, loadChat, send])

    // A chat left open counts as read once the window is looked at again.
    useEffect(() => {
        const onFocus = () => activePeer.current && send('mark_read', { did: activePeer.current })
        window.addEventListener('focus', onFocus)
        return () => window.removeEventListener('focus', onFocus)
    }, [send])

    const signIn = useCallback(async (path, credentials) => {
        const { token: fresh, ...me } = await (await request(port, path, { method: 'POST', body: credentials })).json()
        localStorage.setItem(key, fresh)
        localStorage.setItem(`mercury.alias.${port}`, me.alias)
        setUser(me)
        setToken(fresh)
    }, [port, key])

    const signOut = useCallback(async () => {
        await request(port, '/logout', { token, method: 'POST' }).catch(() => {})
        clear()
    }, [port, token, clear])

    const openChat = useCallback((did) => {
        activePeer.current = did
        if (!did) return
        loadChat(did).catch(e => setError({ text: e.message, at: Date.now() }))
        send('mark_read', { did })
    }, [loadChat, send])

    return { port, token, user, connected, peers, chats, error, setError, send, signIn, signOut, openChat }
}
