import { useCallback, useRef, useState } from 'react'
import { useNetwork } from '../useNetwork'

const W = 400
const H = 360
const POSITION = {
    node_0: [56, 180], node_1: [200, 62], node_2: [200, 298], node_3: [344, 180],
}
const linkId = (a, b) => [a, b].sort().join('|')
const HEALTHY = { drop_rate: 0, extra_latency_ms: 0, disconnected: false }

function Sparkline({ values }) {
    if (values.length < 2) return <svg className="spark" viewBox="0 0 80 20" aria-hidden="true" />
    const top = Math.max(50, ...values)
    const points = values.map((v, i) => `${(i / (values.length - 1)) * 80},${19 - (v / top) * 18}`).join(' ')
    return <svg className="spark" viewBox="0 0 80 20" aria-hidden="true"><polyline points={points} /></svg>
}

function Faults({ node, onChange }) {
    const { chaos } = node
    const set = change => onChange(node.node_id, { ...chaos, ...change })
    const id = `fault-${node.node_id}`
    return (
        <fieldset className="faults">
            <legend>Faults on {node.label}</legend>
            <label htmlFor={`${id}-drop`}>Packets lost <output>{Math.round(chaos.drop_rate * 100)}%</output></label>
            <input id={`${id}-drop`} type="range" min="0" max="100" step="5" value={Math.round(chaos.drop_rate * 100)}
                onChange={e => set({ drop_rate: e.target.value / 100 })} />
            <label htmlFor={`${id}-delay`}>Added delay <output>{chaos.extra_latency_ms} ms</output></label>
            <input id={`${id}-delay`} type="range" min="0" max="1500" step="50" value={chaos.extra_latency_ms}
                onChange={e => set({ extra_latency_ms: Number(e.target.value) })} />
            <div className="row">
                <button className="button" aria-pressed={chaos.disconnected} onClick={() => set({ disconnected: !chaos.disconnected })}>
                    {chaos.disconnected ? 'Reconnect' : 'Disconnect'}
                </button>
                <button className="button" onClick={() => onChange(node.node_id, HEALTHY)}>Clear faults</button>
            </div>
        </fieldset>
    )
}

