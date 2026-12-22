import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { motion } from 'framer-motion'
import { Linkedin, Clock, Radio } from 'lucide-react'
import { api } from '../lib/api'
import { errorText, repliedRecently } from '../lib/util'
import ChannelIcon from '../components/ChannelIcon'
import { Button, Card } from '../components/ui'
import InstagramLeadsPanel, { useInstagramStatus } from '../components/InstagramLeadsPanel'
import { useApp } from '../App'
import { NoClient } from './Dashboard'
import { rise, fade, surface, stagger } from '../lib/motion'
import { WorkspaceHero, WorkspaceSectionHeading } from '../components/WorkspaceHero'

/* Vista general de los canales de contacto — el punto de entrada para elegir
   por dónde llega el agente al lead. La configuración a fondo del agente de
   WhatsApp (ficha de la empresa, precios, quién atiende, desplegar) vive
   DENTRO de la card de WhatsApp de abajo — es 100% específica de ese canal
   (el único con conversación de ida y vuelta hoy), no de "agentes" en
   general, así que no tiene sentido como paso genérico acá. */

const TONES = {
  ok: 'text-gold-deep bg-champagne/30',
  warn: 'text-amber-700 bg-amber-50',
  soon: 'text-pewter bg-pewter/10',
  bad: 'text-rose-600 bg-rose-50',
}

export default function Agentes() {
  const { client, scoped } = useApp()
  // El operador (scoped) solo ve el panel de Instagram: las demás consultas
  // darían 403 para su rol, así que ni se disparan.
  if (scoped) return <InstagramLeadsPanel client={client} />
  if (!client) return <NoClient />
  return <AgentesGeneral client={client} />
}

