import { useState } from 'react'
import { Columns3, MessageSquare, Network as NetworkIcon } from 'lucide-react'
import NodePanel from './components/NodePanel'
import NetworkPanel from './components/NetworkPanel'

const VIEWS = [
    { id: 'all', label: 'Side by side', icon: Columns3 },
    { id: 'alice', label: 'Node 0', icon: MessageSquare },
    { id: 'network', label: 'Network', icon: NetworkIcon },
    { id: 'bob', label: 'Node 3', icon: MessageSquare },
]

export default function App() {
    const [view, setView] = useState(() => window.innerWidth < 1100 ? 'alice' : 'all')
    const shown = id => view === 'all' || view === id

    return (
        <div className="app">
            <header className="topbar">
                <div className="brand"><span className="brand-mark" aria-hidden="true"><i /><i /></span>Mercury</div>
                <nav aria-label="Views">
                    {VIEWS.map(({ id, label, icon: Icon }) => (
                        <button key={id} className={`view-tab view-${id}`} aria-current={view === id ? 'page' : undefined}
                            onClick={() => setView(id)}>
                            <Icon size={15} aria-hidden="true" /><span>{label}</span>
                        </button>
                    ))}
                </nav>
                <span className="sim-note">Local simulation</span>
            </header>
            {/* Panels stay mounted so switching views never drops a connection. */}
            <main className="stage" data-view={view}>
                <NodePanel port={8000} label="Node 0" suggestedName="Alice" hidden={!shown('alice')} />
                <NetworkPanel hidden={!shown('network')} wide={view === 'network'} />
                <NodePanel port={8003} label="Node 3" suggestedName="Bob" hidden={!shown('bob')} />
            </main>
        </div>
    )
}