export default function NetworkPanel({ hidden, wide }) {
    const layer = useRef(null)
    const [selected, setSelected] = useState('node_1')
    const [problem, setProblem] = useState('')

    // Packets are drawn outside React: they are short-lived and can be many.
    const drawHop = useCallback(e => {
        const from = POSITION[e.from]
        const to = POSITION[e.to]
        if (!layer.current || !from || !to || document.hidden) return
        const dot = document.createElementNS('http://www.w3.org/2000/svg', 'circle')
        dot.setAttribute('r', e.kind === 'ack' ? 4 : 7)
        dot.setAttribute('class', `packet packet-${e.kind} share-${e.shard_index}${e.dropped ? ' lost' : ''}`)
        layer.current.append(dot)
        const at = t => `translate(${from[0] + (to[0] - from[0]) * t}px, ${from[1] + (to[1] - from[1]) * t}px)`
        const end = e.dropped ? 0.45 : 1
        const still = matchMedia('(prefers-reduced-motion: reduce)').matches
        const frames = still
            ? [{ transform: at(end / 2), opacity: 1 }, { transform: at(end / 2), opacity: 0 }]
            : [{ transform: at(0), opacity: 1 }, { transform: at(end), opacity: 1, offset: 0.8 }, { transform: at(end), opacity: 0 }]
        const animation = dot.animate(frames, { duration: e.dropped ? 900 : 550, easing: 'ease-in-out' })
        animation.onfinish = animation.oncancel = () => dot.remove()
    }, [])

    const { graph, messages, links, online, setChaos } = useNetwork(drawHop)
    const change = (id, config) => {
        setProblem('')
        setChaos(id, config).catch(e => setProblem(e.message))
    }
    const label = id => graph?.nodes.find(n => n.node_id === id)?.label ?? id
    const labelOfDid = did => graph?.nodes.find(n => n.did === did)?.label ?? 'a relay'
    const node = graph?.nodes.find(n => n.node_id === selected)

    return (
        <section className="panel network" data-wide={wide} hidden={hidden} aria-label="Network">
            <header className="network-head">
                <h1>Network</h1>
                <span className="muted" role="status">{online ? 'Live' : 'Connecting…'}</span>
            </header>
            {graph && (
                <div className="network-grid">
                    <div>
                        <svg className="mesh" viewBox={`0 0 ${W} ${H}`} role="group" aria-label="Choose a node to change its faults">
                            {graph.links.map(l => {
                                const [a, b] = [POSITION[l.source], POSITION[l.target]]
                                return <line key={linkId(l.source, l.target)} className="mesh-link" data-up={l.up}
                                    x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]} />
                            })}
                            <g ref={layer} />
                            {graph.nodes.map(n => {
                                const [x, y] = POSITION[n.node_id]
                                const faulty = n.chaos.drop_rate > 0 || n.chaos.extra_latency_ms > 0
                                return (
                                    <g key={n.node_id} className="mesh-node" transform={`translate(${x} ${y})`}
                                        data-role={n.role} data-online={n.online} data-faulty={faulty}
                                        role="button" tabIndex={0} aria-pressed={selected === n.node_id}
                                        aria-label={`${n.label}, ${n.online ? faulty ? 'has faults' : 'online' : 'offline'}`}
                                        onClick={() => setSelected(n.node_id)}
                                        onKeyDown={e => {
                                            if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setSelected(n.node_id) }
                                        }}>
                                        <circle className="halo" r="32" />
                                        <circle className="core" r="24" />
                                        <text className="initial" dy="5">{n.label.match(/\d/)?.[0] ?? n.label[0]}</text>
                                        <text className="node-label" dy={n.node_id === 'node_1' ? -40 : 50}>{n.label}</text>
                                    </g>
                                )
                            })}
                        </svg>
                        <p className="legend" aria-hidden="true">
                            <i className="share-0" />Share 1 <i className="share-1" />Share 2 <i className="ack" />Receipt
                        </p>
                    </div>
                    {node && <Faults node={node} onChange={change} />}
                    {problem && <p className="form-error" role="alert">{problem}</p>}

                    <div className="block">
                        <h2>Recent messages</h2>
                        {messages.length === 0 && <p className="empty">Send a message to see how its shares travel.</p>}
                        <ul className="journeys">
                            {messages.slice(0, wide ? 12 : 4).map(m => (
                                <li key={m.id}>
                                    <div className="journey-top">
                                        <span>From {label(m.from)}</span>
                                        <span className="state" data-state={m.status}>{m.status}</span>
                                    </div>
                                    {Object.entries(m.shares).map(([i, s]) => (
                                        <div key={i} className="journey-share">
                                            <i className={`share-${i}`} aria-hidden="true" />
                                            Share {Number(i) + 1} via {s.route.slice(0, -1).map(labelOfDid).join(' → ') || 'direct link'}
                                            {s.attempt > 1 && <em>attempt {s.attempt}</em>}
                                        </div>
                                    ))}
                                    {m.degraded && <p className="note">Rerouted: one relay carried both shares. It still cannot decrypt them.</p>}
                                    {m.rejected && <p className="note">The receiver rejected altered data.</p>}
                                </li>
                            ))}
                        </ul>
                    </div>

                    <div className="block">
                        <h2>Links</h2>
                        <table className="links">
                            <thead><tr><th>Link</th><th>Delay</th><th><span className="sr-only">Delay over time</span></th><th>Lost</th></tr></thead>
                            <tbody>
                                {graph.links.map(l => {
                                    const s = links[linkId(l.source, l.target)] ?? { latencies: [], carried: 0, dropped: 0 }
                                    const total = s.carried + s.dropped
                                    return (
                                        <tr key={linkId(l.source, l.target)} data-up={l.up}>
                                            <td>{label(l.source)} – {label(l.target)}</td>
                                            <td>{s.latencies.length ? `${Math.round(s.latencies.at(-1))} ms` : '–'}</td>
                                            <td><Sparkline values={s.latencies} /></td>
                                            <td>{total ? `${Math.round((s.dropped / total) * 100)}%` : '–'}</td>
                                        </tr>
                                    )
                                })}
                            </tbody>
                        </table>
                    </div>
                </div>
            )}
        </section>
    )
}
