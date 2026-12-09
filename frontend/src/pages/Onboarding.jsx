import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { motion } from 'framer-motion'
import { ClipboardCheck, Check, Download, Upload, Plus, X } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '../lib/api'
import { cn } from '../lib/util'
import { Card, Button, Badge, Eyebrow, SectionTitle, Input, Select, Spinner, Skeleton, pageState } from '../components/ui'
import { WorkspaceHero } from '../components/WorkspaceHero'
import KnowledgeHistory from '../components/KnowledgeHistory'
import AgentTester from '../components/AgentTester'
import { useApp } from '../App'
import { useClientLabel } from '../lib/clientLabels'
import { rise, surface, stagger } from '../lib/motion'

/* Onboarding de un negocio nuevo en una sola vista: todo lo que el agente de WhatsApp
   necesita para responder. Esta pantalla solo muestra y manda: qué cuenta como «listo»,
   los límites de los archivos y la validación de las reglas los decide el backend. */

const FILAS_VISIBLES = 8   // cuántas filas válidas se muestran en la vista previa; el resto se resume

function Estado({ item }) {
  if (!item) return null
  if (item.ok) {
    return <span className="inline-flex items-center gap-1 text-xs font-semibold text-gold-deep"><Check size={13} /> Listo</span>
  }
  return <Badge color={item.obligatorio ? '#b45309' : '#71717a'}>{item.obligatorio ? 'Falta' : 'Pendiente'}</Badge>
}

function Paso({ n, titulo, item, children }) {
  return (
    <motion.div variants={surface}>
      <Card className="p-6">
        <div className="flex items-start justify-between gap-4">
          <div>
            <Eyebrow>Paso {n}</Eyebrow>
            <SectionTitle className="mt-1">{titulo}</SectionTitle>
          </div>
          <Estado item={item} />
        </div>
        {item && (
          <p className="text-sm text-zinc-500 mt-2">
            {item.detalle}
            {!item.ok && item.accion && <span className="block text-zinc-600 mt-0.5">{item.accion}</span>}
          </p>
        )}
        <div className="mt-4">{children}</div>
      </Card>
    </motion.div>
  )
}

function leerBase64(file) {
  return new Promise((resolve, reject) => {
    const r = new FileReader()
    r.onload = () => resolve(String(r.result).split(',')[1] || '')
    r.onerror = () => reject(new Error('no se pudo leer el archivo'))
    r.readAsDataURL(file)
  })
}

