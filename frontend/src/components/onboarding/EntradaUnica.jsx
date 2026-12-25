import { useEffect, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { AlertTriangle, ArrowRight, Check, Copy, FileSpreadsheet, FileText, Upload, X } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '../../lib/api'
import { cn } from '../../lib/util'
import { Card, Button, Eyebrow, SectionTitle, Input, Select, Spinner, Textarea } from '../ui'
import { Toggle } from '../ui/neu/toggle'
import { Table, TableBody, TableRow, TableCell } from '../ui/neu/table'
import {
  TIPOS, contar, leerBase64, motivoBloqueo, ordenarPreguntas, preciosPorOmitir, resumenCambios, resumenHoja, sumarArchivos,
} from '../../lib/onboarding-entrada'

/* Entrada única del alta: el negocio suelta lo que ya tiene (varios archivos, el enlace de su
   Google Sheets o un texto) y esta pantalla muestra qué entendió ASXUM, pregunta lo dudoso y
   recién ahí confirma. Todo lo decide el backend; nada se guarda antes de confirmar. */

const FILAS = 6   // filas visibles por lista antes de «Ver más»

const TONOS = {
  error: 'border-red-200 bg-red-50 text-red-800',
  ok: 'border-champagne bg-champagne/15 text-zinc-700',
}

function Aviso({ tono, children, ...p }) {
  return <div {...p} className={cn('rounded-xl border px-4 py-3 text-sm', TONOS[tono])}>{children}</div>
}

function CompartirHoja({ client }) {
  const { data } = useQuery({ queryKey: ['onboarding-sheets', client], queryFn: () => api.onboardingSheets(client), staleTime: 300000 })
  if (!data) return null
  if (!data.disponible) {
    return <p className="text-xs text-zinc-500">La lectura directa de Google Sheets no está configurada. Mientras tanto, en tu hoja usa Archivo → Descargar → Excel y sube ese archivo.</p>
  }
  const copiar = async () => {
    try { await navigator.clipboard.writeText(data.correo); toast.success('Correo copiado') }
    catch { toast.error('No se pudo copiar: selecciónalo a mano') }
  }
  return (
    <p className="text-xs text-zinc-500">
      Antes de pegar el enlace, comparte la hoja como <b>Lector</b> con{' '}
      <Button variant="link" type="button" onClick={copiar} title="Copiar correo" className="gap-1 px-0 py-0 text-xs font-semibold whitespace-normal break-all">
        {data.correo} <Copy size={11} aria-hidden="true" />
      </Button>. ASXUM solo la lee; no la modifica.
    </p>
  )
}

function Entregar({ client, ocupado, onLeer }) {
  const [archivos, setArchivos] = useState([])
  const [pegado, setPegado] = useState('')
  const [encima, setEncima] = useState(false)
  const inputRef = useRef(null)
  const sumar = (lista) => { const nuevos = Array.from(lista || []); setArchivos((a) => sumarArchivos(a, nuevos)) }
  const vacio = archivos.length === 0 && !pegado.trim()
  return (
    <div className="space-y-4">
      <Button variant="soft" shape="control" type="button" id="entrada-elegir" onClick={() => inputRef.current?.click()}
        onDragOver={(e) => { e.preventDefault(); setEncima(true) }}
        onDragLeave={() => setEncima(false)}
        onDrop={(e) => { e.preventDefault(); setEncima(false); sumar(e.dataTransfer.files) }}
        className={cn('neu-tile block w-full px-4 py-8 text-center font-normal whitespace-normal [&_svg]:mx-auto',
          encima && 'bg-champagne/20 outline-2 outline-dashed outline-gold')}>
        <Upload size={20} aria-hidden="true" className="mx-auto text-gold-deep" />
        <span className="mt-2 block text-sm font-semibold text-zinc-800">Suelta aquí tus archivos o haz clic para elegirlos</span>
        <span className="mt-1 block text-xs text-zinc-500">Excel, CSV o texto, tal como los tengas. Puedes soltar varios a la vez.</span>
      </Button>
      <input ref={inputRef} type="file" multiple accept=".csv,.tsv,.xlsx,.txt,.md" className="hidden" tabIndex={-1}
        onChange={(e) => { sumar(e.target.files); e.target.value = '' }} />

      {archivos.length > 0 && (
        <ul className="flex flex-wrap gap-2" aria-label="Archivos elegidos">
          {archivos.map((f) => (
            <li key={f.name} className="inline-flex items-center gap-2 rounded-full border border-zinc-200 py-1 pl-3 pr-2 text-xs font-medium text-zinc-700">
              <FileSpreadsheet size={13} aria-hidden="true" /> {f.name}
              <Button variant="ghost" size="icon" type="button" aria-label={`Quitar ${f.name}`} onClick={() => setArchivos((a) => a.filter((x) => x !== f))}
                className="h-5 w-5 text-zinc-400"><X size={13} /></Button>
            </li>
          ))}
        </ul>
      )}

      <div className="space-y-2">
        <label htmlFor="entrada-pegado" className="block text-sm font-semibold text-zinc-800">O pega el enlace de tu Google Sheets</label>
        <Textarea id="entrada-pegado" value={pegado} onChange={(e) => setPegado(e.target.value)} rows={3}
          placeholder="https://docs.google.com/spreadsheets/…  También puedes pegar el texto de tu página web o de un PDF."
          className="field-sizing-fixed text-sm" />
        <CompartirHoja client={client} />
      </div>

      <Button variant="accent" disabled={vacio || ocupado} onClick={() => onLeer(archivos, pegado)}>
        {ocupado ? <><Spinner /> Leyendo…</> : <>Revisar lo que entregué <ArrowRight size={14} /></>}
      </Button>
    </div>
  )
}

function Hoja({ h, fuente, onResponder }) {
  return (
    <div className="mt-2 flex flex-wrap items-start justify-between gap-3 text-sm">
      <div className="min-w-0 flex-1">
        <div className="text-zinc-700">{h.nombre && <b className="font-semibold">{h.nombre}: </b>}{resumenHoja(h)}</div>
        {h.columnas.length > 0 && (
          <div className="text-xs text-zinc-500">
            Leí {h.columnas.map((c) => (c.encabezado.toLowerCase() === c.columna ? c.columna : `${c.columna} de «${c.encabezado}»`)).join(', ')}
            {h.ignoradas.length > 0 && <>. No usé: {h.ignoradas.join(', ')}</>}.
          </div>
        )}
        {h.avisos.map((a) => <div key={a} className="text-xs text-zinc-500">Ojo: {a}.</div>)}
      </div>
      {h.reconocido && (h.kind || h.motivo) && (
        <Select aria-label={`Qué es ${h.nombre || fuente}`} value={h.kind || 'no_usar'}
          onChange={(e) => onResponder({ [`${h.id}:tipo`]: e.target.value === 'texto' ? '' : e.target.value })}>
          {h.reconocido === 'texto' ? <option value="texto">Usar este texto</option>
            : TIPOS.map((t) => <option key={t.clave} value={t.clave}>{t.nombre}</option>)}
          <option value="no_usar">No usar</option>
        </Select>
      )}
    </div>
  )
}

function Fuente({ f, onResponder }) {
  const Icono = f.origen === 'texto' ? FileText : FileSpreadsheet
  return (
    <div className="neu neu-tile px-4 py-3">
      <div className="flex items-center gap-2 text-sm font-semibold text-zinc-800"><Icono size={15} aria-hidden="true" /> {f.nombre}</div>
      {f.error && <p className="mt-1 text-sm text-red-700">No se pudo usar: {f.error}</p>}
      {f.hojas.map((h) => <Hoja key={h.id} h={h} fuente={f.nombre} onResponder={onResponder} />)}
    </div>
  )
}

function Pregunta({ p, onResponder }) {
  const esOpcion = p.opciones.some((o) => o.valor === p.respuesta)
  const [precio, setPrecio] = useState(esOpcion ? '' : p.respuesta)
  const guardar = () => { if (precio.trim() && precio.trim() !== p.respuesta) onResponder({ [p.id]: precio.trim() }) }
  return (
    <fieldset className={cn('neu neu-tile border px-4 py-3', p.respuesta ? 'border-transparent' : 'border-amber-300/70')}>
      <legend className="sr-only">{p.texto}</legend>
      <div className="flex items-start gap-2">
        {p.respuesta ? <Check size={15} className="mt-0.5 shrink-0 text-gold-deep" aria-label="Respondida" />
          : <AlertTriangle size={15} className="mt-0.5 shrink-0 text-amber-700" aria-label="Pendiente" />}
        <div className="min-w-0">
          <div className="text-sm font-semibold text-zinc-800">{p.texto}</div>
          <div className="text-xs text-zinc-500">{p.origen}</div>
        </div>
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-2 pl-6">
        {p.admite_precio && (
          <form onSubmit={(e) => { e.preventDefault(); guardar() }}>
            <Input value={precio} onChange={(e) => setPrecio(e.target.value)} onBlur={guardar} inputMode="numeric"
              placeholder="$ precio" aria-label={`Precio: ${p.texto}`} className="w-32" />
          </form>
        )}
        {p.opciones.map((o) => (
          <Toggle key={o.valor} type="button" pressed={p.respuesta === o.valor}
            onPressedChange={() => { setPrecio(''); onResponder({ [p.id]: o.valor }) }}
            className="h-auto px-3 py-1.5 text-left text-xs font-semibold whitespace-normal [--neu-radius:999px] data-[state=on]:bg-champagne/30 data-[state=on]:text-gold-deep">
            {o.etiqueta}
          </Toggle>
        ))}
      </div>
      {p.error && <p role="alert" className="mt-2 pl-6 text-sm text-red-700">{p.error}</p>}
    </fieldset>
  )
}

const ESTADO = { nueva: 'Nuevo', cambia: 'Cambia', igual: 'Igual' }

function Entendido({ tipo, e }) {
  const [todo, setTodo] = useState(false)
  if (!e.recibidas) {
    return (
      <div className="rounded-xl border border-dashed border-zinc-300 px-4 py-3 text-sm text-zinc-500">
        <b className="font-semibold text-zinc-700">{tipo.nombre}.</b>{' '}
        {e.hoy ? `No viene en lo que entregaste; el agente conserva lo que ya tiene (${contar(e.hoy, tipo.uno, tipo.varios)}).` : 'No encontré nada de esto todavía.'}
      </div>
    )
  }
  const visibles = todo ? e.muestra : e.muestra.slice(0, FILAS)
  return (
    <div className="overflow-hidden rounded-xl border border-zinc-200">
      <div className="flex flex-wrap items-baseline justify-between gap-2 px-4 py-3">
        <div className="text-sm font-semibold text-zinc-800">{tipo.nombre}: {contar(e.recibidas, tipo.uno, tipo.varios)}</div>
        <div className="text-xs text-zinc-500">{resumenCambios(e)}</div>
      </div>
      <Table className="table-fixed">
        <TableBody>{visibles.map((f, i) => (
          <TableRow key={i} className="align-top">
            <TableCell className="w-2/5 px-4 py-1.5 align-top whitespace-normal font-medium text-zinc-800 break-words">{f.titulo === f.valor ? '' : f.titulo}</TableCell>
            <TableCell className="px-2 py-1.5 align-top whitespace-normal text-zinc-700 break-words">{f.valor}{f.detalle && <span className="text-zinc-500"> · {f.detalle}</span>}</TableCell>
            <TableCell className="w-24 px-4 py-1.5 align-top whitespace-normal text-right text-xs text-zinc-500">{ESTADO[f.estado]}</TableCell>
          </TableRow>))}</TableBody>
      </Table>
      {e.muestra.length > FILAS && (
        <div className="border-t border-zinc-100 px-4 py-2 text-xs text-zinc-500">
          <Button variant="link" type="button" onClick={() => setTodo((v) => !v)} aria-expanded={todo} className="px-0 py-0 text-xs font-semibold">
            {todo ? 'Ver menos' : `Ver ${e.muestra.length === e.recibidas ? 'todo' : `los primeros ${e.muestra.length}`}`}
          </Button>
          {todo && e.recibidas > e.muestra.length && <> · y {e.recibidas - e.muestra.length} más que no se muestran</>}
        </div>
      )}
      {e.detalle_cambios.length > 0 && (
        <details className="border-t border-zinc-100 px-4 py-2 text-sm" open={e.detalle_cambios.length <= 5}>
          <summary className="cursor-pointer font-semibold text-zinc-700">Qué cambia</summary>
          <ul className="mt-2 space-y-2">{e.detalle_cambios.map((c, i) => (
            <li key={i} className="text-xs break-words">
              <div className="text-zinc-500"><span className="font-semibold">Hoy:</span> {c.antes}</div>
              <div className="text-zinc-800"><span className="font-semibold">Quedará:</span> {c.ahora}</div>
            </li>))}</ul>
        </details>
      )}
      {e.detalle_se_quitan.length > 0 && (
        <p className="border-t border-zinc-100 px-4 py-2 text-xs text-red-700">
          No {e.se_quitan === 1 ? 'viene' : 'vienen'} en lo que entregaste: {e.detalle_se_quitan.slice(0, 10).join(', ')}
          {e.se_quitan > 10 && ` y ${e.se_quitan - 10} más`}.
        </p>
      )}
    </div>
  )
}

function Faltantes({ faltan, onResponder }) {
  if (!faltan.length) return null
  return (
    <div>
      <h3 className="text-sm font-semibold text-zinc-800">Esto no lo encontré</h3>
      <p className="text-xs text-zinc-500">Son datos que un cliente suele preguntar. Escríbelos aquí en una línea, o déjalos en blanco y complétalos después.</p>
      <div className="mt-3 grid gap-3 lg:grid-cols-2">
        {faltan.map((f) => (
          <label key={f.clave} className="block text-xs font-semibold text-zinc-700">{f.etiqueta}
            <Input defaultValue={f.respuesta} className="mt-1 w-full font-normal" aria-invalid={!!f.error}
              onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur() }}
              onBlur={(e) => { const v = e.target.value.trim(); if (v !== f.respuesta) onResponder({ [`falta:${f.clave}`]: v }) }} />
            {f.error && <span role="alert" className="mt-1 block font-normal text-red-700">No entra: {f.error}</span>}
          </label>
        ))}
      </div>
    </div>
  )
}

