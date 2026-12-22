import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { motion } from 'framer-motion'
import { ClipboardCheck, Check, Download, Upload, Plus, X, ChevronDown, ArrowRight } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '../lib/api'
import { cn } from '../lib/util'
import { Card, Button, Badge, Eyebrow, SectionTitle, Input, Select, Spinner, Skeleton, pageState } from '../components/ui'
import { WorkspaceHero } from '../components/WorkspaceHero'
import KnowledgeHistory from '../components/KnowledgeHistory'
import AgentTester from '../components/AgentTester'
import EntradaUnica from '../components/onboarding/EntradaUnica'
import { leerBase64 } from '../lib/onboarding-entrada'
import { useApp } from '../App'
import { useClientLabel } from '../lib/clientLabels'
import { rise, surface, stagger } from '../lib/motion'
import { construirPasos, conteo, siguientePaso, pasoInicial, resumenPaso, separarReglas } from '../lib/onboarding-pasos'

/* Alta de un negocio nuevo como paso a paso: todo lo que el agente de WhatsApp necesita
   para responder, con un solo paso abierto a la vez. El orden, el siguiente paso y los
   resúmenes salen de lib/onboarding-pasos.js. Esta pantalla solo muestra y manda: qué cuenta como «listo»,
   los límites de los archivos y la validación de las reglas los decide el backend. */

const FILAS_VISIBLES = 8   // cuántas filas válidas se muestran en la vista previa; el resto se resume

const COLOR_FALTA = '#b45309'
const COLOR_OPCIONAL = '#71717a'

function Estado({ paso }) {
  if (paso.ok) {
    return <span className="inline-flex items-center gap-1 text-xs font-semibold text-gold-deep"><Check size={13} /> Listo</span>
  }
  return <Badge color={paso.obligatorio ? COLOR_FALTA : COLOR_OPCIONAL}>{paso.obligatorio ? 'Falta' : 'Pendiente'}</Badge>
}

/* Un paso del alta. Abierto: título, instrucción del backend en una frase y su contenido.
   Cerrado: una sola fila clicable — check + resumen si está listo, la instrucción si falta. */
function Paso({ paso, abierto, onToggle, children }) {
  const linea = paso.ok ? resumenPaso(paso) : (paso.accion || paso.detalle)
  return (
    <motion.div variants={surface} id={`paso-${paso.clave}`} className="scroll-mt-6">
      <Card className={cn('p-0 overflow-hidden', abierto && 'border-gold/40')}>
        <button type="button" id={`paso-${paso.clave}-boton`} onClick={onToggle} aria-expanded={abierto} aria-controls={`paso-${paso.clave}-contenido`}
          className="w-full flex items-center gap-4 px-6 py-4 text-left hover:bg-champagne/10 transition-colors">
          <span aria-hidden="true" className={cn('flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-xs font-bold tabular-nums',
            paso.ok ? 'bg-gold-deep text-white' : 'border border-zinc-300 text-zinc-500')}>
            {paso.ok ? <Check size={14} /> : paso.n}
          </span>
          <span className="min-w-0 flex-1">
            <span className="flex items-center gap-2">
              <span className={cn('font-display font-bold tracking-tight text-brand', abierto ? 'text-lg' : 'text-base')}>{paso.titulo}</span>
              {paso.opcional && <span className="text-[11px] font-semibold uppercase tracking-[0.13em] text-pewter">Opcional</span>}
            </span>
            {!abierto && linea && <span className="block truncate text-sm text-zinc-500 mt-0.5">{linea}</span>}
          </span>
          <Estado paso={paso} />
          <ChevronDown size={16} aria-hidden="true" className={cn('shrink-0 text-zinc-400 transition-transform', abierto && 'rotate-180')} />
        </button>
        {/* Cerrado se oculta, no se desmonta: una vista previa o un borrador a medio hacer
            sobrevive a abrir otro paso. */}
        <div id={`paso-${paso.clave}-contenido`} hidden={!abierto} className="px-6 pb-6">
          {paso.accion
            ? <p className="text-sm font-medium text-zinc-700">{paso.accion}</p>
            : paso.detalle && <p className="text-sm text-zinc-500">{paso.detalle}</p>}
          {children && <div className="mt-4">{children}</div>}
        </div>
      </Card>
    </motion.div>
  )
}

const CHIP = {
  ok: 'border-gold/40 bg-champagne/20 text-gold-deep',
  falta: 'border-amber-300/70 text-amber-800',
  opcional: 'border-zinc-200 text-zinc-500',
}

