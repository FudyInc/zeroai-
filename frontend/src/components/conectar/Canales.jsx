import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ExternalLink, Unplug } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '../../lib/api'
import { CLAVE_META, estadoWhatsapp, proveedorDeCorreo, telefono } from '../../lib/conectar'
import ChannelIcon from '../ChannelIcon'
import { Badge, Button, Card, Input, SectionTitle, Select, Spinner } from '../ui'

/* Las cuatro conexiones del negocio. Cada tarjeta dice si está conectada y trae un solo
   botón para avanzar; lo técnico (puertos, servidores, tokens) lo resuelve el servidor. */

const LISTO = '#16a34a'
const FALTA = '#b45309'
const NEUTRO = '#71717a'

function Canal({ canal, titulo, para, estado, color, children }) {
  return (
    <Card className="p-6 flex flex-col gap-4 min-w-0">
      <div>
        <div className="mb-3 flex items-start justify-between gap-3">
          <div aria-hidden="true" className="neu neu-control grid h-11 w-11 shrink-0 place-items-center rounded-xl"><ChannelIcon channel={canal} /></div>
          <Badge color={color} className="shrink-0">{estado}</Badge>
        </div>
        <SectionTitle>{titulo}</SectionTitle>
        <p className="mt-1 text-sm text-zinc-500">{para}</p>
      </div>
      {children}
    </Card>
  )
}

const alFallar = (e) => toast.error(e.message)

export function CanalWhatsapp({ client, bloqueado, onCambio }) {
  const qc = useQueryClient()
  const clave = ['conectar-whatsapp', client]
  const { data, error } = useQuery({
    queryKey: clave, queryFn: () => api.conectarWhatsapp(client), retry: false,
    // Mientras se vincula, el código cambia cada pocos segundos; ya conectado basta vigilar.
    refetchInterval: (q) => (q.state.data?.state === 'sin_iniciar' ? false : q.state.data?.vinculado ? 30000 : 3000),
  })
  const iniciar = useMutation({
    mutationFn: () => api.conectarWhatsappIniciar(client),
    onSuccess: (d) => { qc.setQueryData(clave, d); onCambio() }, onError: alFallar,
  })
  const guardar = useMutation({
    mutationFn: () => api.conectarWhatsappNumero(client),
    onSuccess: () => { qc.invalidateQueries({ queryKey: clave }); onCambio(); toast.success('WhatsApp conectado. Tu agente sigue apagado hasta que lo enciendas.') },
  })
  const e = estadoWhatsapp(data)
  // Al escanear, el número se guarda solo, una vez por teléfono. Cambiar uno ya guardado sí se pregunta.
  const intentado = useRef(null)
  useEffect(() => {
    if (e.clave !== 'confirmando' || bloqueado || intentado.current === data.account) return
    intentado.current = data.account
    guardar.mutate()
  }, [e.clave, data?.account]) // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <Canal canal="wa" titulo="WhatsApp" para="El número desde el que tu agente responde." estado={e.texto} color={e.clave === 'listo' ? LISTO : FALTA}>
      {error && <p role="alert" className="text-sm text-rose-600">{error.message}</p>}
      {e.clave === 'inicio' && !bloqueado && (
        <Button variant="accent" className="self-start" onClick={() => iniciar.mutate()} disabled={iniciar.isPending}>
          {iniciar.isPending ? <><Spinner /> Preparando…</> : 'Conectar WhatsApp'}
        </Button>
      )}
      {e.clave === 'espera' && <p className="flex items-center gap-2 text-sm text-zinc-500"><Spinner /> Puede tardar hasta un minuto.</p>}
      {e.clave === 'qr' && (
        <div className="flex flex-wrap items-start gap-5">
          <img src={data.qr} alt="Código QR para vincular WhatsApp" className="h-52 w-52 shrink-0 rounded-xl bg-white p-2" />
          <div className="min-w-[12rem] flex-1 text-sm text-zinc-600">
            <ol className="list-decimal space-y-1.5 pl-5">
              <li>Abre WhatsApp en el teléfono del negocio.</li>
              <li>Entra a <b>Dispositivos vinculados</b>.</li>
              <li>Toca <b>Vincular un dispositivo</b> y escanea este código.</li>
            </ol>
            <p className="mt-3 text-xs text-zinc-500">¿Estás en ese mismo teléfono? Abre esta página en un computador para poder escanear.</p>
          </div>
        </div>
      )}
      {e.clave === 'listo' && <p className="text-sm text-zinc-600">Número: <b>{telefono(data.numero)}</b>. Para desvincularlo, hazlo en tu teléfono desde Dispositivos vinculados.</p>}
      {e.clave === 'otro_numero' && (
        <div className="space-y-3 text-sm text-zinc-600">
          <p>Vinculaste {telefono(data.account)}, pero el negocio usa {telefono(data.numero)}.</p>
          <Button variant="soft" onClick={() => guardar.mutate()} disabled={guardar.isPending}>Usar {telefono(data.account)}</Button>
        </div>
      )}
      {e.clave === 'error' && <p className="text-sm text-zinc-600">El código venció o el teléfono rechazó la conexión. En un momento aparece uno nuevo.</p>}
      {guardar.isError && (
        <div className="space-y-3" role="alert">
          <p className="text-sm text-rose-600">{guardar.error.message}</p>
          <Button variant="soft" onClick={() => guardar.mutate()} disabled={guardar.isPending}>Reintentar</Button>
        </div>
      )}
      {(e.clave === 'inicio' || e.clave === 'qr') && (
        <p className="text-xs text-zinc-500">Conviene usar el número del negocio, no el personal. Nadie recibe respuestas automáticas hasta que enciendas el agente.</p>
      )}
    </Canal>
  )
}

