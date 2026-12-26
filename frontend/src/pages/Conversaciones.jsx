import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { api } from '../lib/api'
import { useApp } from '../App'
import WhatsAppInbox from '../components/whatsapp/WhatsAppInbox'
import { Card, pageState, Skeleton } from '../components/ui'
import './whatsapp.css'

/* La bandeja de WhatsApp para el dueño del negocio: leer, tomar un chat y responder. */
export default function Conversaciones() {
  const { client } = useApp()
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['whatsapp-readiness', client], queryFn: () => api.whatsappReadiness(client), enabled: !!client,
  })
  const gate = pageState({ isLoading: isLoading || !client, error, onRetry: refetch, skeleton: <Skeleton className="h-96 w-full" /> })
  if (gate) return gate
  if (!data.number_bound) return (
    <Card className="p-8 text-center text-sm text-zinc-500">
      Aquí verás tus chats cuando vincules tu WhatsApp. <Link to="/conectar" className="font-semibold text-gold-deep underline underline-offset-2">Conectarlo ahora</Link>
    </Card>
  )
  return <div className="wa-page"><WhatsAppInbox client={client} expectedNumber={data.number} responseMode={data.response_mode} atencion={false} /></div>
}
