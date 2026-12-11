import { useEffect, useState } from 'react'
import { useNode } from '../useNode'
import Login from './Login'
import Chat from './Chat'
import PeerList from './PeerList'

export default function NodePanel({ port, label, suggestedName, hidden }) {
    const node = useNode(port)
    const [activeDid, setActiveDid] = useState(null)
    const { error, setError, openChat, user } = node

    useEffect(() => {
        if (!error) return
        const timer = setTimeout(() => setError(null), 5000)
        return () => clearTimeout(timer)
    }, [error, setError])

    useEffect(() => { if (!user) setActiveDid(null) }, [user])

    const select = did => { setActiveDid(did); openChat(did) }
    const peer = node.peers.find(p => p.did === activeDid)

    return (
        <section className="panel node-panel" hidden={hidden} aria-label={`${label} messenger`}>
            {!node.token ? <Login node={node} label={label} suggestedName={suggestedName} />
                : !user ? <p className="centered muted" role="status">Connecting to {label}…</p>
                    : (
                        <div className="messenger" data-open={Boolean(peer)}>
                            <PeerList node={node} label={label} activeDid={activeDid} onSelect={select} />
                            <Chat key={activeDid} node={node} peer={peer} onBack={() => select(null)} />
                        </div>
                    )}
            {error && <div className="toast" role="alert">{error.text}</div>}
        </section>
    )
}