function Importar({ client, kind, nombre, onApplied }) {
  const [preview, setPreview] = useState(null)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const [motivo, setMotivo] = useState('')
  const [hecho, setHecho] = useState(null)
  const [arrastrando, setArrastrando] = useState(false)
  const inputRef = useRef(null)

  useEffect(() => { setPreview(null); setError(null); setHecho(null) }, [client])

  const plantilla = async () => {
    try {
      const blob = await api.onboardingTemplate(kind)
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `plantilla-${kind}.csv`
      a.click()
      URL.revokeObjectURL(url)
    } catch (e) { toast.error('No se pudo descargar la plantilla: ' + e.message) }
  }

  const subir = async (file) => {
    if (!file) return
    setBusy(true); setError(null); setPreview(null); setHecho(null)
    try {
      const content_base64 = await leerBase64(file)
      setPreview({ ...(await api.onboardingPreview(client, { kind, filename: file.name, content_base64 })), filename: file.name })
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  const aplicar = async () => {
    setBusy(true); setError(null)
    try {
      const r = await api.onboardingApply(client, { token: preview.token, motivo })
      setHecho(r); setPreview(null); setMotivo('')
      toast.success(`${nombre} aplicado`, { description: `Ficha v${r.version}` })
      onApplied()
    } catch (e) {
      if (e.status === 410) setPreview(null)   // la vista previa expiró: hay que subir el archivo otra vez
      setError(e.message)
    } finally { setBusy(false) }
  }

  const s = preview?.summary
  const columnas = preview?.rows?.length ? Object.keys(preview.rows[0]).filter((c) => c !== 'fila') : []

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-3">
        <Button variant="soft" onClick={plantilla}><Download size={14} /> Descargar plantilla</Button>
        <span className="text-xs text-zinc-500">Llénala y súbela aquí. Sube de nuevo el archivo completo: reemplaza lo anterior.</span>
      </div>

      <div
        onDragOver={(e) => { e.preventDefault(); setArrastrando(true) }}
        onDragLeave={() => setArrastrando(false)}
        onDrop={(e) => { e.preventDefault(); setArrastrando(false); subir(e.dataTransfer.files?.[0]) }}
        onClick={() => inputRef.current?.click()}
        className={cn('cursor-pointer rounded-xl border border-dashed px-4 py-6 text-center text-sm text-zinc-500 transition',
          arrastrando ? 'border-gold bg-champagne/20' : 'border-zinc-300 hover:border-gold/60')}>
        {busy && !preview ? <span className="inline-flex items-center gap-2"><Spinner /> Leyendo archivo…</span>
          : <span className="inline-flex items-center gap-2"><Upload size={15} /> Suelta aquí tu archivo (CSV o XLSX) o haz clic para elegirlo</span>}
        <input ref={inputRef} type="file" accept=".csv,.xlsx" className="hidden"
          onChange={(e) => { subir(e.target.files?.[0]); e.target.value = '' }} />
      </div>

      {error && <div role="alert" className="rounded-xl border border-red-200 bg-red-50 text-red-800 text-sm px-4 py-3">{error}</div>}

      {hecho && (
        <div className="rounded-xl border border-champagne bg-champagne/15 text-sm px-4 py-3 text-zinc-700">
          Aplicado: {hecho.aplicadas} filas · ficha v{hecho.version}
          {hecho.pricing_items != null && <> · {hecho.pricing_items} productos en la lista de precios. Volver atrás en el historial de la ficha no revierte la lista de precios: para eso hay que subir el catálogo anterior.</>}
        </div>
      )}

      {preview && (
        <div className="space-y-4">
          <div className="grid grid-cols-3 lg:grid-cols-6 gap-3">
            {[['Válidas', s.validas], ['Con error', s.con_error], ['Nuevas', s.nuevas],
              ['Cambian', s.cambian], ['Sin cambio', s.sin_cambio], ['Se eliminan', s.se_eliminan]].map(([k, v]) => (
              <div key={k} className="rounded-xl border border-zinc-200 px-3 py-2">
                <div className="text-[11px] uppercase tracking-wide text-pewter">{k}</div>
                <div className="text-lg font-bold tabular-nums">{v}</div>
              </div>
            ))}
          </div>
          {s.se_eliminan > 0 && (
            <p className="text-xs text-zinc-500">Lo que el archivo ya no trae ({s.se_eliminan}) se elimina: el archivo reemplaza lo vigente.</p>
          )}

          {preview.errors.length > 0 && (
            <div className="rounded-xl border border-red-200 overflow-hidden">
              <div className="bg-red-50 text-red-800 text-sm font-semibold px-4 py-2">Filas con error</div>
              <table className="w-full text-sm">
                <thead><tr className="text-left text-xs text-pewter">
                  <th className="px-4 py-1.5 w-20">Fila</th><th className="px-4 py-1.5 w-40">Columna</th><th className="px-4 py-1.5">Motivo</th>
                </tr></thead>
                <tbody>{preview.errors.map((e, i) => (
                  <tr key={i} className="bg-red-50/40 border-t border-red-100">
                    <td className="px-4 py-1.5 tabular-nums">{e.fila}</td><td className="px-4 py-1.5">{e.columna}</td><td className="px-4 py-1.5">{e.motivo}</td>
                  </tr>))}</tbody>
              </table>
            </div>
          )}

          {preview.rows.length > 0 && (
            <div className="rounded-xl border border-zinc-200 overflow-x-auto">
              <table className="w-full text-sm">
                <thead><tr className="text-left text-xs text-pewter">
                  <th className="px-3 py-1.5">Fila</th>{columnas.map((c) => <th key={c} className="px-3 py-1.5">{c}</th>)}
                </tr></thead>
                <tbody>{preview.rows.slice(0, FILAS_VISIBLES).map((r) => (
                  <tr key={r.fila} className="border-t border-zinc-100">
                    <td className="px-3 py-1.5 tabular-nums">{r.fila}</td>
                    {columnas.map((c) => <td key={c} className="px-3 py-1.5 max-w-[16rem] truncate" title={String(r[c] ?? '')}>{String(r[c] ?? '')}</td>)}
                  </tr>))}</tbody>
              </table>
              {preview.rows.length > FILAS_VISIBLES && (
                <div className="px-3 py-1.5 text-xs text-zinc-500 border-t border-zinc-100">y {preview.rows.length - FILAS_VISIBLES} filas válidas más</div>
              )}
            </div>
          )}

          <div className="flex items-center gap-3">
            <Input value={motivo} onChange={(e) => setMotivo(e.target.value)} placeholder="Motivo del cambio (opcional)" className="max-w-sm" />
            <Button variant="accent" onClick={aplicar} disabled={!preview.token || busy}>
              {busy ? <Spinner /> : <Check size={14} />} Aplicar
            </Button>
          </div>
          {!preview.token && (
            <p className="text-sm text-zinc-500">Corrige las filas marcadas y vuelve a subir el archivo.</p>
          )}
        </div>
      )}
    </div>
  )
}

const igual = (a, b) => JSON.stringify(a) === JSON.stringify(b)
const mostrar = (v) => (typeof v === 'boolean' ? (v ? 'Sí' : 'No') : typeof v === 'object' && v !== null
  ? Object.entries(v).map(([k, x]) => `${k}: ${x}`).join(' · ') || 'Sin tabla' : String(v))

/* Un dict se edita como lista de pares [clave, valor-en-texto]: el orden de las filas no cambia
   mientras se escribe y una clave a medio teclear no colapsa con otra. */
const aPares = (d) => Object.entries(d).map(([k, v]) => [k, String(v)])

function EditorDict({ pares, onChange }) {
  const set = (i, j, v) => onChange(pares.map((p, n) => (n === i ? (j === 0 ? [v, p[1]] : [p[0], v]) : p)))
  const repetida = (k, i) => k.trim() !== '' && pares.some(([o], n) => n !== i && o.trim() === k.trim())
  return (
    <div className="space-y-1.5">
      {pares.map(([k, v], i) => (
        <div key={i} className="flex gap-2 items-center">
          <Input value={k} onChange={(e) => set(i, 0, e.target.value)} aria-label="Clave" aria-invalid={repetida(k, i)}
            className={cn('max-w-[14rem]', repetida(k, i) && 'border-red-400')} title={repetida(k, i) ? 'Clave repetida' : undefined} />
          <Input value={v} onChange={(e) => set(i, 1, e.target.value)} className="max-w-[8rem]" aria-label="Valor" />
          <button type="button" aria-label="Quitar" onClick={() => onChange(pares.filter((_, n) => n !== i))}
            className="text-zinc-400 hover:text-zinc-700"><X size={14} /></button>
        </div>
      ))}
      <Button variant="ghost" type="button" disabled={pares.some(([k]) => k.trim() === '')}
        onClick={() => onChange([...pares, ['', '']])}><Plus size={13} /> Agregar</Button>
    </div>
  )
}

function Regla({ regla, client, bloqueado, onSaved }) {
  const esDict = regla.tipo === 'dict'
  const esInterruptor = regla.nombre === 'presupuestos_activos'
  const [borrador, setBorrador] = useState(esDict ? aPares(regla.valor) : regla.valor)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => { setBorrador(esDict ? aPares(regla.valor) : regla.valor); setError(null) }, [regla.valor, esDict])

  // Lo que se enviaría: los dicts sin claves vacías y con los valores en el tipo que declara el backend.
  const claves = esDict ? borrador.map(([k]) => k.trim()).filter(Boolean) : []
  const duplicada = new Set(claves).size !== claves.length
  const aEnviar = esDict
    ? Object.fromEntries(borrador.filter(([k]) => k.trim() !== '')
      .map(([k, v]) => [k.trim(), regla.tipo_valor === 'number' && v.trim() !== '' ? Number(v) : v]))
    : regla.tipo === 'number' ? (borrador === '' ? borrador : Number(borrador)) : borrador
  const cambiado = !igual(aEnviar, regla.valor)

  const guardar = async (valor) => {
    setBusy(true); setError(null)
    try {
      await api.setOnboardingReglas(client, { [regla.nombre]: valor })
      toast.success(valor === null ? `${regla.etiqueta}: vuelve al valor por defecto` : `${regla.etiqueta} guardada`)
      await onSaved()
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  return (
    <div className="py-3 border-t border-zinc-100 first:border-t-0">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="text-sm font-semibold text-zinc-800 flex items-center gap-2">
            {regla.etiqueta}
            {regla.sobrescrita && <Badge color="#8A6B2D">personalizada</Badge>}
          </div>
          <div className="text-xs text-zinc-500 mt-0.5">{regla.ayuda}</div>
          <div className="text-xs text-zinc-400 mt-0.5">Por defecto: {mostrar(regla.default)}</div>
        </div>
        <div className="shrink-0 flex flex-col items-end gap-2">
          {esInterruptor ? (
            <button type="button" role="switch" aria-label={regla.etiqueta} aria-checked={regla.valor}
              disabled={bloqueado || busy} onClick={() => guardar(!regla.valor)}
              className="inline-flex items-center gap-2 rounded-lg px-2 py-1.5 text-sm font-medium disabled:opacity-60">
              <span aria-hidden="true" className={cn('flex w-10 rounded-full p-0.5',
                regla.valor ? 'justify-end bg-gold-deep' : 'justify-start bg-zinc-400')}>
                <span className="h-4 w-4 rounded-full bg-white" />
              </span>
              {busy ? 'Guardando…' : regla.valor ? 'Activado' : 'Desactivado'}
            </button>
          ) : regla.tipo === 'bool' ? (
            <Select value={borrador ? 'si' : 'no'} disabled={bloqueado} onChange={(e) => setBorrador(e.target.value === 'si')}>
              <option value="si">Sí</option><option value="no">No</option>
            </Select>
          ) : esDict && bloqueado ? (
            <div className="text-sm text-zinc-700">{mostrar(regla.valor)}</div>
          ) : esDict ? (
            <EditorDict pares={borrador} onChange={setBorrador} />
          ) : (
            <Input type="number" value={borrador} disabled={bloqueado} onChange={(e) => setBorrador(e.target.value)} className="w-36 text-right" />
          )}
          {!bloqueado && !esInterruptor && (
            <div className="flex gap-2">
              {regla.sobrescrita && <Button variant="ghost" disabled={busy} onClick={() => guardar(null)}>Volver al default</Button>}
              <Button variant="soft" disabled={busy || !cambiado || duplicada} onClick={() => guardar(aEnviar)}>Guardar</Button>
            </div>
          )}
        </div>
      </div>
      {duplicada && <div className="mt-2 text-sm text-red-700">Hay claves repetidas: cada clave debe aparecer una sola vez.</div>}
      {error && <div role="alert" className="mt-2 text-sm text-red-700">{error}</div>}
    </div>
  )
}

function Reglas({ client }) {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['onboarding-reglas', client], queryFn: () => api.onboardingReglas(client), enabled: !!client })
  if (q.isLoading) return <Skeleton className="h-24 w-full" />
  if (q.error) return (
    <div className="flex items-center gap-3 text-sm text-red-700">
      {q.error.message} <Button variant="soft" onClick={() => q.refetch()}>Reintentar</Button>
    </div>
  )
  if (!q.data.aplica) return <p className="text-sm text-zinc-500">{q.data.motivo}</p>
  return (
    <div>
      {q.data.bloqueado && <p className="text-sm text-zinc-500 mb-2">Este negocio tiene su agente afinado a mano: sus reglas no se editan desde aquí.</p>}
      {q.data.reglas.map((r) => (
        <Regla key={`${client}-${r.nombre}`} regla={r} client={client} bloqueado={q.data.bloqueado}
          onSaved={() => qc.invalidateQueries({ queryKey: ['onboarding-reglas', client] })} />
      ))}
    </div>
  )
}

