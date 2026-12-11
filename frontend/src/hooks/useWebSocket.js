import { useState, useEffect, useRef, useCallback } from "react"

const BACKOFF_BASE = 1000
const BACKOFF_MAX = 30000
const BACKOFF_FACTOR = 2

export function useWebSocket(port, token) {
    const [status, setStatus] = useState("connecting")
    const [messages, setMessages] = useState([])
    const wsRef = useRef(null)
    const attemptsRef = useRef(0)
    const handlersRef = useRef({})

    const on = useCallback((type, handler) => {
        handlersRef.current[type] = handler
    }, [])

    const connect = useCallback(() => {
        if (!token) return
        const ws = new WebSocket(`ws://localhost:${port}/ws?token=${token}`)
        wsRef.current = ws

        ws.onopen = () => {
            setStatus("connected")
            attemptsRef.current = 0
        }

        ws.onmessage = (e) => {
            try {
                const data = JSON.parse(e.data)
                const handler = handlersRef.current[data.type]
                if (handler) handler(data)
                if (data.type === "message") {
                    setMessages(prev => [...prev, data])
                }
            } catch { }
        }

        ws.onclose = () => {
            setStatus("reconnecting")
            const delay = Math.min(
                BACKOFF_BASE * Math.pow(BACKOFF_FACTOR, attemptsRef.current),
                BACKOFF_MAX
            )
            attemptsRef.current++
            setTimeout(connect, delay)
        }

        ws.onerror = () => ws.close()

        return ws
    }, [port, token])

    useEffect(() => {
        const ws = connect()
        return () => {
            if (ws) {
                ws.onclose = null
                ws.close()
            }
        }
    }, [connect])

    const send = useCallback((cmd, payload = {}) => {
        if (wsRef.current?.readyState === WebSocket.OPEN) {
            wsRef.current.send(JSON.stringify({ cmd, ...payload }))
        }
    }, [])

    const addMessage = useCallback((msg) => {
        setMessages(prev => [...prev, msg])
    }, [])

    return { status, messages, send, on, addMessage }
}
