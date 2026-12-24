import { useState } from 'react'
import { Clock, ChevronDown } from 'lucide-react'
import { Card, Button, Badge, Skeleton } from '../ui'
import { STAGES } from '../../lib/util'
import AgentTester from '../AgentTester'
import CasesLab from '../CasesLab'
import ConversationThread from '../ConversationThread'

/* Pestaña «Probar»: el chat de ensayo para tantear, la comparación de casos para
   no romper lo que ya funcionaba y la actividad real del canal. */
export default function ProbarTab({ client, currentId, currentVendor, connected, leadsQ }) {
  return (
    <div className="wa-tab-body">
      <div className="grid grid-cols-1 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] gap-5 items-start">
        <div className="wa-card-shell">
          <AgentTester
            title="Probar antes de desplegar"
            hint="Escribe como un lead de esta empresa. Es solo un ensayo: no le llega a nadie."
            fixedClient={client}
            vendorId={currentId}
            vendorName={currentVendor?.name}
          />
        </div>
        {connected && <ActivityCard leadsQ={leadsQ} client={client} />}
      </div>
      {/* A ancho completo: la comparación pone la respuesta esperada, la de antes y la
          de ahora una al lado de la otra, y eso no entra en media pantalla. */}
      <div id="wa-casos" className="wa-card-shell"><CasesLab client={client} vendorId={currentId} /></div>
    </div>
  )
}

function ActivityCard({ leadsQ, client }) {
  const [expanded, setExpanded] = useState(null) // lead key expandido, o null
  if (leadsQ.isLoading) {
    return (
      <Card className="p-6 space-y-2">
        <Skeleton className="h-5 w-40" />
        <Skeleton className="h-10 w-full" />
        <Skeleton className="h-10 w-full" />
      </Card>
    )
  }
  if (leadsQ.isError) {
    return (
      <Card className="p-6">
        <div className="text-sm text-rose-600">
          No se pudo cargar la actividad. <Button variant="link" className="p-0 align-baseline underline text-inherit [font-size:inherit]" onClick={() => leadsQ.refetch()}>Reintentar</Button>
        </div>
      </Card>
    )
  }

  const leads = (leadsQ.data?.leads || []).filter((r) => r.channel === 'whatsapp')
  leads.sort((a, b) => (b.updated || '').localeCompare(a.updated || ''))

  return (
    <Card className="p-6">
      <div className="font-display font-bold tracking-tight text-brand flex items-center gap-2 mb-1">
        <Clock size={16} /> Actividad reciente (WhatsApp)
      </div>
      <div className="text-xs text-zinc-400 mt-0.5 mb-3">
        Leads de este canal y su último evento. Se actualiza con cada mensaje entrante.
      </div>

      {leads.length === 0 ? (
        <div className="text-sm text-zinc-400 py-6 text-center">
          Sin actividad todavía — cuando lleguen mensajes por WhatsApp, aparecerán aquí.
        </div>
      ) : (
        <div className="space-y-2">
          {leads.slice(0, 8).map((r) => {
            const last = (r.history || [])[r.history.length - 1]
            const stage = STAGES[r.stage] || { l: r.stage, c: '#71717a' }
            const isOpen = expanded === r.key
            return (
              <div key={r.key}>
                <button
                  className="neu neu-control neu-active-sink w-full flex items-center justify-between gap-3 px-3 py-2 text-left"
                  onClick={() => setExpanded(isOpen ? null : r.key)}
                >
                  <div className="min-w-0">
                    <div className="text-sm font-medium truncate">{r.company || r.name || r.key}</div>
                    {last && <div className="text-xs text-zinc-400 truncate">{last.event}{last.detail ? ` — ${last.detail}` : ''}</div>}
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    {last?.ts && <span className="text-[11px] text-zinc-400">{new Date(last.ts).toLocaleString('es-CL', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })}</span>}
                    <Badge color={stage.c}>{stage.l}</Badge>
                    <ChevronDown size={14} className={'text-zinc-400 transition-transform ' + (isOpen ? 'rotate-180' : '')} />
                  </div>
                </button>
                {isOpen && (
                  <div className="px-3 pb-3 pt-2">
                    <ConversationThread client={client} leadKey={r.key} />
                  </div>
                )}
              </div>
            )
          })}
        </div>
      )}
    </Card>
  )
}