export function CanalCorreo({ client, correo, bloqueado, onCambio }) {
  const [abierto, setAbierto] = useState(false)
  const [f, setF] = useState({ correo: '', clave: '', proveedor: '' })
  const reconocido = proveedorDeCorreo(f.correo, correo.proveedores)
  const proveedor = reconocido || correo.proveedores.find((p) => p.id === f.proveedor)
  const conectar = useMutation({
    mutationFn: () => api.conectarCorreo(client, { ...f, proveedor: proveedor?.id || '' }),
    onSuccess: () => { setF({ correo: '', clave: '', proveedor: '' }); setAbierto(false); onCambio(); toast.success('Correo conectado') },
  })
  const quitar = useMutation({ mutationFn: () => api.conectarCorreoQuitar(client), onSuccess: onCambio, onError: alFallar })
  const enviar = (ev) => { ev.preventDefault(); conectar.mutate() }
  return (
    <Canal canal="email" titulo="Correo" para="Para escribirles a tus clientes desde tu dirección." estado={correo.conectado ? 'Conectado' : 'Opcional'} color={correo.conectado ? LISTO : NEUTRO}>
      {correo.conectado ? (
        <div className="flex flex-wrap items-center justify-between gap-3 text-sm text-zinc-600">
          <span className="min-w-0 break-all">Desde <b>{correo.cuenta}</b></span>
          {!bloqueado && <Button variant="ghost" onClick={() => quitar.mutate()} disabled={quitar.isPending}><Unplug size={14} /> Desconectar</Button>}
        </div>
      ) : bloqueado ? null : !abierto ? (
        <Button variant="soft" className="self-start" onClick={() => setAbierto(true)}>Conectar correo</Button>
      ) : (
        <form className="space-y-3" onSubmit={enviar}>
          <label className="block text-xs text-zinc-500">Tu correo
            <Input type="email" autoComplete="email" required value={f.correo} onChange={(e) => setF({ ...f, correo: e.target.value })} placeholder="ventas@tunegocio.cl" className="mt-1 w-full" />
          </label>
          {f.correo.includes('@') && !reconocido && (
            <label className="block text-xs text-zinc-500">¿Dónde está alojado?
              <Select required value={f.proveedor} onChange={(e) => setF({ ...f, proveedor: e.target.value })} className="mt-1 w-full">
                <option value="">Elige una opción</option>
                {correo.proveedores.map((p) => <option key={p.id} value={p.id}>{p.nombre}</option>)}
              </Select>
            </label>
          )}
          <label className="block text-xs text-zinc-500">Clave de aplicación
            <Input type="password" autoComplete="off" required value={f.clave} onChange={(e) => setF({ ...f, clave: e.target.value })} className="mt-1 w-full" />
          </label>
          <p className="text-xs text-zinc-500">
            No es tu contraseña normal: es una clave aparte, que puedes anular cuando quieras.{' '}
            {proveedor && <a href={proveedor.ayuda} target="_blank" rel="noreferrer" className="font-semibold text-gold-deep underline underline-offset-2">Crearla en {proveedor.nombre} <ExternalLink size={11} className="inline" aria-hidden="true" /></a>}
          </p>
          {conectar.isError && <p role="alert" className="text-sm text-rose-600">{conectar.error.message}</p>}
          <div className="flex gap-2">
            <Button type="submit" variant="accent" disabled={conectar.isPending}>{conectar.isPending ? <><Spinner /> Comprobando…</> : 'Comprobar y conectar'}</Button>
            <Button type="button" variant="ghost" onClick={() => setAbierto(false)}>Cancelar</Button>
          </div>
        </form>
      )}
    </Canal>
  )
}

/* Meta Ads e Instagram entran con el mismo permiso de Facebook: se conecta una vez y cada
   tarjeta elige lo suyo. */
