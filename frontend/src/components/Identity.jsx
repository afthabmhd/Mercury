import { useEffect, useRef, useState } from 'react'
import { Camera, Check, Copy, ImageUp } from 'lucide-react'
import jsQR from 'jsqr'
import { request } from '../api'
import Modal from './Modal'

export function MyIdentity({ node, onClose }) {
    const [qr, setQr] = useState(null)
    const [copied, setCopied] = useState(false)

    useEffect(() => {
        let url
        let gone = false
        request(node.port, '/me/qr', { token: node.token })
            .then(res => res.blob())
            .then(blob => { if (!gone) setQr(url = URL.createObjectURL(blob)) })
            .catch(() => {})
        return () => { gone = true; if (url) URL.revokeObjectURL(url) }
    }, [node.port, node.token])

    const copy = async () => {
        await navigator.clipboard.writeText(node.user.did)
        setCopied(true)
        setTimeout(() => setCopied(false), 2000)
    }

    return (
        <Modal title="Your ID" onClose={onClose}>
            <p className="muted">Anyone with this ID can encrypt messages to you. It contains your public key, so it is safe to share.</p>
            <div className="qr">{qr && <img src={qr} alt="QR code of your ID" />}</div>
            <code className="did">{node.user.did}</code>
            <div className="row">
                <button className="primary" onClick={copy}>
                    {copied ? <Check size={16} /> : <Copy size={16} />}{copied ? 'Copied' : 'Copy ID'}
                </button>
                {qr && <a className="button" href={qr} download={`${node.user.alias}-mercury-id.png`}>Save QR image</a>}
            </div>
        </Modal>
    )
}

function decode(source, width, height) {
    const scale = Math.min(1, 1000 / Math.max(width, height))
    const canvas = document.createElement('canvas')
    canvas.width = Math.round(width * scale)
    canvas.height = Math.round(height * scale)
    const ctx = canvas.getContext('2d', { willReadFrequently: true })
    ctx.drawImage(source, 0, 0, canvas.width, canvas.height)
    const { data } = ctx.getImageData(0, 0, canvas.width, canvas.height)
    return jsQR(data, canvas.width, canvas.height)?.data
}

function Scanner({ onFound, onError }) {
    const video = useRef(null)
    const found = useRef(onFound)
    const failed = useRef(onError)
    useEffect(() => {
        let stream
        let timer
        let stopped = false
        const start = async () => {
            try {
                stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } })
                if (stopped) return stream.getTracks().forEach(t => t.stop())
                video.current.srcObject = stream
                await video.current.play()
                timer = setInterval(() => {
                    const v = video.current
                    const text = v?.videoWidth && decode(v, v.videoWidth, v.videoHeight)
                    if (text) found.current(text)
                }, 250)
            } catch {
                if (!stopped) failed.current('The camera is not available. Upload a picture of the code instead.')
            }
        }
        start()
        return () => { stopped = true; clearInterval(timer); stream?.getTracks().forEach(t => t.stop()) }
    }, [])
    return <video ref={video} className="scanner" muted playsInline aria-label="Camera preview" />
}

export function AddContact({ node, onClose, onAdded }) {
    const [did, setDid] = useState('')
    const [alias, setAlias] = useState('')
    const [scanning, setScanning] = useState(false)
    const [problem, setProblem] = useState('')
    const waiting = useRef(null)
    const id = `add-${node.port}`

    // The node checks the ID. Wait for it to accept before closing.
    useEffect(() => {
        if (waiting.current && node.peers.some(p => p.did === waiting.current && p.is_contact)) onAdded(waiting.current)
    }, [node.peers, onAdded])
    useEffect(() => {
        if (waiting.current && node.error) { setProblem(node.error.text); waiting.current = null }
    }, [node.error])

    const submit = e => {
        e.preventDefault()
        setProblem('')
        node.setError(null)
        waiting.current = did.trim()
        if (!node.send('add_contact', { did: did.trim(), alias })) setProblem('Not connected to the node')
    }
    const found = text => { setDid(text); setScanning(false); setProblem('') }
    const upload = async e => {
        const file = e.target.files[0]
        e.target.value = ''
        if (!file) return
        try {
            const image = await createImageBitmap(file)
            const text = decode(image, image.width, image.height)
            if (text) found(text)
            else setProblem('No QR code was found in that picture')
        } catch {
            setProblem('That file is not a picture')
        }
    }

    return (
        <Modal title="Add contact" onClose={onClose}>
            <form onSubmit={submit}>
                {scanning && <Scanner onFound={found} onError={t => { setScanning(false); setProblem(t) }} />}
                <div className="row">
                    <button type="button" className="button" onClick={() => setScanning(!scanning)}>
                        <Camera size={16} />{scanning ? 'Stop camera' : 'Scan QR code'}
                    </button>
                    <label className="button"><ImageUp size={16} />Upload QR image
                        <input type="file" accept="image/*" onChange={upload} className="sr-only" />
                    </label>
                </div>
                <label htmlFor={`${id}-did`}>Their ID</label>
                <input id={`${id}-did`} className="mono" value={did} onChange={e => setDid(e.target.value)}
                    placeholder="did:key:z6Mk…" required spellCheck={false} />
                <label htmlFor={`${id}-alias`}>Name <span className="muted">(optional)</span></label>
                <input id={`${id}-alias`} value={alias} onChange={e => setAlias(e.target.value)} maxLength={32} />
                {problem && <p className="form-error" role="alert">{problem}</p>}
                <button className="primary">Add contact</button>
            </form>
        </Modal>
    )
}
