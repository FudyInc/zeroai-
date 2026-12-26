import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { KeyRound } from 'lucide-react'
import { toast } from 'sonner'
import { api, getToken } from '../../lib/api'
import { Button, Card, Input, SectionTitle } from '../ui'

const MINIMO = 12   // LOCAL_LOGIN_MIN_PASSWORD_LEN; el servidor es quien decide
const VACIO = { actual: '', nueva: '', repetida: '' }

/* El negocio cambia la contraseña con la que entra. Sus otras sesiones se cierran. */
export default function CambiarContrasena() {
  const [abierto, setAbierto] = useState(false)
  const [f, setF] = useState(VACIO)
  const cerrar = () => { setAbierto(false); setF(VACIO); cambiar.reset() }
  const cambiar = useMutation({
    mutationFn: () => api.cambiarContrasena(f.actual, f.nueva),
    onSuccess: () => { cerrar(); toast.success('Contraseña cambiada') },
  })
  const distintas = f.repetida !== '' && f.nueva !== f.repetida
  const campo = (clave, texto, autoComplete, extra) => (
    <label className="block text-xs text-zinc-500">{texto}
      <Input type="password" required maxLength={200} autoComplete={autoComplete} value={f[clave]}
        onChange={(e) => setF({ ...f, [clave]: e.target.value })} className="mt-1 w-full" {...extra} />
    </label>
  )
  return (
    <Card className="p-6 max-w-xl">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <SectionTitle>Tu contraseña</SectionTitle>
          <p className="mt-1 text-sm text-zinc-500">Cámbiala por una que solo conozcas tú.</p>
        </div>
        {!abierto && <Button variant="soft" onClick={() => setAbierto(true)}><KeyRound size={14} /> Cambiar contraseña</Button>}
      </div>
      {abierto && (
        <form className="mt-5 space-y-3" onSubmit={(e) => { e.preventDefault(); if (f.nueva === f.repetida) cambiar.mutate() }}>
          {/* Para que el navegador actualice la contraseña guardada de este usuario. */}
          <input type="text" name="username" autoComplete="username" value={(getToken() || '').split('.')[0]} readOnly hidden />
          {campo('actual', 'Contraseña actual', 'current-password', { autoFocus: true })}
          {campo('nueva', `Nueva contraseña (mínimo ${MINIMO} caracteres)`, 'new-password', { minLength: MINIMO })}
          {campo('repetida', 'Repite la nueva', 'new-password', { 'aria-invalid': distintas })}
          {distintas && <p role="alert" className="text-sm text-rose-600">Las dos contraseñas nuevas no son iguales.</p>}
          {cambiar.isError && <p role="alert" className="text-sm text-rose-600">{cambiar.error.message}</p>}
          <p className="text-xs text-zinc-500">Si tienes el panel abierto en otra pestaña o equipo, ahí tendrás que volver a entrar.</p>
          <div className="flex gap-2">
            <Button type="submit" variant="accent" disabled={cambiar.isPending || distintas}>{cambiar.isPending ? 'Guardando…' : 'Guardar contraseña'}</Button>
            <Button type="button" variant="ghost" onClick={cerrar} disabled={cambiar.isPending}>Cancelar</Button>
          </div>
        </form>
      )}
    </Card>
  )
}
