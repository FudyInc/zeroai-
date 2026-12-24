import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { motion } from 'framer-motion'
import { Link } from 'react-router-dom'
import { Phone } from 'lucide-react'
import { api } from '../lib/api'
import { Card, Button, Input, Select, Skeleton } from '../components/ui'
import { WorkspaceHero, WorkspaceSectionHeading } from '../components/WorkspaceHero'
import { rise, fade } from '../lib/motion'
import { useApp } from '../App'
import { useClientLabel } from '../lib/clientLabels'
import { errorText } from '../lib/util'

export default function Llamadas() {
  const clientLabel = useClientLabel()
  const { client } = useApp()
  const agentsQ = useQuery({ queryKey: ['assistants', client], queryFn: () => api.assistants(client), enabled: !!client, retry: false })
  const numbersQ = useQuery({ queryKey: ['vapiNumbers', client], queryFn: () => api.vapiNumbers(client), enabled: !!client, retry: false })

  const [agent, setAgent] = useState('')
  const [num, setNum] = useState('')
  const [digits, setDigits] = useState('')
  const [msg, setMsg] = useState(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => { setAgent(''); setNum(''); setDigits(''); setMsg(null) }, [client])
  const header = <WorkspaceHero
    eyebrow="Canal de voz"
    title="Llamadas con IA"
    description="Elige un agente y un número de origen para iniciar una llamada desde el negocio."
    icon={Phone}
  />
  const sectionHeader = <WorkspaceSectionHeading
    eyebrow="Contacto telefónico"
    title="Iniciar llamada"
    description="Prueba primero con tu celular para comprobar la configuración del agente."
  />

  // Cargando (importante: sin esto, durante la carga mostraba 'No tienes agentes' en rojo).
  if (agentsQ.isLoading || numbersQ.isLoading) {
    return (
      <div className="workspace-page">
        {header}
        <section className="workspace-section">
          {sectionHeader}
          <Card className="p-6 w-full max-w-2xl space-y-3">
            <Skeleton className="h-5 w-44" />
            <Skeleton className="h-9 w-full" />
            <Skeleton className="h-9 w-full" />
            <Skeleton className="h-10 w-full" />
          </Card>
        </section>
      </div>
    )
  }

  // Solo se pide la clave cuando el servidor dice que falta; cualquier otro fallo se
  // cuenta como lo que es: no se pudo consultar.
  if (agentsQ.isError) {
    const sinClave = agentsQ.error?.message?.includes('no está configurado')
    return (
      <div className="workspace-page">
        {header}
        <section className="workspace-section">
          {sectionHeader}
          <Card className="p-6 w-full max-w-2xl">
            <div className="font-semibold mb-1">{sinClave ? 'Llamadas con IA' : 'No se pudieron consultar los agentes de voz'}</div>
            {sinClave ? (
              <div className="text-sm text-zinc-500 mb-3">
                Este canal usa <b>Vapi</b>. Conecta la clave de <b>{clientLabel(client)}</b> en Configuración para activarlo.
              </div>
            ) : <div className="text-sm text-zinc-500 mb-3 break-words">{errorText(agentsQ.error)}</div>}
            <div className="flex gap-3">
              {sinClave && <Link to="/config" className="text-gold-deep text-sm font-medium">Ir a Configuración →</Link>}
              <Button variant="ghost" size="sm" onClick={() => { agentsQ.refetch(); numbersQ.refetch() }} className="text-zinc-500">Reintentar</Button>
            </div>
          </Card>
        </section>
      </div>
    )
  }

  const agents = agentsQ.data || []
  const numbers = numbersQ.data || []
  // Sin esto, el botón queda clickeable con las listas vacías y dispara una
  // llamada al backend que ya sabemos que va a fallar (assistant_id/phone_id
  // undefined) — mejor no dejar iniciar la acción si falta configurar algo en Vapi.
  const missingSetup = !agents.length || !numbers.length
  const setupHint = numbersQ.isError ? 'No se pudieron consultar los números de origen. Reintenta antes de llamar.'
    : 'Configura al menos un agente y un número de origen en Vapi primero.'

  const call = async () => {
    if (missingSetup) { setMsg({ ok: false, t: setupHint }); return }
    const d = digits.replace(/\D/g, '')
    if (d.length !== 9) { setMsg({ ok: false, t: 'Escribe los 9 dígitos (el 9 + 8 más).' }); return }
    setBusy(true); setMsg(null)
    try {
      await api.call({ client, number: '+56' + d, assistant_id: agent || agents[0]?.id, phone_number_id: num || numbers[0]?.id })
      setMsg({ ok: true, t: 'Llamada iniciada a +56' + d + '. Te debería sonar el teléfono.' })
    } catch (e) { setMsg({ ok: false, t: e.message }) } finally { setBusy(false) }
  }

  return (
    <motion.div className="workspace-page" initial="hidden" animate="show" variants={rise}>
      <motion.div variants={fade}>{header}</motion.div>
      <section className="workspace-section">
        {sectionHeader}
        <Card className="p-6 w-full max-w-2xl space-y-4">

          <div>
            <label className="block text-xs text-zinc-500 mb-1">Agente de voz</label>
            {agents.length ? (
              <Select className="w-full" value={agent} onChange={(e) => setAgent(e.target.value)}>
                {agents.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
              </Select>
            ) : <div className="text-sm text-rose-600">No tienes agentes en Vapi.</div>}
          </div>

          <div>
            <label className="block text-xs text-zinc-500 mb-1">Número de origen</label>
            {numbersQ.isError ? (
              <div role="alert" className="text-sm text-rose-600 break-words">
                No se pudieron consultar los números: {errorText(numbersQ.error)}{' '}
                <Button variant="link" className="h-auto p-0 underline" onClick={() => numbersQ.refetch()}>Reintentar</Button>
              </div>
            ) : numbers.length ? (
              <Select className="w-full" value={num} onChange={(e) => setNum(e.target.value)}>
                {numbers.map((n) => <option key={n.id} value={n.id}>{n.number}</option>)}
              </Select>
            ) : <div className="text-sm text-rose-600">Este negocio aún no tiene número de origen habilitado en Vapi.</div>}
          </div>

          <div>
            <label className="block text-xs text-zinc-500 mb-1">Llamar a</label>
            <div className="flex flex-wrap sm:flex-nowrap gap-2">
              <span className="neu-pressed neu-control inline-flex items-center gap-1.5 px-3 py-2 text-sm whitespace-nowrap">🇨🇱 +56</span>
              <Input className="min-w-[120px] flex-1" inputMode="numeric" maxLength={11} placeholder="9 1234 5678" value={digits} onChange={(e) => setDigits(e.target.value)} />
              <Button variant="accent" onClick={call} disabled={busy || missingSetup}
                      title={missingSetup ? setupHint : undefined}>
                <Phone size={15} />{busy ? 'Llamando…' : 'Llamar'}
              </Button>
            </div>
          </div>

          {msg && <motion.div variants={fade} className={'text-sm ' + (msg.ok ? 'text-gold-deep' : 'text-rose-600')}>{msg.ok ? '✓ ' : ''}{msg.t}</motion.div>}
        </Card>
      </section>
    </motion.div>
  )
}
