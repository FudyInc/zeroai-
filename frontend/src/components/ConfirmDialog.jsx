import { useRef, useState } from 'react'
import { Button } from './ui'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from './ui/dialog'

/* Confirmación de un cambio delicado. Dice qué pasará y a quién (`children`), y el foco
   parte en Cancelar: un Enter apurado no confirma nada. `onConfirm` puede ser asíncrona;
   mientras corre, el diálogo queda abierto y bloqueado. Se monta solo al preguntar. */
export default function ConfirmDialog({ title, confirmLabel, destructive, onConfirm, onClose, children }) {
  const cancel = useRef(null)
  const opener = useRef(null)
  const [busy, setBusy] = useState(false)
  const confirm = async () => {
    setBusy(true)
    try { await onConfirm() } finally { onClose() }
  }
  return (
    <Dialog open onOpenChange={(open) => { if (!open && !busy) onClose() }}>
      <DialogContent role="alertdialog" hideClose
        onOpenAutoFocus={(e) => { e.preventDefault(); opener.current = document.activeElement; cancel.current?.focus() }}
        onCloseAutoFocus={(e) => { e.preventDefault(); opener.current?.focus?.() }}>
        <DialogHeader className="pr-0">
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription asChild><div className="space-y-2">{children}</div></DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button ref={cancel} variant="outline" onClick={onClose} disabled={busy}>Cancelar</Button>
          <Button variant={destructive ? 'destructive' : 'primary'} onClick={confirm} disabled={busy}>
            {busy ? 'Guardando…' : confirmLabel}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