function NoEntran({ lista, total }) {
  if (!total) return null
  return (
    <details className="neu neu-tile px-4 py-3 text-sm" open={total <= 5}>
      <summary className="cursor-pointer font-semibold text-zinc-800">{contar(total, 'línea no entra', 'líneas no entran')}</summary>
      <ul className="mt-2 space-y-2">
        {lista.map((n, i) => (
          <li key={i} className="text-xs text-zinc-600 break-words"><b className="font-semibold">{n.texto}</b>: {n.motivo} <span className="text-zinc-500">({n.origen})</span></li>
        ))}
        {total > lista.length && <li className="text-xs text-zinc-500">y {total - lista.length} más</li>}
      </ul>
    </details>
  )
}

export default function EntradaUnica({ client, onApplied }) {
  const [r, setR] = useState(null)
  const [error, setError] = useState(null)
  const [ocupado, setOcupado] = useState(false)
  const [enCola, setEnCola] = useState(0)
  const [hecho, setHecho] = useState(null)
  // Cada respuesta cambia el token: van en fila, cada una con el token que dejó la anterior.
  const token = useRef(null)
  const cola = useRef(Promise.resolve())
  const vivo = useRef(true)
  const titulo = useRef(null)
  useEffect(() => { vivo.current = true; return () => { vivo.current = false } }, [])

  const mostrar = (d) => { token.current = d.token; setR(d) }
  const cerrar = () => { token.current = null; setR(null) }
  // 404/410: la revisión venció o el servidor se reinició. Los archivos siguen elegidos: se vuelve a leer.
  const fallo = (e) => { if (e.status === 404 || e.status === 410) cerrar(); setError(e.message) }

  const leer = async (archivos, pegado) => {
    setOcupado(true); setError(null); setHecho(null)
    try {
      const listos = await Promise.all(archivos.map(async (f) => ({ filename: f.name, content_base64: await leerBase64(f) })))
      const d = await api.onboardingEntrada(client, { archivos: listos, pegado })
      if (!vivo.current) return
      mostrar(d)
      requestAnimationFrame(() => titulo.current?.focus())
    } catch (e) { setError(e.message) } finally { setOcupado(false) }
  }

  const responder = (respuestas) => {
    setEnCola((n) => n + 1); setError(null)
    cola.current = cola.current.then(async () => {
      if (!token.current) return
      try {
        const d = await api.onboardingResponder(client, token.current, respuestas)
        if (vivo.current && token.current) mostrar(d)
      } catch (e) { if (vivo.current) fallo(e) }
    }).finally(() => { if (vivo.current) setEnCola((n) => n - 1) })
  }

  const confirmar = async () => {
    setOcupado(true); setError(null)
    try {
      setHecho(await api.onboardingConfirmar(client, token.current))
      cerrar()
      toast.success('Listo: el agente ya usa esta información')
      onApplied()
    } catch (e) { fallo(e) } finally { setOcupado(false) }
  }

  const bloqueo = motivoBloqueo(r)
  const omitibles = preciosPorOmitir(r?.preguntas)
  const trabajando = ocupado || enCola > 0

  return (
    <Card className="p-6">
      <Eyebrow>{r ? 'Revisa antes de confirmar' : 'Empieza aquí'}</Eyebrow>
      <SectionTitle className="mt-1"><span ref={titulo} tabIndex={-1} className="outline-none">{r ? 'Esto fue lo que entendí' : 'Entrega lo que ya tienes'}</span></SectionTitle>
      <p className="mt-1 mb-5 text-sm text-zinc-500">
        {r ? 'Todavía no se ha guardado nada. El agente usará esto solo cuando confirmes.'
          : 'Tu lista de precios, tus preguntas frecuentes, los datos de tu negocio. ASXUM reconoce qué es cada cosa y te muestra el resultado antes de guardar.'}
      </p>

      {hecho && !r && (
        <div className="mb-5"><Aviso tono="ok" role="status">
          Guardado (ficha v{hecho.version}): {TIPOS.filter((t) => hecho.aplicadas[t.clave]).map((t) => contar(hecho.aplicadas[t.clave], t.uno, t.varios)).join(', ')}.
          {' '}Abajo ves qué queda para activar el agente.
        </Aviso></div>
      )}
      {error && <div className="mb-5"><Aviso tono="error" role="alert">{error}</Aviso></div>}

      {/* Se oculta, no se desmonta: «Volver» conserva los archivos elegidos. */}
      <div hidden={!!r}><Entregar key={hecho?.version || 0} client={client} ocupado={ocupado} onLeer={leer} /></div>

      {r && (
        <div className="space-y-6">
          <div className="space-y-3">{r.fuentes.map((f, i) => <Fuente key={i} f={f} onResponder={responder} />)}</div>

          {r.preguntas.length > 0 && (
            <div>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <h3 className="text-sm font-semibold text-zinc-800">
                  {r.pendientes ? `Necesito que confirmes ${contar(r.pendientes, 'cosa', 'cosas')}` : 'Todo respondido'}
                </h3>
                {omitibles.length > 0 && (
                  <Button variant="ghost" onClick={() => responder(Object.fromEntries(omitibles.map((id) => [id, 'omitir'])))}>
                    Dejar fuera los {omitibles.length} sin precio claro
                  </Button>
                )}
              </div>
              <div className="mt-3 space-y-2">
                {ordenarPreguntas(r.preguntas).map((p) => <Pregunta key={p.id} p={p} onResponder={responder} />)}
              </div>
            </div>
          )}

          <div className="space-y-3">
            <h3 className="text-sm font-semibold text-zinc-800">Lo que sabrá el agente</h3>
            {r.precios_con_iva != null && r.entendido.catalogo.recibidas > 0 && (
              <p className="text-xs text-zinc-500">Precios {r.precios_con_iva ? 'finales, con IVA incluido' : 'netos: el agente aclara que se suma IVA'}.</p>
            )}
            {r.avisos.map((a) => <p key={a} className="text-xs text-amber-800">Ojo: {a}.</p>)}
            {TIPOS.map((t) => <Entendido key={t.clave} tipo={t} e={r.entendido[t.clave]} />)}
          </div>

          <NoEntran lista={r.no_entran} total={r.no_entran_total} />
          <Faltantes faltan={r.faltan} onResponder={responder} />

          <div className="flex flex-wrap items-center gap-3 border-t border-zinc-200 pt-4">
            <Button variant="accent" onClick={confirmar} disabled={!r.puede_aplicar || trabajando}>
              {trabajando ? <Spinner /> : <Check size={14} />} Confirmar y cargar al agente
            </Button>
            <Button variant="ghost" disabled={ocupado} onClick={() => { cerrar(); setError(null) }}>Volver y cambiar lo que entregué</Button>
            {bloqueo && <span className="text-sm text-zinc-500">{bloqueo}</span>}
          </div>
        </div>
      )}
    </Card>
  )
}
