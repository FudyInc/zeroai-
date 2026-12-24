import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { MessageSquareText, CheckCheck, ExternalLink, ChevronDown, Send, Lightbulb, X } from 'lucide-react'
import { api } from '../lib/api'
import { attentionGroups, timeAgo } from '../lib/whatsapp-attention'
import { errorText } from '../lib/util'
import { Card, Button, Badge, Select, Skeleton, Textarea } from './ui'

/* Módulo «Atención»: lo que el agente no pudo resolver. Solo lo ve el equipo.
   Un caso se cierra de tres maneras: respondiendo (se envía al cliente y el agente
   lo aprende), enseñando un sinónimo, o descartándolo / marcándolo atendido. */

const TYPE = {
  pregunta: { label: 'Pregunta', color: '#b45309' },
  pedido: { label: 'Pedido', color: '#0f766e' },
  evento: { label: 'Mensaje por revisar', color: '#b45309' },
}
const OTHER = { label: 'Sin clasificar', color: '#b45309' }

const GROUPS = [
  { key: 'waiting', id: 'wa-esperando', title: 'Cliente esperando', sub: 'Pedidos y mensajes que nadie ha atendido.', none: 'Ningún cliente esperando.' },
  { key: 'questions', id: 'wa-preguntas', title: 'Preguntas por enseñar', sub: 'El agente no supo responderlas. Al contestar, las aprende.', none: 'Sin preguntas por enseñar.' },
]

