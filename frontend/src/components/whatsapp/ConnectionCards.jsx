import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { toast } from 'sonner'
import { MessageCircle, CheckCircle2, WifiOff, AlertCircle, Copy, Check, Cpu } from 'lucide-react'
import { api } from '../../lib/api'
import { Card, Button, Badge, SectionTitle } from '../ui'
import { useClientLabel } from '../../lib/clientLabels'
import { backupText, whatsappEngine } from '../../lib/motor-whatsapp'

/* Estado del canal: puente web (un número vinculado por QR) o Meta Cloud API.
   Movidas sin cambios desde pages/Whatsapp.jsx. */

/* Qué motor contesta. Solo informa: se elige en zero/config.py (WHATSAPP_ENGINE), no aquí.
   Un fallo de /api/config se ve como «sin dato», nunca como un motor supuesto. */
function EngineInfo({ cfg, client }) {
  const engine = whatsappEngine(cfg?.whatsapp_engine, client)
  return (
    <div className="text-xs text-zinc-500 bg-zinc-50 rounded-xl px-3 py-2 mb-2">
      <div className="flex items-center justify-between gap-2">
        <span>Motor que responde</span>
        {engine?.model ? (
          <span className="text-gold-deep font-medium flex items-center gap-1 min-w-0">
            <Cpu size={13} className="shrink-0" />
            <span className="truncate">{engine.model}</span>
            <span className="text-zinc-400 font-normal shrink-0">· {engine.where}</span>
          </span>
        ) : <span className="font-medium">{engine?.own ? 'Propio de este agente' : 'Sin dato'}</span>}
      </div>
      <div className="text-[11px] text-zinc-400 mt-1">
        {engine?.model ? backupText(engine)
          : engine?.own ? 'Este negocio usa un agente a medida; el servidor todavía no informa qué motor usa.'
          : 'El servidor no informó qué motor está activo.'}
      </div>
    </div>
  )
}

/* Estado de la conexión por el puente web (WhatsApp Business vinculado). */
export function WebStatusCard({ cfg, client, profile }) {
  const clientLabel = useClientLabel()
  const status = useQuery({
    queryKey: ['whatsapp-web-status', client],
    queryFn: () => api.whatsappWebStatus(client),
    refetchInterval: 5000,
    retry: false,
  })
  const ready = status.data?.state === 'ready'
  const expectedNumber = profile?.whatsapp_number || (client === 'zeroai' ? '56964537891' : '')
  const numberMatches = ready && expectedNumber && status.data?.account === expectedNumber
  return (
    <Card className="p-6">
      <div className="flex items-center justify-between gap-3">
        <SectionTitle className="flex items-center gap-2">
          <MessageCircle size={18} className="text-[#16a34a]" /> WhatsApp Business
        </SectionTitle>
        <Badge color={numberMatches && cfg.outbox_live ? '#16a34a' : '#b45309'}>
          {numberMatches && cfg.outbox_live ? 'Número conectado' : 'Conexión pendiente'}
        </Badge>
      </div>
      {status.isError && <p className="text-sm text-rose-600 mt-3">{status.error.message}</p>}
      {status.data?.state === 'scan_qr' && status.data.qr && (
        <div className="mt-4 space-y-2">
          <p className="text-sm text-zinc-600">En tu teléfono: WhatsApp Business → Settings → Linked devices → Link a device. Escanea este QR.</p>
          <img src={status.data.qr} alt="QR para vincular WhatsApp Business" className="w-64 h-64 bg-white p-2 rounded-xl" />
        </div>
      )}
      {ready && <p className="text-sm text-zinc-600 mt-3">Número vinculado: {status.data.account || 'WhatsApp Business'}.</p>}
      {ready && <div className="mt-3"><EngineInfo cfg={cfg} client={client} /></div>}
      {ready && !numberMatches && <p className="text-xs text-amber-700 mt-2">El número conectado no coincide con el guardado para {clientLabel(client)}. Las respuestas automáticas no saldrán hasta corregirlo.</p>}
      {ready && <p className="text-xs text-amber-700 mt-2">Esta conexión corresponde a un solo número; cambiar la empresa en el dashboard no cambia el destinatario de los mensajes entrantes.</p>}
      {!ready && status.data?.state !== 'scan_qr' && <p className="text-sm text-zinc-600 mt-3">Estado: {status.data?.state || 'consultando…'}</p>}
      {status.data?.error && <p className="text-xs text-rose-600 mt-2">{status.data.error}</p>}
      <p className="text-xs text-zinc-500 mt-3">El servicio funciona en esta computadora. Debe permanecer encendida para recibir y responder mensajes.</p>
    </Card>
  )
}

