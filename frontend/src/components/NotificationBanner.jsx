import { Info, AlertCircle, CheckCircle, AlertTriangle } from "lucide-react"

export default function NotificationBanner({ notifications }) {
    if (!notifications || notifications.length === 0) return null

    return (
        <div className="absolute top-4 right-4 z-[100] flex flex-col gap-2 max-w-sm w-full pointer-events-none">
            {notifications.map((notif) => {
                let colors, Icon

                switch (notif.type) {
                    case 'error':
                        colors = 'bg-red-500/90 border-red-500 text-white'
                        Icon = AlertCircle
                        break
                    case 'warning':
                        colors = 'bg-amber-500/90 border-amber-500 text-white'
                        Icon = AlertTriangle
                        break
                    case 'success':
                        colors = 'bg-emerald-500/90 border-emerald-500 text-white'
                        Icon = CheckCircle
                        break
                    default:
                        colors = 'bg-cyan-600/90 border-cyan-500 text-white'
                        Icon = Info
                }

                return (
                    <div
                        key={notif.id}
                        className={`
              flex items-start gap-3 p-4 rounded-xl shadow-2xl backdrop-blur-md border 
              animate-in slide-in-from-top-2 fade-in duration-300 font-medium text-sm
              pointer-events-auto cursor-pointer hover:opacity-90 transition-opacity
              ${colors}
            `}
                    >
                        <Icon size={18} className="shrink-0 mt-0.5 opacity-90" />
                        <div className="flex-1">{notif.message}</div>
                    </div>
                )
            })}
        </div>
    )
}
