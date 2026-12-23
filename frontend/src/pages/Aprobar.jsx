import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { motion } from 'framer-motion'
import { toast } from 'sonner'
import { AlertTriangle, CheckCheck, ChevronDown, CircleHelp, Copy, Mail, MessageCircle, Send, X } from 'lucide-react'
import { api } from '../lib/api'
import { Card, Button, Skeleton, pageState, Eyebrow } from '../components/ui'
import { WorkspaceHero, WorkspaceSectionHeading } from '../components/WorkspaceHero'
import { cn } from '../lib/util'
import { useApp } from '../App'
import { rise, fade, surface, stagger } from '../lib/motion'
import { useClientLabel } from '../lib/clientLabels'
import { draftKey, loadHeld, PROBLEM_TITLE, saveHeld, sendErrorOutcome, sendOutcome, splitDrafts } from '../lib/envio-borrador'

/* La bandeja de aprobación: todo lo que los agentes redactaron solos y espera
   el visto bueno de una persona (ver la política de borradores en
   zero/config.py::FUNCTION_JOBS_AUTO_SEND — las corridas automáticas nunca
   envían).

   Pensada para el TELÉFONO antes que para el escritorio: es la vista que se
   abre a despachar el trabajo del día desde donde sea, no a analizar. Por eso
   una columna, texto grande, y el cuerpo del mensaje editable en el mismo
   lugar en vez de un modal. */

const CHANNEL_ICON = { email: Mail, whatsapp: MessageCircle }

function DraftHeader({ item }) {
  const clientLabel = useClientLabel()
  const o = item.outreach || {}
  const Icon = CHANNEL_ICON[o.channel] || Send
  return (
    <div className="min-w-0">
      <div className="font-display text-sm font-semibold tracking-tight text-zinc-800 truncate">
        {item.company || item.key}
      </div>
      <div className="text-xs text-pewter truncate mt-0.5">
        {[item.name, item.role].filter(Boolean).join(' · ') || 'sin contacto identificado'}
      </div>
      <div className="text-[11px] text-pewter mt-1 flex items-center gap-1.5">
        <Icon size={11} className="shrink-0" />
        {o.channel || 'canal sin definir'}
        <span className="text-pewter/60">·</span>
        {clientLabel(item.client_id)}
        {item.score != null && <><span className="text-pewter/60">·</span>score {item.score}</>}
      </div>
    </div>
  )
}

const PROBLEM = {
  failed: { title: PROBLEM_TITLE.failed, next: 'El servidor no permite reenviarlo desde aquí. Copia el texto si quieres mandarlo a mano.' },
  unknown: { title: PROBLEM_TITLE.unknown, next: 'Revisa en el canal si el mensaje llegó antes de escribirle otra vez: reenviarlo podría duplicarlo.' },
  simulated: { title: PROBLEM_TITLE.simulated, next: 'Copia el texto si quieres mandarlo a mano.' },
}

/* Un borrador aprobado que no salió, o que no se sabe si salió. Sigue a la vista con su
   motivo y sin botón de envío: el servidor ya lo procesó. */
function HeldCard({ item, outcome, onDismiss }) {
  const o = item.outreach || {}
  const { title, next } = PROBLEM[outcome.kind]
  const unknown = outcome.kind === 'unknown'
  const Icon = unknown ? CircleHelp : AlertTriangle
  const copy = async () => {
    try {
      await navigator.clipboard.writeText([o.subject, o.body].filter(Boolean).join('\n\n'))
      toast.success('Texto copiado')
    } catch { toast.error('No se pudo copiar. Selecciona el texto y cópialo a mano.') }
  }
  return (
    <Card className="p-4">
      <DraftHeader item={item} />
      <div role="alert" className={cn('mt-3 flex items-start gap-2.5 rounded-xl border px-3 py-2.5 text-sm',
        unknown ? 'border-amber-200 bg-amber-50 text-amber-800' : 'border-rose-200 bg-rose-50 text-rose-700')}>
        <Icon size={16} className="mt-0.5 shrink-0" aria-hidden="true" />
        <div className="min-w-0">
          <p className="font-semibold">{title}</p>
          {outcome.detail && <p className="mt-0.5 break-words">{outcome.detail}</p>}
          <p className="mt-0.5">{next}</p>
        </div>
      </div>
      {o.subject && <p className="mt-3 text-sm font-medium text-zinc-800">{o.subject}</p>}
      <p className="mt-2 whitespace-pre-wrap text-sm text-zinc-600">{o.body}</p>
      <div className="mt-3 flex justify-end gap-2">
        <Button variant="ghost" onClick={onDismiss}><X size={14} /> {unknown ? 'Ya lo revisé' : 'Quitar de la lista'}</Button>
        {!unknown && <Button variant="soft" onClick={copy}><Copy size={14} /> Copiar texto</Button>}
      </div>
    </Card>
  )
}