export default function Onboarding() {
  const { id } = useParams()
  const { client: ctxClient, setClient, clients } = useApp()
  const clientLabel = useClientLabel()
  const qc = useQueryClient()
  useEffect(() => { if (id && id !== ctxClient && (clients || []).includes(id)) setClient(id) }, [id, ctxClient, setClient, clients])

  const statusQ = useQuery({ queryKey: ['onboarding-status', id], queryFn: () => api.onboardingStatus(id), enabled: !!id })
  const refrescar = () => {
    qc.invalidateQueries({ queryKey: ['onboarding-status', id] })
    qc.invalidateQueries({ queryKey: ['knowledge', id] })
    qc.invalidateQueries({ queryKey: ['knowledge-versions', id] })
    qc.invalidateQueries({ queryKey: ['pricing', id] })
  }

  const gate = pageState({
    isLoading: statusQ.isLoading, error: statusQ.error, onRetry: statusQ.refetch,
    skeleton: <div className="space-y-4">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-32 w-full" />)}</div>,
  })
  if (gate) return gate

  const items = Object.fromEntries(statusQ.data.items.map((i) => [i.clave, i]))
  const listo = statusQ.data.listo
  const faltan = statusQ.data.items.filter((i) => i.obligatorio && !i.ok).length

  return (
    <motion.div className="workspace-page" initial="hidden" animate="show" variants={rise}>
      <motion.div variants={surface}>
        <WorkspaceHero eyebrow="Onboarding" title={clientLabel(id)} icon={ClipboardCheck}
          description="Todo lo que el agente de WhatsApp necesita para responder, en una sola vista."
          aside={{ label: 'Estado', value: listo ? <span className="text-gold-deep">Listo para salir</span> : 'En preparación',
            detail: listo ? 'Los pasos obligatorios están completos' : `${faltan} paso${faltan !== 1 ? 's' : ''} obligatorio${faltan !== 1 ? 's' : ''} por completar` }} />
      </motion.div>

      <motion.div className="space-y-5 mt-6" variants={stagger()} initial="hidden" animate="show">
        <Paso n={1} titulo="Ficha" item={items.ficha}>
          <div className="space-y-3">
            <Link to="/whatsapp?tab=agente#wa-ficha" className="text-sm text-gold-deep font-medium hover:underline">Editar la ficha en WhatsApp →</Link>
            <KnowledgeHistory client={id} />
          </div>
        </Paso>
        <Paso n={2} titulo="Catálogo" item={items.catalogo}>
          <Importar client={id} kind="catalogo" nombre="Catálogo" onApplied={refrescar} />
        </Paso>
        <Paso n={3} titulo="Preguntas frecuentes" item={items.faq}>
          <Importar client={id} kind="faq" nombre="Preguntas frecuentes" onApplied={refrescar} />
        </Paso>
        <Paso n={4} titulo="WhatsApp conectado" item={items.whatsapp_conectado}>
          <Link to="/config" className="text-sm text-gold-deep font-medium hover:underline">Cargar credenciales en Configuración →</Link>
        </Paso>
        <Paso n={5} titulo="Grupo de revisión" item={items.grupo_revision} />
        <Paso n={6} titulo="Reglas del negocio">
          <Reglas client={id} />
        </Paso>
        <Paso n={7} titulo="Probar el agente" item={items.huecos_abiertos}>
          <div className="space-y-3">
            <AgentTester fixedClient={id} />
            <Link to="/whatsapp?tab=probar#wa-casos" className="text-sm text-gold-deep font-medium hover:underline">Banco de casos de prueba en WhatsApp →</Link>
          </div>
        </Paso>
      </motion.div>
    </motion.div>
  )
}
