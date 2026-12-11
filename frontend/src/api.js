const host = window.location.hostname || 'localhost'

export const httpUrl = (port, path) => `http://${host}:${port}${path}`
export const wsUrl = (port, token) => `ws://${host}:${port}/ws?token=${encodeURIComponent(token)}`

export async function request(port, path, { token, method = 'GET', body } = {}) {
    let res
    try {
        res = await fetch(httpUrl(port, path), {
            method,
            headers: {
                ...(token && { Authorization: `Bearer ${token}` }),
                ...(body && { 'Content-Type': 'application/json' }),
            },
            body: body && JSON.stringify(body),
        })
    } catch {
        throw Object.assign(new Error('This node is not running. Start it with python demo.py.'), { status: 0 })
    }
    if (!res.ok) {
        const { detail } = await res.json().catch(() => ({}))
        const message = typeof detail === 'string' ? detail : 'That was not accepted. Check what you entered.'
        throw Object.assign(new Error(message), { status: res.status })
    }
    return res
}