function DraftCard({ item, onDone }) {
  const o = item.outreach || {}
  const [body, setBody] = useState(o.body || '')
  const [subject, setSubject] = useState(o.subject || '')
  const [open, setOpen] = useState(false)
  const [sending, setSending] = useState(false)
  const [failure, setFailure] = useState(null)
  const editado = body !== (o.body || '') || subject !== (o.subject || '')

  const send = async () => {
    if (!body.trim() || sending) return
    setSending(true)
    setFailure(null)
    let outcome
    try {
      outcome = sendOutcome(await api.sendOutreach(item.client_id, item.key, {
        channel: o.channel, subject: subject || null, body,
      }))
    } catch (e) {
      outcome = sendErrorOutcome(e)
    }
    setSending(false)
    if (outcome.retry) setFailure(outcome.detail)
    else onDone({ id: draftKey(item), item: { ...item, outreach: { ...o, subject, body } }, outcome })
  }

  return (
    <Card className="p-4">
      <DraftHeader item={item} />

      {o.channel === 'email' && (
        <input
          value={subject} onChange={(e) => setSubject(e.target.value)}
          placeholder="Asunto"
          className="mt-3 w-full border border-zinc-200 rounded-xl px-3 py-2 text-sm outline-none transition
                     focus:ring-4 focus:ring-champagne/40 focus:border-gold/60 placeholder:text-zinc-400"
        />
      )}

      {/* Colapsado por defecto en pantallas chicas: con 15 borradores, 15
          textos completos abiertos son imposibles de recorrer con el pulgar. */}
      <button onClick={() => setOpen((v) => !v)}
        className="mt-3 w-full text-left text-xs text-pewter flex items-center gap-1.5 sm:hidden">
        <ChevronDown size={13} className={cn('transition-transform', open && 'rotate-180')} />
        {open ? 'Ocultar mensaje' : 'Ver y editar mensaje'}
      </button>

      <textarea
        value={body} onChange={(e) => setBody(e.target.value)} rows={5}
        className={cn(
          'mt-2 w-full border border-zinc-200 rounded-xl px-3 py-2 text-sm outline-none transition resize-y',
          'focus:ring-4 focus:ring-champagne/40 focus:border-gold/60',
          !open && 'max-sm:hidden',
        )}
      />

      {failure && <p role="alert" className="mt-2 text-sm text-rose-600">No se envió: {failure}</p>}

      <div className="mt-3 flex items-center justify-between gap-2">
        <span className="text-[11px] text-pewter">
          {editado ? 'editado' : (o.at ? new Date(o.at).toLocaleDateString('es-CL') : '')}
        </span>
        <Button variant="primary" onClick={send} disabled={sending || !body.trim()}
          className="max-sm:flex-1 max-sm:justify-center">
          <Send size={14} /> {sending ? 'Enviando…' : 'Aprobar y enviar'}
        </Button>
      </div>
    </Card>
  )
}

