import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { motion } from 'framer-motion'
import { Mail, Sparkles, Send } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '../lib/api'
import { errorText } from '../lib/util'
import { Card, Button, Input, Badge } from '../components/ui'
import { WorkspaceHero, WorkspaceSectionHeading } from '../components/WorkspaceHero'
import { Glow } from '../components/Glow'
import { useApp } from '../App'
import { NoClient } from './Dashboard'
import { rise, fade, surface } from '../lib/motion'
import { useClientLabel } from '../lib/clientLabels'

// Pon el mail de un prospecto → genera el pitch (editable) → envíalo por tu SMTP.
export default function Vender() {
  const clientLabel = useClientLabel()
  const { client, role } = useApp()
  // Las integraciones son de administración: a los demás roles el backend responde 403.
  const admin = !role || role === 'admin'
  const { data: integrations, error: integrationsError, refetch: retryIntegrations } = useQuery({ queryKey: ['integrations', client], queryFn: () => api.clientIntegrations(client), enabled: !!client && admin })
  const { data: emails = [] } = useQuery({ queryKey: ['usedEmails', client], queryFn: () => api.usedEmails(client), enabled: !!client })
  const qc = useQueryClient()
  const [to, setTo] = useState('')
  const [name, setName] = useState('')
  const [company, setCompany] = useState('')
  const [notes, setNotes] = useState('')
  const [subject, setSubject] = useState('')
  const [body, setBody] = useState('')
  const [busy, setBusy] = useState(false)
  const [genBusy, setGenBusy] = useState(false)
  const [mode, setMode] = useState(null)
  useEffect(() => {
    setTo(''); setName(''); setCompany(''); setNotes(''); setSubject(''); setBody(''); setMode(null)
  }, [client])

  const generate = async () => {
    setGenBusy(true)
    try {
      const p = await api.pitchGenerate({ name, company, notes })
      setSubject(p.subject); setBody(p.body); setMode(p.mode)
    } catch (e) { toast.error('No se pudo escribir el correo: ' + errorText(e)) }
    finally { setGenBusy(false) }
  }

  const send = async () => {
    if (!to.trim()) return toast.error('Falta el correo del destinatario')
    if (!subject.trim() || !body.trim()) return toast.error('Escribe el asunto y el mensaje antes de enviar')
    setBusy(true)
    try {
      await api.pitchSend({ client, to: to.trim(), subject, body })
      toast.success('Correo enviado a ' + to.trim())
      qc.invalidateQueries({ queryKey: ['usedEmails', client] })
    } catch (e) { toast.error('No se pudo enviar: ' + errorText(e)) }
    finally { setBusy(false) }
  }

  if (!client) return <NoClient />

  return (
    <motion.div className="workspace-page" initial="hidden" animate="show" variants={rise}>
      <motion.div variants={fade}>
        <WorkspaceHero
          eyebrow="Contacto comercial"
          title="Vender por correo"
          description="Escribe a un posible cliente, revisa el mensaje y envíalo desde el correo del negocio."
          icon={Mail}
        />
      </motion.div>

      <section className="workspace-section">
        <WorkspaceSectionHeading
          title="¿A quién le escribes?"
          description="Mientras más cuentes de la persona, más propio queda el mensaje."
        />
        <div className="w-full max-w-3xl space-y-4">
          {integrations && !integrations.email && (
            <motion.div variants={fade}>
              <Card className="p-4 border-amber-200 bg-amber-50/60 text-sm text-amber-800">
                {clientLabel(client)} todavía no tiene un correo conectado: puedes preparar el mensaje, pero no enviarlo.{' '}
                <Link to="/config?tab=conexiones" className="font-semibold underline">Conectar correo</Link>
              </Card>
            </motion.div>
          )}
          {integrationsError && (
            <Card role="alert" className="flex items-center justify-between gap-4 p-4 text-sm text-zinc-600">
              <span>No se pudo comprobar si el correo está conectado. {errorText(integrationsError)}</span>
              <Button variant="soft" onClick={() => retryIntegrations()}>Reintentar</Button>
            </Card>
          )}

          <motion.div variants={surface}>
            <Card className="p-6 space-y-3">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="sm:col-span-2">
                  <label className="block text-xs text-zinc-500 mb-1">Correo del destinatario *</label>
                  <Input type="email" list="used-emails" value={to} onChange={(e) => setTo(e.target.value)} placeholder="contacto@empresa.com" />
                  <datalist id="used-emails">
                    {emails.map((e) => <option key={e} value={e} />)}
                  </datalist>
                </div>
                <div>
                  <label className="block text-xs text-zinc-500 mb-1">Nombre (opcional)</label>
                  <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Diego" />
                </div>
                <div>
                  <label className="block text-xs text-zinc-500 mb-1">Empresa (opcional)</label>
                  <Input value={company} onChange={(e) => setCompany(e.target.value)} placeholder="Acme" />
                </div>
                <div className="sm:col-span-2">
                  <label className="block text-xs text-zinc-500 mb-1">Qué sabes de la persona y con qué tono escribirle (opcional)</label>
                  <textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={3}
                    placeholder="Ej: agencia de marketing en Providencia, vi su web nueva; tono cercano y directo."
                    className="w-full rounded-xl border border-zinc-200 bg-white dark:bg-zinc-50 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-gold/40" />
                </div>
              </div>
              <div className="flex items-center gap-2 flex-wrap">
                <Button variant="accent" onClick={generate} disabled={genBusy}>
                  <Sparkles size={15} /> {genBusy ? 'Escribiendo…' : (subject ? 'Escribir otra versión' : 'Escribir con IA')}
                </Button>
                {mode && <Badge color={mode === 'live' ? '#16a34a' : '#64748b'}>{mode === 'live' ? 'Escrito con IA' : 'Plantilla, sin IA'}</Badge>}
              </div>
            </Card>
          </motion.div>
        </div>
      </section>

      <section className="workspace-section">
        <WorkspaceSectionHeading
          title="Revisa y envía"
          description="Cambia lo que quieras antes de enviarlo."
        />
        <motion.div className="w-full max-w-3xl" variants={surface}>
          <Card className="p-6 space-y-3">
            <div>
              <label className="block text-xs text-zinc-500 mb-1">Asunto</label>
              <Input value={subject} onChange={(e) => setSubject(e.target.value)} placeholder="Ej: Una propuesta para tu empresa" />
            </div>
            <div>
              <label className="block text-xs text-zinc-500 mb-1">Mensaje</label>
              <textarea value={body} onChange={(e) => setBody(e.target.value)} rows={14}
                placeholder="Pulsa «Escribir con IA» o escribe aquí…"
                className="w-full rounded-xl border border-zinc-200 bg-white dark:bg-zinc-50 px-3 py-2 text-sm leading-relaxed focus:outline-none focus:ring-2 focus:ring-gold/40" />
            </div>
            <div className="flex justify-end">
              <Glow>
                <Button variant="accent" onClick={send} disabled={busy}>
                  <Send size={15} /> {busy ? 'Enviando…' : 'Enviar correo'}
                </Button>
              </Glow>
            </div>
          </Card>
        </motion.div>
      </section>
    </motion.div>
  )
}
