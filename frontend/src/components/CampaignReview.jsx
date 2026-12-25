import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Sparkles, AlertTriangle, Copy, ImageOff } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '../lib/api'
import { errorText } from '../lib/util'
import { Card, Button, Badge, Spinner, Eyebrow, SectionTitle } from './ui'
import { WorkspaceSectionHeading } from './WorkspaceHero'
import { money, num, finite, comparisonTone } from '../lib/ads'

/* «Antes de volver a publicar»: Claude compara los anuncios ya pagados, también los
   terminados. Corre solo a pedido porque gasta saldo; el resultado queda guardado. */

const FIELD = { inicio: 'Primeros segundos', portada: 'Portada', texto: 'Texto', titulo: 'Título', llamado: 'Botón', publico: 'Público', ubicacion: 'Ubicación' }
const TOPIC = { ubicacion: 'Dónde mostrarlo', edad: 'Edad y género', region: 'Región' }

async function copy(text) {
  try { await navigator.clipboard.writeText(text); toast.success('Texto copiado') }
  catch { toast.error('No se pudo copiar') }
}

export function CampaignReview({ client, live }) {
  const qc = useQueryClient()
  const [busyFor, setBusyFor] = useState(null)
  const [failure, setFailure] = useState(null)
  const key = ['campaign-review', client]
  const { data, isLoading, error } = useQuery({ queryKey: key, queryFn: () => api.campaignReview(client), enabled: !!client, retry: false })
  const review = data?.review
  const paused = data?.paused
  const busy = busyFor === client
  const failed = failure?.client === client ? failure.message : null

  const run = async () => {
    const target = client
    setBusyFor(target)
    setFailure(null)
    try {
      const result = await api.runCampaignReview(target)
      qc.setQueryData(['campaign-review', target], result)
      toast.success(result.review.reused ? 'Meta no tiene datos nuevos: se mantiene este análisis, sin costo' : 'Análisis listo')
    } catch (e) {
      setFailure({ client: target, message: errorText(e) })
      // Si se cortó la conexión, el servidor pudo alcanzar a guardarlo: se vuelve a leer.
      qc.invalidateQueries({ queryKey: ['campaign-review', target] })
    }
    finally { setBusyFor((current) => (current === target ? null : current)) }
  }

  return (
    <section className="workspace-section" id="antes-de-publicar">
      <WorkspaceSectionHeading title="Antes de volver a publicar"
        description="Claude compara tus anuncios de los últimos meses, también los terminados, y te dice qué repetir y qué cambiar.">
        {!paused && <Button variant={review ? 'soft' : 'accent'} onClick={run} disabled={busy || isLoading || !live}>
          {busy ? <Spinner /> : <Sparkles size={15} />} {busy ? 'Analizando…' : review ? 'Actualizar análisis' : 'Analizar mis anuncios'}
        </Button>}
      </WorkspaceSectionHeading>
      <div aria-live="polite">
        {busy && <p className="text-sm text-zinc-500 mb-3">Claude está revisando cifras, textos y portadas. Puede tardar cerca de un minuto.</p>}
      </div>
      {paused && <p className="text-sm text-zinc-500 mb-3">{paused}</p>}
      {(failed || error) && (
        <Card role="alert" className="p-4 mb-3 text-sm text-amber-800 flex items-start gap-2">
          <AlertTriangle size={16} className="shrink-0 mt-0.5" /><span className="break-words">{failed || errorText(error)}</span>
        </Card>
      )}
      {review ? <Result review={review} /> : !busy && !isLoading && !error && !paused && (
        <Card className="p-6 text-sm text-zinc-500">
          {live ? 'Todavía no hay un análisis. Usa el saldo de Claude, el mismo del agente de WhatsApp: cada uno cuesta cerca de 10 centavos de dólar.'
            : 'Para analizar, se necesitan datos de Meta.'}
        </Card>
      )}
    </section>
  )
}

