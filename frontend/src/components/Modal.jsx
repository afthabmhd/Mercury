import { useEffect, useRef } from 'react'
import { X } from 'lucide-react'

export default function Modal({ title, onClose, children }) {
    const ref = useRef(null)
    useEffect(() => {
        const dialog = ref.current
        dialog.showModal()
        return () => dialog.close()
    }, [])
    return (
        <dialog ref={ref} className="modal" aria-label={title} onCancel={e => { e.preventDefault(); onClose() }}
            onClick={e => e.target === ref.current && onClose()}>
            <div className="modal-body">
                <div className="modal-head">
                    <h2>{title}</h2>
                    <button className="icon" onClick={onClose} aria-label="Close"><X size={17} /></button>
                </div>
                {children}
            </div>
        </dialog>
    )
}
