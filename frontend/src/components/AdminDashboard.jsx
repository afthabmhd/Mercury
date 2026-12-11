import { useState, useEffect, useReducer, useRef } from "react"
import ForceGraph2D from "react-force-graph-2d"
import { LineChart, Line, Tooltip, ResponsiveContainer } from "recharts"

const ADMIN_PORT = 8000  // Always Node 0

function metricsReducer(state, action) {
    if (action.type !== "metrics_update") return state
    const key = `${action.payload.edge.from}→${action.payload.edge.to}`
    const existing = state[key] || []
    const updated = [...existing, action.payload.metrics].slice(-30)
    return { ...state, [key]: updated }
}

function shardReducer(state, action) {
    switch (action.type) {
        case "shard_sent": {
            const { msg_id, total_shards } = action.payload
            return {
                ...state,
                [msg_id]: {
                    msg_id,
                    shards: Array(total_shards).fill("pending"),
                    assembled: false,
                }
            }
        }
        case "shard_received": {
            const { msg_id, shard_index } = action.payload
            if (!state[msg_id]) return state
            const shards = [...state[msg_id].shards]
            shards[shard_index] = "delivered"
            return { ...state, [msg_id]: { ...state[msg_id], shards } }
        }
        case "message_assembled": {
            const { msg_id } = action.payload
            if (!state[msg_id]) return state
            return { ...state, [msg_id]: { ...state[msg_id], assembled: true } }
        }
        case "assembly_failed": {
            const { msg_id } = action.payload
            if (!state[msg_id]) return state
            return { ...state, [msg_id]: { ...state[msg_id], failed: true } }
        }
        default: return state
    }
}