/* Arriba de todo: cuánto falta, cada paso como chip y el botón al siguiente obligatorio. */
function Progreso({ pasos, activo, onIr }) {
  const { listos, total } = conteo(pasos)
  const siguiente = siguientePaso(pasos)
  return (
    <Card className="p-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <Eyebrow>Progreso</Eyebrow>
          <div className="mt-1 font-display text-2xl font-bold tracking-tight text-brand tabular-nums">
            {listos} de {total} listos
          </div>
        </div>
        {siguiente
          ? <Button variant="accent" onClick={() => onIr(siguiente.clave)}>Siguiente paso: {siguiente.titulo} <ArrowRight size={14} /></Button>
          : <Button variant="accent" onClick={() => onIr('activar')}>Listo para activar <ArrowRight size={14} /></Button>}
      </div>
      <div className="mt-4 h-1.5 w-full overflow-hidden rounded-full bg-zinc-200/70" role="progressbar"
        aria-valuemin={0} aria-valuemax={total} aria-valuenow={listos} aria-valuetext={`${listos} de ${total} listos`} aria-label="Pasos listos">
        <div className="h-full rounded-full bg-gold-deep transition-[width] duration-500" style={{ width: `${(listos / total) * 100}%` }} />
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        {pasos.map((p) => (
          <button key={p.clave} type="button" onClick={() => onIr(p.clave)} aria-current={activo === p.clave ? 'step' : undefined}
            className={cn('inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold transition-colors hover:border-gold/60',
              CHIP[p.estado], activo === p.clave && 'ring-2 ring-gold/40')}>
            {p.ok ? <Check size={12} /> : <span className="tabular-nums">{p.n}</span>}
            {p.titulo}
            {p.estado === 'falta' && <span className="font-normal">· falta</span>}
            {p.estado === 'opcional' && <span className="font-normal">· opcional</span>}
          </button>
        ))}
      </div>
    </Card>
  )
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
  const [verMas, setVerMas] = useState(false)
  if (q.isLoading) return <Skeleton className="h-24 w-full" />
  if (q.error) return (
    <div className="flex items-center gap-3 text-sm text-red-700">
      {q.error.message} <Button variant="soft" onClick={() => q.refetch()}>Reintentar</Button>
    </div>
  )
  if (!q.data.aplica) return <p className="text-sm text-zinc-500">{q.data.motivo}</p>
  const { esenciales, mas } = separarReglas(q.data.reglas)
  const fila = (r) => (
    <Regla key={`${client}-${r.nombre}`} regla={r} client={client} bloqueado={q.data.bloqueado}
      onSaved={() => qc.invalidateQueries({ queryKey: ['onboarding-reglas', client] })} />
  )
  return (
    <div>
      {q.data.bloqueado && <p className="text-sm text-zinc-500 mb-2">Este negocio tiene su agente afinado a mano: sus reglas no se editan desde aquí.</p>}
      {esenciales.map(fila)}
      {mas.length > 0 && (
        <div className="mt-2 border-t border-zinc-100 pt-3">
          <button type="button" onClick={() => setVerMas((v) => !v)} aria-expanded={verMas}
            className="inline-flex items-center gap-1.5 text-sm font-medium text-gold-deep hover:underline">
            <ChevronDown size={14} aria-hidden="true" className={cn('transition-transform', verMas && 'rotate-180')} />
            {verMas ? 'Ocultar reglas' : `Más reglas (${mas.length})`}
          </button>
          {verMas && <div className="mt-1">{mas.map(fila)}</div>}
        </div>
      )}
    </div>
  )
}

/* Catálogo y FAQ entran por la entrada única de arriba. La plantilla de una sola lista queda
   a mano para quien prefiera llenarla desde cero. */
function PorPlantilla({ onSubir, children }) {
  const [abierta, setAbierta] = useState(false)
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <Button variant="soft" onClick={onSubir}><Upload size={14} /> Subir mis archivos</Button>
        <button type="button" onClick={() => setAbierta((v) => !v)} aria-expanded={abierta}
          className="inline-flex items-center gap-1.5 text-sm font-medium text-gold-deep hover:underline">
          <ChevronDown size={14} aria-hidden="true" className={cn('transition-transform', abierta && 'rotate-180')} />
          Prefiero llenar una plantilla
        </button>
      </div>
      {abierta && children}
    </div>
  )
}

