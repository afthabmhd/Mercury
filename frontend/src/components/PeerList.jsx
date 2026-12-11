import { useState } from 'react'
import { LogOut, QrCode, UserPlus } from 'lucide-react'
import { AddContact, MyIdentity } from './Identity'

const time = ts => {
    const d = new Date(ts * 1000)
    return d.toDateString() === new Date().toDateString()
        ? d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
        : d.toLocaleDateString([], { day: 'numeric', month: 'short' })
}

export function Avatar({ name, online }) {
    return <span className="avatar" data-online={online} aria-hidden="true">{[...name][0]?.toUpperCase()}</span>
}

function PeerRow({ peer, active, onSelect }) {
    const last = peer.last_message
    return (
        <button className="peer" aria-current={active || undefined} onClick={() => onSelect(peer.did)}>
            <Avatar name={peer.alias} online={peer.online} />
            <span className="peer-text">
                <span className="peer-top">
                    <strong>{peer.alias}</strong>
                    {last && <time>{time(last.timestamp)}</time>}
                </span>
                <span className="peer-bottom">
                    <span className="clip">{last ? (last.outgoing ? 'You: ' : '') + last.text
                        : peer.online ? 'Online' : 'Offline'}</span>
                    {peer.unread > 0 && <span className="badge" aria-label={`${peer.unread} unread`}>{peer.unread}</span>}
                </span>
            </span>
        </button>
    )
}

export default function PeerList({ node, label, activeDid, onSelect }) {
    const [dialog, setDialog] = useState(null)
    const { user, connected, peers } = node
    const chats = peers.filter(p => p.is_contact || p.last_message)
    const nearby = peers.filter(p => !chats.includes(p) && p.signed_in)

    return (
        <aside className="peers">
            <div className="me">
                <Avatar name={user.alias} online={connected} />
                <div className="me-name">
                    <strong>{user.alias}</strong>
                    <span className="muted" role="status">{connected ? label : 'Reconnecting…'}</span>
                </div>
                <button className="icon" title="My ID" aria-label="My ID" onClick={() => setDialog('me')}><QrCode size={17} /></button>
                <button className="icon" title="Add contact" aria-label="Add contact" onClick={() => setDialog('add')}><UserPlus size={17} /></button>
                <button className="icon" title="Sign out" aria-label="Sign out" onClick={node.signOut}><LogOut size={17} /></button>
            </div>
            <div className="peer-scroll">
                {chats.map(p => <PeerRow key={p.did} peer={p} active={p.did === activeDid} onSelect={onSelect} />)}
                {nearby.length > 0 && <h2 className="list-title">On the network</h2>}
                {nearby.map(p => <PeerRow key={p.did} peer={p} active={p.did === activeDid} onSelect={onSelect} />)}
                {!chats.length && !nearby.length && (
                    <p className="empty">No one else is signed in yet. Sign in on another node, or add a contact by ID.</p>
                )}
            </div>
            {dialog === 'me' && <MyIdentity node={node} onClose={() => setDialog(null)} />}
            {dialog === 'add' && <AddContact node={node} onClose={() => setDialog(null)}
                onAdded={did => { setDialog(null); onSelect(did) }} />}
        </aside>
    )
}