export function CanalesMeta({ client, meta, instagram, bloqueado, onCambio }) {
  const opciones = useQuery({
    queryKey: ['conectar-meta', client], queryFn: () => api.conectarMetaOpciones(client),
    enabled: meta.autorizado, retry: false, staleTime: 60000,
  })
  const iniciar = useMutation({
    mutationFn: () => api.conectarMetaIniciar(client),
    onSuccess: ({ url }) => { sessionStorage.setItem(CLAVE_META, client); window.location.assign(url) }, onError: alFallar,
  })
  const quitar = useMutation({ mutationFn: () => api.conectarMetaQuitar(client), onSuccess: onCambio, onError: alFallar })
  const d = opciones.data
  const elegir = useMutation({
    mutationFn: (cambio) => api.conectarMetaElegir(client, { cuenta: d.cuenta || '', formularios: d.elegidos, ...cambio }),
    onSuccess: () => { opciones.refetch(); onCambio(); toast.success('Guardado') }, onError: alFallar,
  })
  const marcar = (id) => elegir.mutate({
    formularios: d.elegidos.includes(id) ? d.elegidos.filter((x) => x !== id) : [...d.elegidos, id] })

  const entrada = !meta.disponible
    ? <p className="text-sm text-zinc-500">Todavía no está habilitado. Te avisaremos cuando puedas conectarlo.</p>
    : bloqueado ? null
      : <Button variant="soft" className="self-start" onClick={() => iniciar.mutate()} disabled={iniciar.isPending}>Conectar con Facebook</Button>
  const cargando = opciones.isLoading && <p className="flex items-center gap-2 text-sm text-zinc-500"><Spinner /> Leyendo tu cuenta…</p>
  const fallo = opciones.isError && (
    <div className="space-y-3"><p role="alert" className="text-sm text-rose-600">{opciones.error.message}</p>{entrada}</div>
  )
  return (
    <>
      <Canal canal="meta" titulo="Meta Ads" para="Para ver cuánto gastan tus anuncios y qué traen." estado={meta.cuenta ? 'Conectado' : meta.autorizado ? 'Elige tu cuenta' : 'Opcional'} color={meta.cuenta ? LISTO : meta.autorizado ? FALTA : NEUTRO}>
        {!meta.autorizado ? entrada : cargando || fallo || (d && (
          <>
            {d.cuentas.length ? (
              <label className="block text-xs text-zinc-500">Cuenta publicitaria
                <Select value={d.cuenta || ''} disabled={bloqueado || elegir.isPending} onChange={(e) => elegir.mutate({ cuenta: e.target.value })} className="mt-1 w-full">
                  <option value="">Ninguna</option>
                  {d.cuentas.map((c) => <option key={c.id} value={c.id}>{c.name || c.id}</option>)}
                </Select>
              </label>
            ) : <p className="text-sm text-zinc-500">Tu Facebook no administra ninguna cuenta publicitaria.</p>}
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-zinc-500">
              <span>{meta.vence ? `El permiso dura hasta el ${new Date(meta.vence).toLocaleDateString('es-CL')}.` : ''}</span>
              {!bloqueado && <Button variant="ghost" size="sm" onClick={() => quitar.mutate()} disabled={quitar.isPending}><Unplug size={13} /> Desconectar Facebook</Button>}
            </div>
          </>
        ))}
      </Canal>
      <Canal canal="ig" titulo="Instagram" para="Para recibir los contactos que dejan sus datos en tus formularios." estado={instagram.formularios ? 'Conectado' : meta.autorizado ? 'Elige tus formularios' : 'Opcional'} color={instagram.formularios ? LISTO : meta.autorizado ? FALTA : NEUTRO}>
        {!meta.autorizado ? entrada : cargando || fallo || (d && (d.formularios.length ? (
          <fieldset className="space-y-2" disabled={bloqueado || elegir.isPending}>
            <legend className="mb-2 text-xs text-zinc-500">Formularios que quieres recibir</legend>
            {d.formularios.map((x) => (
              <label key={x.id} className="flex items-start gap-2 text-sm text-zinc-700">
                <input type="checkbox" className="mt-1 accent-[var(--color-gold)]" checked={d.elegidos.includes(x.id)} onChange={() => marcar(x.id)} />
                <span className="min-w-0">{x.nombre}<span className="block text-xs text-zinc-500">{x.instagram ? '@' + x.instagram : x.pagina}{x.activo ? '' : ' · inactivo'}</span></span>
              </label>
            ))}
          </fieldset>
        ) : <p className="text-sm text-zinc-500">Tus páginas no tienen formularios todavía. Los creas en el administrador de anuncios de Meta.</p>))}
      </Canal>
    </>
  )
}