function Result({ review }) {
  const pieces = review.pieces || []
  const name = (id) => pieces.find((p) => p.id === id)?.nombre || id
  const ad = review.anuncio_nuevo
  const test = review.prueba
  const budget = review.test_budget || {}
  const fullText = ad && [ad.titulo, ad.texto].filter(Boolean).join('\n\n')
  return (
    <div className="space-y-4">
      <Card className="p-5 border-champagne bg-champagne/20">
        {review.diagnostico && <p className="text-sm text-zinc-800 leading-relaxed max-w-prose">{review.diagnostico}</p>}
        <p className="text-xs text-zinc-500 mt-3">
          Hecho con Claude el {new Date(review.at).toLocaleString('es-CL', { day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit', timeZone: 'America/Santiago' })}
          {finite(review.cost_usd) && ` · Costó US$ ${Number(review.cost_usd).toLocaleString('es-CL', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`}
          {review.descartadas > 0 && ` · Se quitaron ${review.descartadas} ${review.descartadas === 1 ? 'frase' : 'frases'} con cifras que no vienen de Meta`}
        </p>
      </Card>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-3">
        {pieces.map((p) => <Piece key={p.id} piece={p} repeat={(review.repetir || []).find((r) => r.pieza === p.id)} />)}
      </div>

      {review.cambios?.length > 0 && (
        <Card className="p-5">
          <SectionTitle className="mb-1">Qué cambiar, en orden</SectionTitle>
          <ol className="divide-y divide-zinc-100">
            {review.cambios.map((c, i) => (
              <li key={i} className="py-4 last:pb-0 grid grid-cols-1 md:grid-cols-[200px_1fr] gap-2 md:gap-5">
                <div className="min-w-0">
                  <div className="text-sm font-semibold text-brand">{i + 1}. {FIELD[c.campo] || c.campo}</div>
                  <div className="text-xs text-zinc-500 mt-0.5 line-clamp-2">{name(c.pieza)}</div>
                </div>
                <div className="min-w-0 max-w-prose">
                  <p className="text-sm text-zinc-500">{c.problema}</p>
                  <p className="text-sm text-zinc-800 mt-1.5 whitespace-pre-line">{c.propuesta}</p>
                  <p className="text-xs text-zinc-500 mt-1.5">Por qué: {c.por_que}</p>
                </div>
              </li>
            ))}
          </ol>
        </Card>
      )}

      {ad && (
        <Card className="p-5">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <SectionTitle>Texto listo para publicar</SectionTitle>
            <Button variant="soft" onClick={() => copy(fullText)}><Copy size={14} /> Copiar</Button>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-[1fr_260px] gap-5">
            <p className="text-sm text-zinc-800 whitespace-pre-line break-words min-w-0">{fullText}</p>
            <div className="space-y-3 text-sm text-zinc-600">
              <div><Eyebrow>Basado en</Eyebrow><p className="mt-1">{name(ad.basado_en)}</p></div>
              {ad.primeros_3_segundos && <div><Eyebrow>Lo primero que se ve</Eyebrow><p className="mt-1">{ad.primeros_3_segundos}</p></div>}
              {ad.llamado && <div><Eyebrow>Botón</Eyebrow><p className="mt-1">{ad.llamado}</p></div>}
            </div>
          </div>
        </Card>
      )}

      {test && (
        <Card className="p-5">
          <SectionTitle className="mb-1">La prueba que conviene hacer</SectionTitle>
          <p className="text-sm text-zinc-600 max-w-prose">{test.que_cambia}</p>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-5 mt-4">
            <div><Eyebrow>Versión A</Eyebrow><p className="text-sm mt-1">{test.version_a}</p></div>
            <div><Eyebrow>Versión B</Eyebrow><p className="text-sm mt-1">{test.version_b}</p></div>
          </div>
          {finite(budget.gasto_por_version_clp) && (
            <p className="text-xs text-zinc-500 mt-4 max-w-prose">
              Gasta lo mismo en las dos, cerca de {money(budget.gasto_por_version_clp)} cada una{finite(budget.conversaciones_esperadas) && `: unas ${num(budget.conversaciones_esperadas)} conversaciones si rinden como tu mejor anuncio`}. Con ese gasto solo se nota una diferencia grande; si quedan parecidas, no hay ganadora.
            </p>
          )}
        </Card>
      )}

      {(review.segmentacion?.length > 0 || review.falta_saber?.length > 0) && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {review.segmentacion?.length > 0 && (
            <Card className="p-5 space-y-4">
              <SectionTitle>A quién y dónde</SectionTitle>
              {review.segmentacion.map((s, i) => (
                <div key={i}>
                  <Eyebrow>{TOPIC[s.tema] || s.tema}</Eyebrow>
                  <p className="text-sm text-zinc-800 mt-1">{s.recomendacion}</p>
                  <p className="text-xs text-zinc-500 mt-1">Por qué: {s.por_que}</p>
                </div>
              ))}
            </Card>
          )}
          {review.falta_saber?.length > 0 && (
            <Card className="p-5">
              <SectionTitle className="mb-2">Lo que falta saber</SectionTitle>
              <ul className="list-disc pl-4 space-y-2 text-sm text-zinc-600">{review.falta_saber.map((f, i) => <li key={i}>{f}</li>)}</ul>
            </Card>
          )}
        </div>
      )}
      <p className="text-xs text-zinc-400">Son recomendaciones: nada se publica, se edita ni se gasta en Meta desde aquí.</p>
    </div>
  )
}

function Piece({ piece: p, repeat }) {
  const [broken, setBroken] = useState(false)   // las miniaturas de Meta vencen
  const rows = [
    ['Gastado', money(p.gasto_clp)],
    ['Conversaciones', num(p.conversaciones)],
    ['Costo por conversación', money(p.costo_conversacion_clp)],
    ['Costo con 3 o más mensajes', money(p.costo_conversacion_avanzada_clp)],
  ]
  if (p.tipo === 'video' && finite(p.pct_vio_3s)) rows.push(['Vio 3 segundos', `${Number(p.pct_vio_3s).toLocaleString('es-CL')}%`])
  return (
    <Card className="p-4 min-w-0">
      <div className="flex gap-3">
        <div className="w-16 h-16 shrink-0 rounded-lg overflow-hidden border border-zinc-200 bg-zinc-100 grid place-items-center">
          {p.thumb && !broken ? <img src={p.thumb} alt="" className="w-full h-full object-cover" onError={() => setBroken(true)} />
            : <ImageOff size={18} className="text-zinc-400" aria-label="Sin imagen" />}
        </div>
        <div className="min-w-0">
          <div className="text-sm font-semibold text-brand line-clamp-2">{p.nombre}</div>
          <div className="text-xs text-zinc-500 mt-0.5 ">{p.id} · {p.tipo} · {p.veces_publicada === 1 ? 'publicado 1 vez' : `publicado ${p.veces_publicada} veces`}</div>
        </div>
      </div>
      <dl className="mt-3 space-y-1.5 text-sm">
        {rows.map(([l, v]) => (
          <div key={l} className="flex justify-between gap-3"><dt className="text-zinc-500">{l}</dt><dd className="tabular-nums font-medium">{v}</dd></div>
        ))}
      </dl>
      <div className="mt-3 flex flex-wrap gap-1.5">
        {repeat && <Badge color="#16a34a">Repetir</Badge>}
        <Badge color={comparisonTone(p.comparacion)}>{p.comparacion.charAt(0).toUpperCase() + p.comparacion.slice(1)}</Badge>
      </div>
      {repeat && <p className="text-xs text-zinc-500 mt-2">{repeat.por_que}</p>}
    </Card>
  )
}