/* Cuando todo lo obligatorio está listo: lo que queda es probar y encender. */
function ListoParaActivar() {
  return (
    <motion.div variants={surface} id="paso-activar" className="scroll-mt-6">
      <Card className="p-6 border-gold/40 bg-champagne/15">
        <Eyebrow>Último paso</Eyebrow>
        <SectionTitle className="mt-1"><span id="paso-activar-boton" tabIndex={-1} className="outline-none">Listo para activar</span></SectionTitle>
        <p className="text-sm text-zinc-600 mt-2">Lo obligatorio está completo. Pruébalo con casos reales y, si responde bien, actívalo.</p>
        <div className="mt-4 flex flex-wrap gap-3">
          <Button variant="soft" asChild><Link to="/whatsapp?tab=probar">Probar el agente</Link></Button>
          <Button variant="accent" asChild><Link to="/whatsapp?tab=agente">Activar en WhatsApp <ArrowRight size={14} /></Link></Button>
        </div>
      </Card>
    </motion.div>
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
    qc.invalidateQueries({ queryKey: ['onboarding-reglas', id] })
  }

  // Qué paso está abierto. Se fija al cargar (el siguiente pendiente) y después solo lo
  // cambia la persona: aplicar un catálogo no cierra el paso con su confirmación a la vista.
  const [sel, setSel] = useState({ client: null, clave: null })
  const pasos = statusQ.data ? construirPasos(statusQ.data.items) : []
  const fijado = sel.client === id
  const activo = fijado ? sel.clave : pasoInicial(pasos)
  useEffect(() => {
    if (statusQ.data && sel.client !== id) setSel({ client: id, clave: pasoInicial(construirPasos(statusQ.data.items)) })
  }, [statusQ.data, sel.client, id])

  const ir = (clave) => {
    if (clave !== 'activar') setSel({ client: id, clave })
    requestAnimationFrame(() => {
      document.getElementById(`paso-${clave}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
      document.getElementById(`paso-${clave}-boton`)?.focus({ preventScroll: true })
    })
  }
  const irAEntrada = () => {
    document.getElementById('entrada-unica')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    document.getElementById('entrada-elegir')?.focus({ preventScroll: true })
  }
  const alternar = (clave) => setSel({ client: id, clave: activo === clave ? null : clave })

  const gate = pageState({
    isLoading: statusQ.isLoading, error: statusQ.error, onRetry: statusQ.refetch,
    skeleton: <div className="space-y-4">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-32 w-full" />)}</div>,
  })
  if (gate) return gate

  const listo = statusQ.data.listo   // lo decide el backend; lib/ solo elige el siguiente paso
  const faltan = pasos.filter((p) => p.estado === 'falta').length
  const contenido = {
    ficha: (
      <div className="space-y-3">
        <Link to="/whatsapp?tab=agente#wa-ficha" className="text-sm text-gold-deep font-medium hover:underline">Editar la ficha en WhatsApp →</Link>
        <KnowledgeHistory client={id} />
      </div>
    ),
    catalogo: <PorPlantilla onSubir={irAEntrada}><Importar client={id} kind="catalogo" nombre="Catálogo" onApplied={refrescar} /></PorPlantilla>,
    faq: <PorPlantilla onSubir={irAEntrada}><Importar client={id} kind="faq" nombre="Preguntas frecuentes" onApplied={refrescar} /></PorPlantilla>,
    whatsapp_conectado: <Link to="/config" className="text-sm text-gold-deep font-medium hover:underline">Cargar credenciales en Configuración →</Link>,
    grupo_revision: null,
    reglas: <Reglas client={id} />,
    huecos_abiertos: (
      <div className="space-y-3">
        <AgentTester fixedClient={id} />
        <Link to="/whatsapp?tab=probar#wa-casos" className="text-sm text-gold-deep font-medium hover:underline">Banco de casos de prueba en WhatsApp →</Link>
      </div>
    ),
  }

  return (
    <motion.div className="workspace-page" initial="hidden" animate="show" variants={rise}>
      <motion.div variants={surface}>
        <WorkspaceHero eyebrow="Onboarding" title={clientLabel(id)} icon={ClipboardCheck}
          description="Lo que el agente de WhatsApp necesita para responder, paso a paso."
          aside={{ label: 'Estado', value: listo ? <span className="text-gold-deep">Listo para activar</span> : 'En preparación',
            detail: listo ? 'Los pasos obligatorios están completos' : `${faltan} paso${faltan !== 1 ? 's' : ''} obligatorio${faltan !== 1 ? 's' : ''} por completar` }} />
      </motion.div>

      <motion.div className="space-y-3 mt-6" variants={stagger()} initial="hidden" animate="show">
        <motion.div variants={surface} className="mb-5">
          <Progreso pasos={pasos} activo={activo} onIr={ir} />
        </motion.div>
        <motion.div variants={surface} id="entrada-unica" className="mb-5 scroll-mt-6">
          <EntradaUnica key={id} client={id} onApplied={refrescar} />
        </motion.div>
        {pasos.map((p) => (
          <Paso key={p.clave} paso={p} abierto={activo === p.clave} onToggle={() => alternar(p.clave)}>
            {contenido[p.clave]}
          </Paso>
        ))}
        {listo && <div className="pt-2"><ListoParaActivar /></div>}
      </motion.div>
    </motion.div>
  )
}
