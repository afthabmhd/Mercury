import { useCallback, useEffect, useRef, useState } from 'react'
import { httpUrl, request } from './api'

const PORT = 8000 // the node that serves the dashboard
const MAX_MESSAGES = 30

function applyToMessages(messages, e) {
    if (e.type === 'message_sent') {
        const entry = { id: e.msg_id, from: e.node_id, at: e.at, status: 'sending', shares: {} }
        return [entry, ...messages.filter(m => m.id !== e.msg_id)].slice(0, MAX_MESSAGES)
    }
    const update = (change) => messages.map(m => m.id === e.msg_id ? { ...m, ...change(m) } : m)
    switch (e.type) {
        case 'shard_sent':
            return update(m => ({
                shares: { ...m.shares, [e.shard_index]: { route: e.route, attempt: e.attempt } },
            }))
        case 'message_delivered': return update(() => ({ status: 'delivered', degraded: e.degraded }))
        case 'message_failed': return update(() => ({ status: 'failed' }))
        case 'message_queued': return update(() => ({ status: 'queued' }))
        case 'message_rejected': return update(() => ({ rejected: true }))
        default: return messages
    }
}

/** Live view of the simulated network. `onHop` is called for each packet hop. */
export function useNetwork(onHop) {
    const [graph, setGraph] = useState(null)
    const [messages, setMessages] = useState([])
    const [links, setLinks] = useState({}) // "a|b" -> recent latencies and counts
    const [online, setOnline] = useState(false)
    const token = useRef(null)
    const hop = useRef(onHop)
    hop.current = onHop

    useEffect(() => {
        let stopped = false
        let source
        let timer

        const refresh = async () => {
            const res = await request(PORT, '/admin/graph', { token: token.current })
            if (!stopped) setGraph(await res.json())
        }

        const start = async () => {
            try {
                token.current = (await (await request(PORT, '/admin/session', { method: 'POST' })).json()).token
                await refresh()
            } catch {
                if (!stopped) timer = setTimeout(start, 2000)
                return
            }
            if (stopped) return
            source = new EventSource(httpUrl(PORT, `/admin/stream?token=${encodeURIComponent(token.current)}`))
            source.onopen = () => {
                // The stream replays recent history, so start from a clean slate.
                setMessages([])
                setLinks({})
                setOnline(true)
            }
            source.onerror = () => {
                setOnline(false)
                source.close()
                if (!stopped) timer = setTimeout(start, 2000)
            }
            source.onmessage = ({ data }) => {
                const e = JSON.parse(data)
                if (e.type === 'topology_changed') return refresh().catch(() => {})
                if (e.type !== 'hop') return setMessages(m => applyToMessages(m, e))
                const id = [e.from, e.to].sort().join('|')
                setLinks(all => {
                    const old = all[id] ?? { latencies: [], carried: 0, dropped: 0 }
                    return {
                        ...all,
                        [id]: e.dropped ? { ...old, dropped: old.dropped + 1 } : {
                            ...old,
                            carried: old.carried + 1,
                            latencies: [...old.latencies, e.latency_ms].slice(-30),
                        },
                    }
                })
                if (Date.now() / 1000 - e.at < 3) hop.current?.(e)
            }
        }
        start()
        return () => { stopped = true; clearTimeout(timer); source?.close() }
    }, [])

    const setChaos = useCallback(async (nodeId, config) => {
        const res = await request(PORT, `/admin/chaos/${nodeId}`, { token: token.current, method: 'PUT', body: config })
        setGraph(await res.json())
    }, [])

    return { graph, messages, links, online, setChaos }
}
