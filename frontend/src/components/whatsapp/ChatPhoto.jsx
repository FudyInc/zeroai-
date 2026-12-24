import { useEffect, useRef, useState } from 'react'
import { ImageOff } from 'lucide-react'
import { Dialog, DialogContent, DialogTitle, DialogTrigger } from '../ui/dialog'
import { isPhotoType, photoReason } from './chat-photo'

/* Foto de un mensaje. Un <img src> directo no lleva la sesión, así que los bytes
   llegan por `load(messageId, signal)` y se muestran desde un object URL propio.
   Se piden recién al entrar en pantalla. La caja mide siempre lo mismo: cargar una
   foto no empuja los mensajes que se están leyendo. */
export default function ChatPhoto({ messageId, label, load }) {
  const box = useRef(null)
  const loader = useRef(load)
  loader.current = load
  const [seen, setSeen] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [photo, setPhoto] = useState({})

  useEffect(() => {
    const observer = new IntersectionObserver(entries => {
      if (!entries.some(entry => entry.isIntersecting)) return
      setSeen(true)
      observer.disconnect()
    })
    observer.observe(box.current)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    if (!seen) return
    const request = new AbortController()
    let url = ''
    setPhoto({})
    loader.current(messageId, request.signal).then(blob => {
      if (request.signal.aborted) return
      if (!isPhotoType(blob.type)) throw { reason: 'El archivo recibido no es una foto.' }
      url = URL.createObjectURL(blob)
      setPhoto({ url })
    }).catch(error => {
      if (!request.signal.aborted) setPhoto({ failed: true, reason: photoReason(error) })
    })
    return () => {
      request.abort()
      if (url) URL.revokeObjectURL(url)
    }
  }, [seen, attempt, messageId])

  return (
    <div ref={box} className="mb-1 h-52 w-64 max-w-full overflow-hidden rounded-md bg-(--wa-active)">
      {photo.failed ? (
        <div className="flex h-full flex-col items-center justify-center gap-1.5 px-4 text-center text-(--wa-bubble-text)">
          <ImageOff size={22} aria-hidden="true" className="text-(--wa-meta)" />
          <p className="text-sm font-medium">Foto no disponible</p>
          {photo.reason && <p className="line-clamp-3 text-xs">{photo.reason}</p>}
          <button type="button" onClick={() => setAttempt(attempt + 1)}
            className="focus-ring mt-1 rounded-full border border-(--wa-divider) bg-(--wa-panel) px-3 py-1 text-xs font-medium text-[var(--text)] hover:bg-(--wa-hover)">
            Reintentar
          </button>
        </div>
      ) : photo.url ? (
        <Dialog>
          <DialogTrigger aria-label={'Ampliar ' + label.toLowerCase()}
            className="focus-ring focus-visible:outline-offset-[-3px] block size-full cursor-zoom-in">
            <img src={photo.url} alt={label} className="size-full object-cover"
              onError={() => setPhoto({ failed: true, reason: 'El archivo recibido está dañado.' })} />
          </DialogTrigger>
          <DialogContent aria-describedby={undefined} className="w-max max-w-[92vw] sm:max-w-[92vw] gap-3 p-4">
            <DialogTitle className="pr-10 text-base">{label}</DialogTitle>
            <img src={photo.url} alt={label} className="max-h-[78dvh] max-w-full rounded-control object-contain" />
          </DialogContent>
        </Dialog>
      ) : (
        <div className="grid h-full animate-pulse place-items-center text-sm text-(--wa-bubble-text)">Cargando foto…</div>
      )}
    </div>
  )
}