function AgentesGeneral({ client }) {
  const [igOpen, setIgOpen] = useState(false)
  const igQ = useInstagramStatus(client)
  const ig = igQ.data
  const cfgQ = useQuery({ queryKey: ['config'], queryFn: api.config })
  const cfg = cfgQ.data
  const integrationsQ = useQuery({ queryKey: ['integrations', client], queryFn: () => api.clientIntegrations(client), enabled: !!client })
  const integrations = integrationsQ.data
  const readinessQ = useQuery({ queryKey: ['whatsapp-readiness', client], queryFn: () => api.whatsappReadiness(client), enabled: !!client })
  const whatsappAssigned = !!readinessQ.data?.number_bound
  const leadsQ = useQuery({
    queryKey: ['leads', client, 'agentes-activity'],
    queryFn: () => api.leads(client, { group: 'todos', limit: 50 }),
    enabled: !!client,
  })
  const nav = useNavigate()

  const leadRows = leadsQ.data?.leads
  const emailReplied = repliedRecently(leadRows, 'email')
  const waReplied = repliedRecently(leadRows, 'whatsapp')
  const activityLine = (n) => n != null && n > 0
    ? `${n} ${n === 1 ? 'lead respondió' : 'leads respondieron'} en 24h`
    : null

  // Mientras no se sepa el estado, no se afirma que falta configurar.
  const channelStatus = (queries, connected, yes, no) => queries.some((x) => x.isError) ? { t: 'Sin comprobar', tone: 'soon' }
    : queries.some((x) => x.isPending) ? { t: 'Consultando…', tone: 'soon' }
    : connected ? { t: yes, tone: 'ok' } : { t: no, tone: 'warn' }
  const igStatus = !ig ? { t: igQ.isError ? 'Sin comprobar' : 'Consultando…', tone: 'soon' }
    : !ig.connected ? { t: 'Meta no conectado', tone: 'warn' }
    : ig.lead_form_ids.length === 0 ? { t: 'Sin formularios', tone: 'warn' }
    : { t: 'Conectado', tone: 'ok' }

  const agents = [
    {
      key: 'ig', name: 'Formularios de Instagram', branded: true, chip: 'bg-white border border-zinc-200',
      desc: 'Trae a las personas que dejaron sus datos en tus anuncios.',
      status: igStatus,
      onClick: () => setIgOpen((o) => !o), activity: null,
    },
    {
      key: 'email', name: 'Correo', branded: true, chip: 'bg-white border border-zinc-200',
      desc: 'Escribe a posibles clientes y les hace seguimiento.',
      status: channelStatus([integrationsQ], integrations?.email, 'Conectado', 'Falta conectar'),
      onClick: () => nav(integrations && !integrations.email ? '/config?tab=conexiones' : '/vender'),
      activity: activityLine(emailReplied),
    },
    {
      key: 'call', name: 'Llamadas', branded: true, chip: '',
      desc: 'Fernanda, la agente de voz, llama por teléfono.',
      status: channelStatus([integrationsQ], integrations?.vapi, 'Conectado', 'Falta conectar'),
      onClick: () => nav('/llamadas'),
      activity: null,
    },
    {
      key: 'wa', name: 'WhatsApp', branded: true, chip: 'bg-white border border-zinc-200',
      desc: 'Responde a los clientes y deriva a una persona cuando hace falta.',
      status: channelStatus([integrationsQ, cfgQ, readinessQ],
        (integrations?.whatsapp_provider === 'web' && cfg?.whatsapp && whatsappAssigned) ||
        (integrations?.whatsapp_provider === 'meta' && integrations?.whatsapp_cloud), 'Número asignado', 'Falta configurar'),
      onClick: () => nav('/whatsapp'),
      activity: activityLine(waReplied),
    },
    {
      key: 'li', name: 'LinkedIn', icon: Linkedin, chip: 'bg-pewter/15 text-pewter',
      desc: 'No se usa: LinkedIn bloquea las cuentas que automatizan mensajes.',
      status: { t: 'No disponible', tone: 'bad' },
      onClick: null, disabled: true, activity: null,
    },
  ]
  // Cuántos canales están operativos de verdad, no cuántos existen: el "4" fijo se leía
  // como "4 funcionando" aunque solo uno estuviera conectado.
  const usable = agents.filter((a) => !a.disabled)
  const connected = usable.filter((a) => a.status?.tone === 'ok').length
  // Mientras cargan los estados, un "0 de 4" sería un dato falso que luego salta.
  const statusQueries = [igQ, cfgQ, integrationsQ, readinessQ]
  const statusLoading = statusQueries.some((x) => x.isLoading)
  const failed = statusQueries.filter((x) => x.isError)

  return (
    <motion.div className="workspace-page" initial="hidden" animate="show" variants={rise}>
      <motion.div variants={surface}>
        <WorkspaceHero eyebrow="Canales de contacto" title="Agentes"
          description="Los canales por donde se atiende a los clientes y se contacta a los nuevos."
          icon={Radio} aside={{ label: 'Canales conectados', value: statusLoading || failed.length ? '—' : `${connected} de ${usable.length}`, detail: failed.length ? 'Faltan estados por comprobar' : 'Instagram, correo, llamadas y WhatsApp' }} />
      </motion.div>
      {failed.length > 0 && (
        <motion.div variants={fade}>
          <Card role="alert" className="flex items-center justify-between gap-4 p-4 text-sm text-zinc-600">
            <span>No se pudo comprobar el estado de algunos canales. {errorText(failed[0].error)}</span>
            <Button variant="soft" onClick={() => failed.forEach((x) => x.refetch())}>Reintentar</Button>
          </Card>
        </motion.div>
      )}
      <section className="workspace-section">
        <WorkspaceSectionHeading title="Elige un canal"
          description="Ábrelo para usarlo o terminar de conectarlo." />
      <motion.div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5" variants={stagger()} initial="hidden" animate="show">
        {agents.map((a) => (
          <motion.div key={a.key} variants={surface}>
            <Card
              interactive={!a.disabled && !!a.onClick}
              onClick={a.disabled ? undefined : a.onClick}
              className={'p-6 h-full ' + (a.disabled ? 'opacity-60' : a.onClick ? 'cursor-pointer' : '')}
            >
              <div className="flex items-start justify-between">
                <div className={'w-11 h-11 rounded-xl grid place-items-center ' + a.chip}>
                  {a.branded ? <ChannelIcon channel={a.key} /> : <a.icon size={20} />}
                </div>
                <span className={'text-xs font-medium px-2 py-1 rounded-full ' + TONES[a.status.tone]}>{a.status.t}</span>
              </div>
              <div className="font-display font-bold tracking-tight text-brand mt-3">{a.name}</div>
              <div className="text-sm text-zinc-500 mt-1">{a.desc}</div>
              {a.activity && (
                <div className="flex items-center gap-1.5 text-xs font-medium text-gold-deep mt-3 pt-3 border-t border-zinc-100">
                  <Clock size={12} />{a.activity}
                </div>
              )}
            </Card>
          </motion.div>
        ))}
      </motion.div>
      {igOpen && <InstagramLeadsPanel client={client} />}
      </section>
    </motion.div>
  )
}
