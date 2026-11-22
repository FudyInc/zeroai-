import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { motion } from 'framer-motion'
import { Linkedin, Clock, Radio } from 'lucide-react'
import { api } from '../lib/api'
import { repliedRecently } from '../lib/util'
import ChannelIcon from '../components/ChannelIcon'
import { Card } from '../components/ui'
import InstagramLeadsPanel, { useInstagramStatus } from '../components/InstagramLeadsPanel'
import { useApp } from '../App'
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

// Estado de un canal cuya fuente falló o aún no tiene datos: no se afirma nada.
const UNKNOWN = { t: 'Sin estado', tone: 'soon' }

export default function Agentes() {
  const { client, scoped } = useApp()
  // El operador (scoped) solo ve el panel de Instagram: las demás consultas
  // darían 403 para su rol, así que ni se disparan.
  if (scoped) return <InstagramLeadsPanel client={client} />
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

  const igStatus = igQ.isError ? UNKNOWN : !ig ? { t: '…', tone: 'soon' }
    : !ig.connected ? { t: 'Meta no conectado', tone: 'warn' }
    : ig.lead_form_ids.length === 0 ? { t: 'Sin formularios', tone: 'warn' }
    : { t: 'Conectado', tone: 'ok' }

  const agents = [
    {
      key: 'ig', name: 'Instagram · Formularios (Lead Ads)', branded: true, chip: 'bg-white border border-zinc-200',
      desc: 'Importa los leads de los formularios de tus anuncios. Los DMs en frío siguen no siendo viables (la plataforma los bloquea).',
      status: igStatus,
      onClick: () => setIgOpen((o) => !o), activity: null,
    },
    {
      key: 'email', name: 'Email', branded: true, chip: 'bg-white border border-zinc-200',
      desc: 'Envía un pitch con demo a un prospecto y los seguimientos por correo.',
      status: !integrations ? UNKNOWN : integrations.email ? { t: 'Conectado', tone: 'ok' } : { t: 'Configurar', tone: 'warn' },
      onClick: () => nav(integrations?.email ? '/vender' : '/config'),
      activity: activityLine(emailReplied),
    },
    {
      key: 'call', name: 'Llamadas', branded: true, chip: '',
      desc: 'Llama con un agente de voz (Fernanda) por teléfono.',
      status: !integrations ? UNKNOWN : integrations.vapi ? { t: 'Conectado', tone: 'ok' } : { t: 'Configurar', tone: 'warn' },
      onClick: () => nav('/llamadas'),
      activity: null,
    },
    {
      key: 'wa', name: 'WhatsApp', branded: true, chip: 'bg-white border border-zinc-200',
      desc: 'Configura el agente, vincula WhatsApp Web y revisa o responde sus chats.',
      status: !integrations || (integrations.whatsapp_provider === 'web' && (cfgQ.isError || readinessQ.isError)) ? UNKNOWN : ((integrations?.whatsapp_provider === 'web' && cfg?.whatsapp && whatsappAssigned) ||
               (integrations?.whatsapp_provider === 'meta' && integrations?.whatsapp_cloud))
        ? { t: 'Número asignado', tone: 'ok' } : { t: 'Configurar / probar', tone: 'warn' },
      onClick: () => nav('/whatsapp'),
      activity: activityLine(waReplied),
    },
    {
      key: 'li', name: 'LinkedIn', icon: Linkedin, chip: 'bg-pewter/15 text-pewter',
      desc: 'Automatizar mensajes rompe sus términos (riesgo de baneo).',
      status: { t: 'No viable (ToS)', tone: 'bad' },
      onClick: null, disabled: true, activity: null,
    },
  ]
  // Cuántos canales están operativos de verdad, no cuántos existen: el "4" fijo se leía
  // como "4 funcionando" aunque solo uno estuviera conectado.
  const usable = agents.filter((a) => !a.disabled)
  const connected = usable.filter((a) => a.status?.tone === 'ok').length
  // Mientras cargan los estados, un "0 de 4" sería un dato falso que luego salta.
  // Si alguna fuente falló, el total no se puede afirmar: se muestra "—" con el motivo.
  const failedQs = [igQ, cfgQ, integrationsQ, readinessQ].filter((q) => q.isError)
  const statusUnknown = usable.some((a) => a.status === UNKNOWN)
  const statusLoading = igQ.isLoading || cfgQ.isLoading || integrationsQ.isLoading || readinessQ.isLoading

  return (
    <motion.div className="workspace-page" initial="hidden" animate="show" variants={rise}>
      <motion.div variants={surface}>
        <WorkspaceHero eyebrow="Canales de contacto" title="Agentes"
          description="Un agente por canal, todos con el mismo cerebro. Elige un canal para configurarlo o revisar su estado."
          icon={Radio} aside={{ label: 'Canales conectados', value: statusLoading || statusUnknown ? '—' : `${connected} de ${usable.length}`, detail: statusUnknown ? 'No se pudo leer el estado de todos los canales' : 'Instagram, email, llamadas y WhatsApp' }} />
      </motion.div>
      {statusUnknown && failedQs.length > 0 && (
        <motion.div variants={fade}>
          <Card className="p-4 text-sm text-rose-600">
          No se pudo cargar el estado real de algunos canales; esos aparecen como «Sin estado». <button className="underline" onClick={() => failedQs.forEach((q) => q.refetch())}>Reintentar</button>
          </Card>
        </motion.div>
      )}
      <section className="workspace-section">
        <WorkspaceSectionHeading eyebrow="01 / Operación" title="Elige un canal"
          description="Consulta su conexión, actividad reciente y configuración." />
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