export default function AttentionCard({ client }) {
  const qc = useQueryClient()
  const nav = useNavigate()
  const [showLearned, setShowLearned] = useState(false)
  const attn = useQuery({
    queryKey: ['whatsapp-attention', client, 'all'], queryFn: () => api.whatsappAttention(client, true),
    enabled: !!client, refetchInterval: 30000, retry: false,
  })
  const refresh = () => qc.invalidateQueries({ queryKey: ['whatsapp-attention', client] })

  const openChat = (chatId) => {
    // La página WhatsApp abre la pestaña y hace el scroll cuando el ancla es visible.
    nav('/whatsapp?tab=bandeja#wa-bandeja', { state: { waChat: chatId, client } })
  }

  if (attn.isLoading) return <Skeleton className="h-40" />
  // Con datos a mano no se reemplaza la lista: se perdería la respuesta a medio escribir.
  if (attn.isError && !attn.data) return (
    <Card className="wa-attn-empty">
      <p>No se pudo cargar la atención pendiente: {attn.error?.message || 'error desconocido'}.</p>
      <Button variant="soft" onClick={() => attn.refetch()}>Reintentar</Button>
    </Card>
  )

  const items = attn.data?.items || []
  const options = attn.data?.options || []
  const groups = attentionGroups(items)
  const learned = items.filter((i) => i.estado === 'resuelta' || (i.tipo === 'evento' && i.estado === 'descartada'))

  return (
    <div className="wa-attn">
      {attn.isError && (
        <Card role="alert" className="wa-attn-empty">
          <p>No se pudo actualizar ({errorText(attn.error)}). Estos son los últimos casos recibidos.</p>
          <Button variant="soft" onClick={() => attn.refetch()}>Reintentar</Button>
        </Card>
      )}
      {GROUPS.map(({ key, id, title, sub, none }) => (
        <section key={key} id={id} aria-labelledby={id + '-t'} className="wa-attn-group">
          <header>
            <h3 id={id + '-t'}>{title} <span>{groups[key].length}</span></h3>
            <p>{sub}</p>
          </header>
          {groups[key].length === 0 ? (
            <Card className="wa-attn-empty"><CheckCheck size={20} /><p>{none}</p></Card>
          ) : (
            <div className="wa-attn-list">
              {groups[key].map((item) => (
                <CaseRow key={item.clave} item={item} client={client} options={options} linear={!!attn.data?.linear} onDone={refresh} onOpenChat={openChat} />
              ))}
            </div>
          )}
        </section>
      ))}

      {learned.length > 0 && (
        <div className="wa-attn-learned">
          <Button variant="ghost" type="button" className="wa-attn-learned-toggle" aria-expanded={showLearned} onClick={() => setShowLearned((v) => !v)}>
            <ChevronDown size={15} className={showLearned ? 'is-open' : ''} /> Resueltas y cerradas ({learned.length})
          </Button>
          {showLearned && (
            <ul>
              {learned.map((item) => (
                <li key={item.clave}>
                  <q>{item.pregunta}</q>
                  <span className="wa-attn-arrow" aria-hidden="true">→</span>
                  {item.estado === 'descartada' ? <em>{item.tipo === 'evento' ? 'Caso cerrado' : 'Descartada'}</em>
                    : item.equivale ? <span>equivale a «{item.equivale}»</span>
                    : <span>{item.respuesta || 'Atendida'}</span>}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  )
}

function CaseRow({ item, client, options, linear, onDone, onOpenChat }) {
  const [text, setText] = useState('')
  const [option, setOption] = useState('')
  const isEvent = item.tipo === 'evento'
  // Igual que el servidor (zero/attention.py): lo que no es pedido ni evento se aprende al responder.
  const isQuestion = !isEvent && item.tipo !== 'pedido'
  const type = TYPE[item.tipo] || OTHER
  const who = item.contacto || 'el cliente'

  const answer = useMutation({
    mutationFn: () => api.answerAttention(client, item.clave, text.trim()),
    onSuccess: (r) => {
      const to = r?.sent_count > 1 ? `${r.sent_count} clientes que esperaban` : who
      if (!r?.sent) toast.warning(r?.learned ? 'Respuesta aprendida, pero no se envió' : 'Caso cerrado, pero no se envió',
        { description: 'El caso no tiene un chat asociado; escríbele al cliente por tu cuenta.' })
      else toast.success(r.learned ? `Respuesta enviada a ${to} y aprendida` : `Respuesta enviada a ${who}`)
      setText('')
      onDone()
    },
    onError: (e) => toast.error('No se pudo enviar: ' + e.message),
  })
  const alias = useMutation({
    mutationFn: () => api.aliasAttention(client, item.clave, option),
    onSuccess: () => { toast.success('Sinónimo enseñado: el agente ya lo entiende'); setOption(''); onDone() },
    onError: (e) => toast.error('No se pudo enseñar el sinónimo: ' + e.message),
  })
  const dismiss = useMutation({
    mutationFn: () => api.dismissAttention(client, item.clave),
    onSuccess: () => { toast.success(isEvent ? 'Caso cerrado' : isQuestion ? 'Caso descartado' : 'Caso marcado como atendido'); onDone() },
    onError: (e) => toast.error('No se pudo actualizar el caso: ' + e.message),
  })
  const toLinear = useMutation({
    mutationFn: () => api.sendAttentionToLinear(client, item.clave),
    onSuccess: (r) => { toast.success(`${r.identifier}: ${r.accion === 'creado' ? 'enviado a Linear' : 'actualizado en Linear'}`); onDone() },
    onError: (e) => toast.error('No se pudo enviar a Linear: ' + e.message),
  })
  const busy = answer.isPending || alias.isPending || dismiss.isPending || toLinear.isPending

  return (
    <Card className="wa-attn-case">
      <div className="wa-attn-head">
        <Badge color={type.color}>{type.label}</Badge>
        {item.tipo === 'pedido'
          ? <span className="wa-attn-repeat">{item.n_clientes} {item.n_clientes === 1 ? 'cliente distinto' : 'clientes distintos'}</span>
          : item.veces > 1 && <span className="wa-attn-repeat">Se repitió {item.veces} veces</span>}
        {item.tipo === 'pedido' && item.linear_url?.startsWith('https://linear.app/') && (
          <a className="wa-attn-repeat" href={item.linear_url} target="_blank" rel="noopener noreferrer">
            {item.linear_identifier} <ExternalLink size={12} />
          </a>
        )}
        {item.tipo === 'pedido' && (
          <span title={linear ? undefined : 'Falta LINEAR_API_KEY'}>
            <Button variant="soft" disabled={busy || !linear} onClick={() => toLinear.mutate()}>
              {item.linear_url ? 'Actualizar en Linear' : 'Enviar a Linear'}
            </Button>
          </span>
        )}
        <span className="wa-attn-when">{[item.contacto, timeAgo(item.ultima)].filter(Boolean).join(' · ')}</span>
        {item.chat_id && (
          <Button variant="soft" className="wa-attn-open" onClick={() => onOpenChat(item.chat_id)}>
            <MessageSquareText size={14} /> Abrir chat
          </Button>
        )}
      </div>
      <blockquote className="wa-attn-question">«{item.pregunta}»</blockquote>
      {item.reason && <p className="wa-attn-reason">{item.reason}</p>}

      <div className="wa-attn-actions">
        {!isEvent && <>
        <label className="wa-attn-label" htmlFor={`wa-attn-r-${item.clave}`}>
          {item.chat_id ? `Respuesta para ${who}` : 'Respuesta (este caso no tiene chat asociado)'}
        </label>
        <Textarea className="field-sizing-fixed resize-y" id={`wa-attn-r-${item.clave}`} rows={3} value={text} onChange={(e) => setText(e.target.value)}
          placeholder="Escribe cómo debería responder el agente…" disabled={busy} />
        <div className="wa-attn-buttons">
          <Button disabled={!text.trim() || busy} onClick={() => answer.mutate()}>
            <Send size={14} /> {answer.isPending ? 'Enviando…' : isQuestion ? 'Enviar y enseñar' : 'Enviar al cliente'}
          </Button>
        </div>
        </>}
        <div className="wa-attn-buttons">
          <Button variant="ghost" disabled={busy} onClick={() => dismiss.mutate()}>
            <X size={14} /> {isEvent ? 'Cerrar caso' : isQuestion ? 'Descartar' : 'Marcar atendido'}
          </Button>
        </div>
        {isQuestion && options.length > 0 && (
          <div className="wa-attn-alias">
            <label className="wa-attn-label" htmlFor={`wa-attn-o-${item.clave}`}>Equivale a…</label>
            <div>
              <Select id={`wa-attn-o-${item.clave}`} value={option} onChange={(e) => setOption(e.target.value)} disabled={busy}>
                <option value="">Elige una opción del flujo</option>
                {options.map((g) => (
                  <optgroup key={g.pregunta} label={g.pregunta}>
                    {g.opciones.map((o) => <option key={o} value={o}>{o}</option>)}
                  </optgroup>
                ))}
              </Select>
              <Button variant="soft" disabled={!option || busy} onClick={() => alias.mutate()}>
                <Lightbulb size={14} /> Enseñar sinónimo
              </Button>
            </div>
          </div>
        )}
      </div>
    </Card>
  )
}
