import { useEffect, useRef, useState } from 'react'
import { ArrowLeft, ArrowUp, Check, Clock, RotateCcw, TriangleAlert, UserMinus, UserPlus } from 'lucide-react'
import { Avatar } from './PeerList'

const STATUS = {
    sending: ['Sending', Clock],
    queued: ['Waiting for them to be reachable', Clock],
    delivered: ['Delivered', Check],
    failed: ['Not delivered', TriangleAlert],
}

function Message({ message, onRetry }) {
    const [text, Icon] = STATUS[message.status] ?? []
    const time = new Date(message.timestamp * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    return (
        <li className="message" data-outgoing={message.outgoing} data-status={message.status}>
            <p>{message.text}</p>
            <div className="meta">
                <time>{time}</time>
                {message.outgoing && <span><Icon size={12} aria-hidden="true" /> {text}</span>}
                {message.degraded && <span title="Other routes failed, so one relay carried every share. It still cannot read the message.">one relay</span>}
                {message.status === 'failed' && <button onClick={onRetry}><RotateCcw size={12} /> Try again</button>}
            </div>
        </li>
    )
}

export default function Chat({ node, peer, onBack }) {
    const [draft, setDraft] = useState('')
    const scroller = useRef(null)
    const messages = (peer && node.chats[peer.did]) ?? []

    useEffect(() => {
        const el = scroller.current
        if (el) el.scrollTop = el.scrollHeight
    }, [messages.length])

    if (!peer) return <div className="chat centered"><p className="muted">Choose someone to message</p></div>

    const submit = e => {
        e.preventDefault()
        if (draft.trim() && node.send('send_message', { to: peer.did, text: draft })) setDraft('')
    }
    const onKeyDown = e => {
        if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) submit(e)
    }

    return (
        <div className="chat">
            <header className="chat-head">
                <button className="icon back" onClick={onBack} aria-label="Back to people"><ArrowLeft size={18} /></button>
                <Avatar name={peer.alias} online={peer.online} />
                <div className="chat-who">
                    <strong>{peer.alias}</strong>
                    <code title={peer.did}>{peer.did.slice(8, 16)}…{peer.did.slice(-6)}</code>
                </div>
                {peer.is_contact
                    ? <button className="icon" title="Remove contact" aria-label="Remove contact"
                        onClick={() => node.send('remove_contact', { did: peer.did })}><UserMinus size={17} /></button>
                    : <button className="icon" title="Save contact" aria-label="Save contact"
                        onClick={() => node.send('add_contact', { did: peer.did, alias: peer.alias })}><UserPlus size={17} /></button>}
            </header>
            <div className="messages" ref={scroller}>
                {messages.length === 0 && (
                    <p className="empty">Messages to {peer.alias} are encrypted, split in two, and sent through different relays.</p>
                )}
                <ol aria-live="polite">
                    {messages.map(m => <Message key={m.msg_id} message={m}
                        onRetry={() => node.send('retry', { msg_id: m.msg_id })} />)}
                </ol>
            </div>
            <form className="composer" onSubmit={submit}>
                <textarea rows={1} value={draft} onChange={e => setDraft(e.target.value)} onKeyDown={onKeyDown}
                    maxLength={4000} placeholder={`Message ${peer.alias}`} aria-label={`Message ${peer.alias}`} />
                <button className="send" aria-label="Send" disabled={!draft.trim() || !node.connected}><ArrowUp size={18} /></button>
            </form>
        </div>
    )
}
