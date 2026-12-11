import { useState, useCallback } from "react"

export function useNotifications() {
    const [notifications, setNotifications] = useState([])

    const notify = useCallback((type, message) => {
        const id = Date.now() + Math.random()
        setNotifications(prev => [...prev, { id, type, message }])
        setTimeout(() => {
            setNotifications(prev => prev.filter(n => n.id !== id))
        }, 4000)
    }, [])

    return { notifications, notify }
}
