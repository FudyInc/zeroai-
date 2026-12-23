import { useEffect, useMemo, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { RefreshCw } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '../../lib/api'
import { useClientLabel } from '../../lib/clientLabels'
import { openAttentionCases, showsAttentionQueue } from '../../lib/whatsapp-attention'
import WhatsAppShell from './WhatsAppShell'
import ChatList from './ChatList'
import ConversationPane from './ConversationPane'
import CustomerPanel from './CustomerPanel'
import Composer from './Composer'

const EMPTY = []
const digits = value => String(value || '').replace(/\D/g, '')

// Un lead del CRM corresponde a un chat solo si su teléfono, en dígitos, es EXACTAMENTE
// el número del chat (@c.us, que siempre trae código de país). Nada de sufijos: un
// teléfono corto coincidiría con números de otra gente. Los @lid y los grupos no traen
// número, y si dos leads comparten el número no se elige uno: sin certeza, sin ficha.
function leadForChat(leads, chatId) {
  if (!String(chatId || '').endsWith('@c.us')) return null
  const number = digits(chatId.split('@')[0])
  if (number.length < 9) return null
  const matches = leads.filter(lead => digits(lead?.phone) === number)
  return matches.length === 1 ? matches[0] : null
}

/* Bandeja de WhatsApp Web conectada a los datos reales: estado del puente y QR,
   chats, mensajes, tomar/soltar chat y respuesta del equipo. La presentación vive
   en los componentes de esta carpeta; aquí solo se consulta y se decide qué mostrar. */
export default function WhatsAppInbox({ client, expectedNumber, responseMode, leads = EMPTY }) {
  const clientLabel = useClientLabel()
  const location = useLocation()
  const nav = useNavigate()
  const qc = useQueryClient()
  const [selected, setSelected] = useState('')
  const [draft, setDraft] = useState('')
  const selectedRef = useRef('')
  selectedRef.current = selected
  useEffect(() => { setSelected(''); setDraft('') }, [client])
  useEffect(() => { setDraft('') }, [selected])
  // "Abrir chat" desde el aviso global llega como location.state. Se consume una
  // sola vez y se borra del historial: si no, atrás/adelante o F5 reabrirían el
  // chat. Si el aviso era de otro negocio, no se selecciona un chat ajeno.
  useEffect(() => {
    const wanted = location.state?.waChat
    if (!wanted) return
    if (!location.state.client || location.state.client === client) setSelected(wanted)
    nav(location.pathname + location.search, { replace: true, state: null })
  }, [location.key])   // eslint-disable-line react-hooks/exhaustive-deps

  const status = useQuery({ queryKey: ['whatsapp-web-status', client], queryFn: () => api.whatsappWebStatus(client), refetchInterval: 5000, retry: false })
  const ready = status.data?.state === 'ready' && !!expectedNumber && status.data.account === expectedNumber
  // Mismas claves que WhatsAppAttentionWatcher: una sola consulta compartida.
  const chats = useQuery({ queryKey: ['whatsapp-web-chats', client], queryFn: () => api.whatsappWebChats(client), enabled: ready, refetchInterval: 10000, retry: false })
  const attention = useQuery({
    queryKey: ['whatsapp-attention', client], queryFn: () => api.whatsappAttention(client),
    enabled: showsAttentionQueue(client), refetchInterval: 30000, retry: false,
  })
  const messages = useQuery({ queryKey: ['whatsapp-web-messages', client, selected], queryFn: () => api.whatsappWebMessages(client, selected), enabled: ready && !!selected, refetchInterval: 5000, retry: false })

  const refreshChat = (chatId = selected) => {
    qc.invalidateQueries({ queryKey: ['whatsapp-web-messages', client, chatId] })
    qc.invalidateQueries({ queryKey: ['whatsapp-web-chats', client] })
  }
  const send = useMutation({
    mutationFn: ({ chatId, text }) => api.whatsappWebReply(client, chatId, text),
    onSuccess: (data, { chatId }) => {
      if (selectedRef.current === chatId) setDraft('')
      // Sin confirmación de WhatsApp el mensaje pudo salir: avisar, no reintentar.
      if (data?.confirmed === false) toast.warning(data.warning || 'WhatsApp no confirmó el envío. Revisa el chat antes de reenviar.')
      refreshChat(chatId)
    },
    onError: error => toast.error('No se pudo enviar: ' + error.message),
  })
  const handoff = useMutation({
    mutationFn: active => api.whatsappWebHandoff(client, selected, active),
    onSuccess: (_data, active) => {
      refreshChat()
      toast.success(active ? 'Chat asignado al equipo' :
        responseMode === 'manual' ? 'Derivación cerrada; el negocio sigue en modo manual' :
        'Agente reactivado para este chat')
    },
    onError: error => toast.error('No se pudo cambiar la atención: ' + error.message),
  })

  const allChats = chats.data?.chats || EMPTY
  const attentionItems = attention.data?.items || EMPTY
  const listed = allChats.find(chat => chat.id === selected)
  const current = selected ? { ...(listed || { id: selected }), ...(messages.data?.chat || {}) } : null
  const activeHandoff = messages.data ? messages.data.handoff : listed?.handoff
  // Sin mensajes cargados y sin el chat en la lista no se sabe si está en pausa.
  const handoffUnknown = !!selected && !messages.data && !listed
  const order = useMemo(() => openAttentionCases(attentionItems).find(item => item.chat_id === selected) || null, [attentionItems, selected])
  const lead = useMemo(() => leadForChat(leads, selected), [leads, selected])
  const unread = allChats.filter(chat => chat.unreadCount > 0).length
  const busy = status.isFetching || chats.isFetching || messages.isFetching

  const conversationEmpty = messages.isLoading ? 'Cargando conversación…'
    : messages.isError ? 'No se pudo cargar la conversación: ' + messages.error.message : ''
  const listEmpty = chats.isLoading ? 'Cargando chats…'
    : chats.isError ? 'No se pudieron cargar los chats: ' + chats.error.message : ''

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3 text-sm text-fg-muted">
        <p>Bandeja del número asignado a {clientLabel(client)}{ready && <> · <span className="tabular-nums">{allChats.length}</span> conversaciones · <span className="tabular-nums">{unread}</span> sin leer</>}</p>
        <button type="button" className="focus-ring hairline inline-flex items-center gap-2 rounded-control px-3 py-1.5 text-xs font-semibold text-fg hover:bg-(--glass-bg-strong) disabled:opacity-60"
          title="Actualizar chats" disabled={busy}
          onClick={() => { status.refetch(); if (ready) chats.refetch(); if (selected && ready) messages.refetch() }}>
          <RefreshCw size={14} aria-hidden="true" className={busy ? 'animate-spin' : ''} /> Actualizar
        </button>
      </div>

      {status.isError && <p role="alert" className="glass rounded-panel px-4 py-3 text-sm text-fg">{status.error.message}. Revisa la conexión de WhatsApp Web.</p>}
      {status.data?.state === 'ready' && !ready && <p role="alert" className="glass rounded-panel px-4 py-3 text-sm text-fg">El número conectado no coincide con el asignado a {clientLabel(client)}. La bandeja queda bloqueada para evitar responder desde otra empresa.</p>}
      {status.data?.state === 'scan_qr' && status.data.qr && (
        <div className="glass panel flex flex-wrap items-center gap-5 text-sm text-fg-muted">
          <img src={status.data.qr} alt="Código QR para vincular WhatsApp Web" className="size-44 rounded-control bg-white p-2" />
          <p className="max-w-sm">En el teléfono, abre WhatsApp → Dispositivos vinculados → Vincular dispositivo y escanea el código.</p>
        </div>
      )}
      {!status.isError && !ready && status.data?.state !== 'scan_qr' && status.data?.state !== 'ready' && (
        <p className="glass rounded-panel px-4 py-3 text-sm text-fg-muted">Estado de conexión: {status.data?.state || 'consultando…'}{status.data?.error ? ` · ${status.data.error}` : ''}</p>
      )}

      {ready && (
        <div id="wa-bandeja-panel" className="flex h-[calc(100dvh-6.5rem)] min-h-[520px] max-h-[880px] scroll-mt-[5.5rem]">
          <WhatsAppShell
            inbox={<ChatList chats={allChats} selectedId={selected} onSelect={setSelected}
              attentionItems={attentionItems} responseMode={responseMode} emptyReason={listEmpty} />}
            conversation={
              <ConversationPane chat={current} messages={messages.data?.messages || EMPTY} handoff={activeHandoff}
                responseMode={handoffUnknown ? undefined : responseMode} attention={Boolean(order)} emptyReason={conversationEmpty}
                loadPhoto={(messageId, signal) => api.whatsappWebPhoto(client, selected, messageId, signal)}
                onTake={() => handoff.mutate(true)} onRelease={() => handoff.mutate(false)}
                actionDisabledReason={handoff.isPending ? 'Cambiando la atención…' : handoffUnknown ? 'Estado de atención sin confirmar: espera a que cargue la conversación.' : ''}>
                <Composer value={draft} onChange={setDraft} sending={send.isPending}
                  disabledReason={messages.isError ? 'No se puede responder mientras la conversación no carga.' : ''}
                  onSend={text => send.mutate({ chatId: selected, text })} />
              </ConversationPane>
            }
            customer={<CustomerPanel chat={current} lead={lead} order={order}
              emptyReason="Selecciona un chat para ver su ficha." />}
          />
        </div>
      )}
    </div>
  )
}