/* Estado de la conexión con Meta WhatsApp Cloud API. */
export function StatusCard({ cfg, client, webhookReady, webhookUrl }) {
  const clientLabel = useClientLabel()
  const [copied, setCopied] = useState(false)
  const [probe, setProbe] = useState(null) // null | { ok: true, data } | { ok: false, error }
  const [busy, setBusy] = useState(false)
  const copy = () => {
    navigator.clipboard?.writeText(webhookUrl)
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }
  const testConnection = async () => {
    setBusy(true)
    try {
      const data = await api.whatsappStatus(client)
      setProbe({ ok: true, data })
      if (data.cloud_api_ready) toast.success('Número conectado a Cloud API')
      else toast.warning('El número aún no está conectado a Cloud API')
    } catch (e) {
      setProbe({ ok: false, error: e.message })
      toast.error('Conexión falló: ' + e.message)
    } finally { setBusy(false) }
  }
  return (
    <Card className="p-6">
      <div className="flex items-center justify-between">
        <SectionTitle className="flex items-center gap-2">
          <MessageCircle size={18} className="text-[#16a34a]" /> Conexión con Meta
        </SectionTitle>
        <Badge color={probe?.data?.cloud_api_ready && cfg?.outbox_live && webhookReady ? '#16a34a' : '#b45309'} className="inline-flex items-center gap-1">
          <CheckCircle2 size={12} /> {probe?.data?.cloud_api_ready && cfg?.outbox_live && webhookReady ? 'Listo para probar mensajes' : 'Configuración pendiente'}
        </Badge>
      </div>
      <div className="text-xs text-zinc-400 mt-0.5 mb-3">
        Token y Phone Number ID guardados. Prueba la conexión y completa el webhook para recibir mensajes.
      </div>

      <div className="flex items-center gap-2 mb-3">
        <Button variant="soft" onClick={testConnection} disabled={busy}>
          {busy ? 'Probando…' : 'Probar conexión'}
        </Button>
        {probe?.ok && (
          <span className="text-xs text-zinc-500 flex items-center gap-1.5 min-w-0">
            <CheckCircle2 size={13} className="text-[#16a34a] shrink-0" />
            <span className="truncate">
              {probe.data?.display_phone_number}
              {probe.data?.verified_name ? ` · ${probe.data.verified_name}` : ''}
            </span>
          </span>
        )}
      </div>
      {probe?.ok === false && (
        <div className="text-xs text-rose-600 mb-3 flex items-start gap-1.5 break-words">
          <AlertCircle size={13} className="mt-0.5 shrink-0" /> {probe.error}
        </div>
      )}
      {probe?.ok && !probe.data?.cloud_api_ready && (
        <div className="text-xs text-amber-800 bg-amber-50 rounded-xl px-3 py-2 mb-3">
          {probe.data?.is_on_biz_app
            ? 'El número está en WhatsApp Business, pero todavía no está conectado al agente. Para conservar ambos hay que completar el registro de coexistencia de Meta.'
            : `Meta indica ${probe.data?.status || 'sin conexión'} (${probe.data?.platform_type || 'sin plataforma'}). El agente todavía no puede recibir mensajes.`}
        </div>
      )}
      {!webhookReady && (
        <div className="text-xs text-amber-800 bg-amber-50 rounded-xl px-3 py-2 mb-3">
          Faltan el Verify token o el App Secret propios de {clientLabel(client)} en Configuración. Sin ellos Meta no puede validar el webhook.
        </div>
      )}

      <div className="rounded-xl bg-zinc-50 p-3 mb-3">
        <div className="text-xs font-medium text-zinc-600 mb-1">
          Webhook (configúralo en Meta for Developers → WhatsApp → Configuración)
        </div>
        <div className="flex items-center gap-2">
          <code className="flex-1 text-xs bg-white dark:bg-zinc-50 border border-zinc-200 rounded-lg px-2 py-1.5 break-all">{webhookUrl}</code>
          <Button variant="soft" onClick={copy} className="shrink-0">
            {copied ? <Check size={14} /> : <Copy size={14} />} {copied ? 'Copiado' : 'Copiar'}
          </Button>
        </div>
        <div className="text-[11px] text-zinc-400 mt-2">
          Usa como "Verify token" el mismo que guardaste en Configuración. En Meta suscribe también el campo "messages" de la cuenta de WhatsApp de {clientLabel(client)}.
        </div>
      </div>

      <EngineInfo cfg={cfg} client={client} />

      <div className="flex items-center justify-between text-xs text-zinc-500 bg-zinc-50 rounded-xl px-3 py-2">
        <span>Envío real (outbox)</span>
        {cfg?.outbox_live
          ? <span className="text-gold-deep font-medium flex items-center gap-1"><CheckCircle2 size={13} /> Activado — los mensajes se envían de verdad</span>
          : <span className="text-zinc-400 font-medium flex items-center gap-1"><WifiOff size={13} /> Mock — se simulan, no se envían</span>}
      </div>
    </Card>
  )
}