export default function AdminDashboard({ token }) {
    const [graphData, setGraphData] = useState({ nodes: [], links: [] })
    const [metricsState, dispatchMetrics] = useReducer(metricsReducer, {})
    const [shardState, dispatchShards] = useReducer(shardReducer, {})
    const [animatingShards, setAnimatingShards] = useState([])
    const [chaosConfigs, setChaosConfigs] = useState({})
    const [graphSize, setGraphSize] = useState({ width: 600, height: 500 })
    const graphContainerRef = useRef(null)

    // Measure graph container
    useEffect(() => {
        const el = graphContainerRef.current
        if (!el) return
        const ro = new ResizeObserver(entries => {
            for (const entry of entries) {
                const { width, height } = entry.contentRect
                setGraphSize({ width: Math.floor(width), height: Math.floor(height) })
            }
        })
        ro.observe(el)
        // Set initial size
        setGraphSize({ width: Math.floor(el.clientWidth), height: Math.floor(el.clientHeight) })
        return () => ro.disconnect()
    }, [])

    // SSE connection to aggregated admin stream
    useEffect(() => {
        const es = new EventSource(
            `http://localhost:${ADMIN_PORT}/admin/stream?token=${token}`
        )
        es.onmessage = (e) => {
            try {
                const event = JSON.parse(e.data)
                handleAdminEvent(event)
            } catch { }
        }
        return () => es.close()
    }, [token])

    // Poll from the bus HTTP server (port 9998) — authoritative source of truth
    useEffect(() => {
        const fetchGraph = () => {
            fetch(`http://localhost:9998/graph`)
                .then(r => r.json())
                .then(data => {
                    const newData = {
                        nodes: data.nodes.map(n => ({
                            id: n.id,
                            label: n.label,
                            type: n.type,
                            color: n.color || (
                                n.type === "contact" ? "#5B8DEF"
                                    : n.type === "relay" ? "#F0A500"
                                        : "#25D366"
                            ),
                        })),
                        links: data.edges.map(e => ({
                            source: e.source,
                            target: e.target,
                            channel: e.channel,
                            color: "#F0A500",
                        })),
                    }

                    setGraphData(prev => {
                        if (JSON.stringify(prev) === JSON.stringify(newData)) {
                            return prev;
                        }
                        return newData;
                    })
                })
                .catch(() => { })
        }

        fetchGraph()
        const interval = setInterval(fetchGraph, 2000)
        return () => clearInterval(interval)
    }, [])

    const handleAdminEvent = (event) => {
        dispatchMetrics({ type: event.type, payload: event })
        dispatchShards({ type: event.type, payload: event })

        if (event.type === "peer_discovered") {
            setGraphData(prev => {
                const exists = prev.nodes.find(n => n.id === event.peer_did)
                if (exists) return prev
                return {
                    nodes: [...prev.nodes, {
                        id: event.peer_did,
                        label: event.peer_alias || event.peer_did.slice(0, 12),
                        type: "relay",
                        color: "#888780",
                    }],
                    links: prev.links,
                }
            })
        }

        if (event.type === "shard_sent") {
            // Animate moving dots along paths
            event.paths?.forEach((path, shardIndex) => {
                setAnimatingShards(prev => [...prev, {
                    id: `${event.msg_id}-${shardIndex}`,
                    msg_id: event.msg_id,
                    shard_index: shardIndex,
                    path,
                    progress: 0,
                    color: shardIndex === 0 ? "#7F77DD" : "#D85A30",
                }])
            })
        }
    }

    const handleSetChaos = async (nodeId, config) => {
        await fetch(`http://localhost:${ADMIN_PORT}/admin/chaos?token=${token}`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ node_id: nodeId, ...config }),
        })
        setChaosConfigs(prev => ({ ...prev, [nodeId]: config }))
    }

    const handleClearChaos = async (nodeId) => {
        await fetch(
            `http://localhost:${ADMIN_PORT}/admin/chaos/${nodeId}?token=${token}`,
            { method: "DELETE" }
        )
        setChaosConfigs(prev => {
            const next = { ...prev }
            delete next[nodeId]
            return next
        })
    }

    return (
        <div style={{ display: "flex", height: "100vh", background: "#111b21" }}>

            {/* Left panel: topology graph */}
            <div ref={graphContainerRef} style={{ flex: "0 0 60%", borderRight: "1px solid #374045", display: "flex", flexDirection: "column", overflow: "hidden" }}>
                <div style={{
                    padding: "12px 16px", borderBottom: "1px solid #374045",
                    color: "#e9edef", fontSize: 14, fontWeight: 500,
                    flexShrink: 0,
                }}>
                    Network topology
                </div>
                <div style={{ flex: 1, overflow: "hidden" }} ref={el => {
                    if (el && el !== graphContainerRef.current) {
                        // inner measurement element — ignore, outer ref is enough
                    }
                }}>
                <ForceGraph2D
                    graphData={graphData}
                    width={graphSize.width}
                    height={graphSize.height - 45}
                    nodeLabel="label"
                    nodeColor="color"
                    linkColor="color"
                    linkWidth={2}
                    linkDirectionalArrowLength={4}
                    linkDirectionalArrowRelPos={1}
                    nodeRelSize={8}
                    backgroundColor="#111b21"
                    nodeCanvasObject={(node, ctx, globalScale) => {
                        const label = node.label || node.id;
                        const fontSize = 12 / globalScale;
                        ctx.font = `${fontSize}px Sans-Serif`;
                        ctx.textAlign = 'center';
                        ctx.textBaseline = 'middle';

                        // Draw circle
                        ctx.beginPath();
                        ctx.arc(node.x, node.y, 6, 0, 2 * Math.PI, false);
                        ctx.fillStyle = node.color || '#313639';
                        ctx.fill();

                        // Draw text
                        ctx.fillStyle = '#e9edef';
                        ctx.fillText(label, node.x, node.y + 12);
                    }}
                    onRenderFramePost={(ctx, globalScale) => {
                        // Draw animated shard dots
                        animatingShards.forEach(dot => {
                            ctx.beginPath()
                            ctx.arc(dot.x || 0, dot.y || 0, 4 / globalScale, 0, 2 * Math.PI)
                            ctx.fillStyle = dot.color
                            ctx.fill()
                        })
                    }}
                />
                </div>
            </div>

            {/* Right panel: shard tracker + chaos + metrics */}
            <div style={{ flex: 1, overflow: "auto", color: "#e9edef" }}>

                {/* Shard tracker */}
                <div style={{ padding: 16, borderBottom: "1px solid #374045" }}>
                    <div style={{ fontSize: 13, fontWeight: 500, marginBottom: 10 }}>
                        Shard tracker
                    </div>
                    {Object.values(shardState).slice(-10).reverse().map(msg => (
                        <div key={msg.msg_id} style={{
                            display: "flex", gap: 8, alignItems: "center",
                            marginBottom: 6, fontSize: 12
                        }}>
                            <span style={{ color: "#888780", fontFamily: "monospace" }}>
                                {msg.msg_id.slice(0, 8)}
                            </span>
                            {msg.shards.map((status, i) => (
                                <span key={i} style={{
                                    padding: "2px 8px", borderRadius: 4, fontSize: 11,
                                    background: status === "delivered" ? "#0F6E56"
                                        : status === "pending" ? "#854F0B"
                                            : "#4A1B0C",
                                    color: "#e9edef"
                                }}>
                                    S{i}: {status}
                                </span>
                            ))}
                            {msg.assembled && (
                                <span style={{ color: "#1D9E75", fontSize: 11 }}>assembled</span>
                            )}
                            {msg.failed && (
                                <span style={{ color: "#E24B4A", fontSize: 11 }}>failed</span>
                            )}
                        </div>
                    ))}
                </div>

                {/* Chaos controls */}
                <div style={{ padding: 16, borderBottom: "1px solid #374045" }}>
                    <div style={{ fontSize: 13, fontWeight: 500, marginBottom: 10 }}>
                        Chaos controls
                    </div>
                    {graphData.nodes.map(node => (
                        <div key={node.id} style={{
                            display: "flex", alignItems: "center", gap: 8,
                            marginBottom: 8, fontSize: 12
                        }}>
                            <span style={{ minWidth: 80, color: "#e9edef" }}>{node.label}</span>
                            <button
                                onClick={() => handleSetChaos(node.id, { drop_rate: 1.0 })}
                                style={{
                                    padding: "3px 10px", borderRadius: 4, cursor: "pointer",
                                    background: chaosConfigs[node.id] ? "#993C1D" : "transparent",
                                    border: "1px solid #374045", color: "#e9edef", fontSize: 11
                                }}>
                                Drop all
                            </button>
                            <button
                                onClick={() => handleClearChaos(node.id)}
                                style={{
                                    padding: "3px 10px", borderRadius: 4, cursor: "pointer",
                                    background: "transparent", border: "1px solid #374045",
                                    color: "#e9edef", fontSize: 11
                                }}>
                                Restore
                            </button>
                        </div>
                    ))}
                </div>

                {/* Metrics sparklines */}
                <div style={{ padding: 16 }}>
                    <div style={{ fontSize: 13, fontWeight: 500, marginBottom: 10 }}>
                        Channel latency (ms)
                    </div>
                    {Object.entries(metricsState).map(([edge, data]) => (
                        <div key={edge} style={{ marginBottom: 12 }}>
                            <div style={{ fontSize: 11, color: "#888780", marginBottom: 4 }}>
                                {edge.slice(0, 24)}
                            </div>
                            <ResponsiveContainer width="100%" height={40}>
                                <LineChart data={data}>
                                    <Line type="monotone" dataKey="latency_ms"
                                        dot={false} stroke="#378ADD" strokeWidth={1.5} />
                                    <Tooltip
                                        contentStyle={{
                                            background: "#202c33", border: "none",
                                            fontSize: 11, color: "#e9edef"
                                        }}
                                        formatter={(v) => [`${Math.round(v)}ms`, "latency"]}
                                    />
                                </LineChart>
                            </ResponsiveContainer>
                        </div>
                    ))}
                </div>

            </div>
        </div>
    )
}
