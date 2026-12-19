# deploy/ — unidades de systemd del PC

Hay dos mundos y no se mezclan:

| mundo | dónde vive instalado | se maneja con | unidades |
|---|---|---|---|
| **sistema** | `/etc/systemd/system/` | `sudo systemctl ...` | zero-backend, zero-tunnel, zero-salud (+ timer), zero-aviso-falla@ |
| **usuario** | `~/.config/systemd/user/` | `systemctl --user ...` (sin sudo) | zero-dashboard, zero-dia, zero-golden, zero-respaldo, zero-estado, pooledge-excel-sync, zero-aviso-falla@ |

La versión del servidor (VM) está aparte, en `deploy/servidor/`.

## Una sola fuente de verdad para la salud

`scripts/revisar-salud.py` corre cada 30 min desde **`zero-salud.timer` de SISTEMA**
(`deploy/zero-salud.service`, que ya trae `XDG_RUNTIME_DIR` para mirar los servicios de
usuario). No debe existir una copia en `~/.config/systemd/user/`: con las dos corriendo se
revisa y se avisa dos veces. Para quitar la de usuario:

```bash
systemctl --user disable --now zero-salud.timer
rm ~/.config/systemd/user/zero-salud.service ~/.config/systemd/user/zero-salud.timer
systemctl --user daemon-reload
```

## Aviso inmediato por falla (evento, no reloj)

`scripts/aviso-falla.py <unidad>` avisa por el mismo canal que la salud, con las últimas
líneas del journal. Lo dispara `OnFailure=zero-aviso-falla@%n.service` en cada unidad.
Hace falta la plantilla en CADA manager:

```bash
# sistema (sudo)
sudo cp deploy/zero-aviso-falla@.service /etc/systemd/system/

# usuario (sin sudo): la plantilla se instala sin el ".user"
cp deploy/zero-aviso-falla@.user.service ~/.config/systemd/user/zero-aviso-falla@.service
```

Anti-spam: el mismo aviso de la misma unidad no se repite antes de
`AVISO_FALLA_REPETIR_MINUTOS` (`zero/config.py`).

`RestartSteps=` y `RestartMaxDelaySec=` exigen systemd >= 254 (`systemctl --version`); en
versiones menores se ignoran con un warning y queda el `RestartSec` fijo.

Un servicio con `Restart=` que se reinicia en bucle no pasa por `failed`, así que
`OnFailure=` solo salta en los que tienen límite de arranques (dashboard). El backend y el
túnel no se rinden nunca (atienden clientes) y su bucle lo detecta `revisar-salud.py`
leyendo `NRestarts`.

## Después de editar una unidad del repo

Copiar el archivo a su carpeta instalada y `daemon-reload` del manager que corresponda.
Nada de esto se aplica solo.
