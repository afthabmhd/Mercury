import { useState } from 'react'

export default function Login({ node, label, suggestedName }) {
    // Someone who has signed in here before is far more likely to be coming back.
    const [known] = useState(() => localStorage.getItem(`mercury.alias.${node.port}`))
    const [creating, setCreating] = useState(!known)
    const [alias, setAlias] = useState(known ?? suggestedName)
    const [password, setPassword] = useState('')
    const [error, setError] = useState('')
    const [busy, setBusy] = useState(false)
    const id = `login-${node.port}`

    const submit = async e => {
        e.preventDefault()
        setError('')
        setBusy(true)
        try {
            await node.signIn(creating ? '/register' : '/login', { alias: alias.trim(), password })
        } catch (err) {
            setError(err.message)
            setBusy(false)
        }
    }

    return (
        <form className="login" onSubmit={submit}>
            <p className="eyebrow">{label}</p>
            <h1>{creating ? 'Create an identity' : 'Sign in'}</h1>
            <p className="muted">{creating
                ? 'Your keys are made on this node and locked with your password. There is no account server and no password reset.'
                : 'Your password unlocks the keys stored on this node.'}</p>

            <label htmlFor={`${id}-name`}>Name</label>
            <input id={`${id}-name`} value={alias} onChange={e => setAlias(e.target.value)}
                required maxLength={32} autoComplete="username" />

            <label htmlFor={`${id}-pass`}>Password</label>
            <input id={`${id}-pass`} type="password" value={password} onChange={e => setPassword(e.target.value)}
                required minLength={8} maxLength={128} autoComplete={creating ? 'new-password' : 'current-password'}
                placeholder="At least 8 characters" />

            {error && <p className="form-error" role="alert">{error}</p>}
            <button className="primary" disabled={busy}>
                {busy ? 'Working…' : creating ? 'Create identity' : 'Sign in'}
            </button>
            <button type="button" className="link" onClick={() => { setCreating(!creating); setError('') }}>
                {creating ? 'I already have an identity here' : 'Create a new identity'}
            </button>
        </form>
    )
}