export default function Aprobar() {
  const { client } = useApp()
  const qc = useQueryClient()
  const q = useQuery({
    queryKey: ['pending-outreach', client],
    queryFn: () => api.pendingOutreach(client),
    enabled: !!client,
    refetchInterval: 60000,   // llega trabajo solo mientras el panel está abierto
  })

  // Los que no salieron: siguen a la vista al volver a esta página o recargarla.
  const heldQ = useQuery({
    queryKey: ['outreach-held', client], queryFn: () => loadHeld(client), enabled: false,
    initialData: () => loadHeld(client), staleTime: Infinity, gcTime: Infinity,
  })

  const gate = pageState({
    isLoading: q.isLoading, error: q.error, onRetry: q.refetch,
    skeleton: <div className="space-y-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-40 w-full" />)}</div>,
  })
  if (gate) return (
    <div className="workspace-page">
      <WorkspaceHero eyebrow="Revisión humana" title="Por aprobar"
        description="Lo que los agentes redactaron trabajando solos. Nada sale sin tu aprobación: revisa, edita si hace falta y aprueba. Lo más antiguo va primero."
        icon={CheckCheck} />
      <div className="max-w-2xl">{gate}</div>
    </div>
  )

  const { ready: items, held } = splitDrafts(q.data || [], heldQ.data)
  const setHeld = (clientId, update) => qc.setQueryData(['outreach-held', clientId], (old = []) => saveHeld(clientId, update(old)))
  const done = ({ id, item, outcome }) => {
    const name = item.company || item.key
    if (outcome.kind === 'sent') toast.success(`Enviado a ${name}`)
    else {
      // Con el negocio del borrador, no el elegido ahora: pudo cambiar durante el envío.
      setHeld(item.client_id, (old) => [{ id, item, outcome }, ...old.filter((h) => h.id !== id)])
      toast.error(`${PROBLEM[outcome.kind].title}: ${name}`)
    }
    qc.invalidateQueries({ queryKey: ['pending-outreach', item.client_id] })
  }

  return (
    <motion.div className="workspace-page" initial="hidden" animate="show" variants={rise}>
      <motion.div variants={fade}>
        <WorkspaceHero eyebrow="Revisión humana" title="Por aprobar"
          description="Lo que los agentes redactaron trabajando solos. Nada sale sin tu aprobación: revisa, edita si hace falta y aprueba. Lo más antiguo va primero."
          icon={CheckCheck}
          aside={{ label: 'Borradores pendientes', value: items.length.toLocaleString('es-CL'), detail: 'Esperando tu revisión' }} />
      </motion.div>
      <section className="workspace-section max-w-2xl">
        <WorkspaceSectionHeading eyebrow="Bandeja" title="Borradores para revisar"
          description="Abre cada mensaje, ajusta el texto si hace falta y decide qué enviar." />
      {held.length > 0 && (
        <div className="mb-6 space-y-3">
          <Eyebrow>{held.length} con problemas</Eyebrow>
          {held.map(({ id, item, outcome }) => (
            <HeldCard key={id} item={item} outcome={outcome}
              onDismiss={() => setHeld(item.client_id, (old) => old.filter((h) => h.id !== id))} />
          ))}
        </div>
      )}
      {items.length === 0 ? (
        <motion.div variants={fade}>
          <Card className="p-8 text-center">
            <CheckCheck size={22} className="text-pewter mx-auto mb-2" />
            <p className="text-sm font-medium text-zinc-800">{held.length ? 'No quedan borradores por revisar.' : 'Todo despachado.'}</p>
            <p className="text-xs text-pewter mt-1">
              No hay borradores esperando. Cuando una corrida automática redacte algo, aparecerá aquí.
            </p>
          </Card>
        </motion.div>
      ) : (
        <motion.div className="space-y-3" variants={stagger()} initial="hidden" animate="show">
          <motion.div variants={fade}>
            <Eyebrow>{items.length} esperando</Eyebrow>
          </motion.div>
          {items.map((item) => (
            <motion.div key={draftKey(item)} variants={surface}>
              <DraftCard item={item} onDone={done} />
            </motion.div>
          ))}
        </motion.div>
      )}
      </section>
    </motion.div>
  )
}
