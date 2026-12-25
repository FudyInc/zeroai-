#!/usr/bin/env python3
"""Corre una tanda de trabajo autónomo: toma tareas de la cola, las ejecuta en su
workspace, las somete al juez y commitea solo lo aprobado.

    python3 scripts/tanda.py                  # simulacro: dice qué haría, no ejecuta
    python3 scripts/tanda.py --ejecutar       # de verdad
    python3 scripts/tanda.py --ejecutar --max 2 --workspace dashboard

**Simulacro por defecto, siempre.** Esto lanza agentes con permiso de escritura sobre el
código; que arranque solo por escribir mal un comando sería el peor default posible.

## Las cuatro puertas

Ninguna es opcional, y están en este orden a propósito — cada una es más cara que la
anterior, así que la barata corre primero:

1. **Aislamiento.** Si un workspace tiene `.env`, la tanda se aborta entera. Sin `.env`
   el código cae a mock: no manda correos, no toca el CRM de Supabase, no gasta en APIs.
   Ese es el único motivo por el que soltar un agente acá es aceptable — hoy se cumple
   por omisión, y esta puerta lo vuelve una condición explícita.
2. **Alcance.** Al agente se le dice qué archivos puede tocar, y después se verifica qué
   tocó de verdad. Decirlo no basta: hay que comprobarlo.
3. **Tests.** La suite completa, en el workspace, después del cambio. En rojo no pasa
   nada, sin discusión.
4. **Juez.** `prompts/juez-codigo.md` lee el diff y decide. Es la última puerta antes de
   que quede código que nadie miró.

Solo lo aprobado se commitea, y **siempre en la rama del workspace, nunca en main**. El
merge a main sigue siendo una decisión de Diego.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from zero import motor_agente
from zero import tasks                        # noqa: E402
from zero._env import load_env                # noqa: E402

REPO = Path(__file__).resolve().parent.parent
PADRE = REPO.parent

# Modelo por defecto para ejecutar y para juzgar. Haiku a propósito: las tareas de una
# tanda son acotadas y el juez decide sobre reglas objetivas — pagar Opus por eso es
# gastar lo caro en lo barato (mismo criterio que las automatizaciones sin IA).
MODELO_AGENTE = os.environ.get("TANDA_MODELO_AGENTE") or "haiku"
MODELO_JUEZ = os.environ.get("TANDA_MODELO_JUEZ") or "haiku"

# Techo de tiempo por tarea. Un agente atascado consume cuota sin producir nada, y en
# una tanda nocturna nadie lo va a ver colgado.
TIMEOUT_AGENTE = int(os.environ.get("TANDA_TIMEOUT") or 900)
TIMEOUT_TESTS = 900
TIMEOUT_BUILD = 600


def ruta_workspace(ws: str) -> Path:
    return PADRE / f"zero-{ws}"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=str(cwd), capture_output=True,
                          text=True, timeout=120).stdout.strip()


# --- Puerta 1: aislamiento ----------------------------------------------------------
# Credenciales y datos del negocio. Una sola tupla porque la usan las DOS mitades: la
# puerta que rechaza el workspace si los encuentra, y la limpieza que los saca cuando el
# agente los deja. Separadas, se desincronizan y vuelve el bloqueo.
DATOS_QUE_BLOQUEAN = (".env", "crm.json", "users.json")


def revisar_aislamiento(workspaces: Optional[List[str]] = None) -> List[str]:
    """Lista los archivos que impiden arrancar en los workspaces de la tanda."""
    nombres = DATOS_QUE_BLOQUEAN
    if any(motor_agente.motor_para(paso) == "opencode" for paso in ("ejecutor", "juez")):
        nombres = motor_agente.DATOS_SENSIBLES
    con_credenciales = []
    for ws in tasks.WORKSPACES if workspaces is None else workspaces:
        d = ruta_workspace(ws)
        for archivo in nombres:
            if os.path.lexists(d / archivo):
                con_credenciales.append(f"{ws}/{archivo}")
    return con_credenciales


def limpiar_datos_locales(ws: str) -> List[str]:
    """Saca del workspace los datos locales que el agente haya generado. Devuelve qué borró.

    Existe por un fallo medido, dos veces. El pipeline en mock escribe `crm.json` en el
    directorio actual (`main.py`: `--crm` tiene default relativo), así que cualquier
    agente que corra `python3 main.py` o la suite para verse funcionar deja el archivo
    puesto — y la corrida SIGUIENTE aborta contra la puerta de aislamiento. Pasó el
    2026-08-29 en `core` (ocho días de parálisis) y otra vez el 2026-09-05 en
    `motor-whatsapp`, con el agente de CONCIERGE.

    `git clean -fdx` sería lo obvio y es una trampa: `-x` borra TODO lo ignorado,
    incluido `frontend/node_modules/` en el workspace del dashboard — lo que además deja
    mudo el check del build en auditar.py, que se salta en silencio si no lo encuentra.
    Por eso la lista es explícita y corta.

    No toca nada versionado: son datos locales, gitignorados y regenerables.
    """
    d = ruta_workspace(ws)
    borrados = []
    for archivo in DATOS_QUE_BLOQUEAN:
        f = d / archivo
        if f.is_file():
            f.unlink()
            borrados.append(archivo)
    return borrados


def workspace_limpio(ws: str) -> Tuple[bool, str]:
    """Un worktree con cambios sin commitear no se toca: son de una persona.

    También se exige estar **al día con origin/main**. Un agente trabajando sobre una
    rama atrasada reimplementa lo que ya existe en main y produce un conflicto o, peor,
    un duplicado que nadie nota — que es exactamente cómo aparecieron los duplicados de
    `/api/vendors` y de Vercel.
    """
    d = ruta_workspace(ws)
    if not d.exists():
        return False, "no existe"
    presentes = revisar_aislamiento([ws])
    if presentes:
        return False, f"aislamiento: {', '.join(presentes)}"
    sucio = _git(d, "status", "--porcelain")
    if sucio:
        return False, f"{len(sucio.splitlines())} archivos sin commitear"
    atraso = _git(d, "rev-list", "--count", "HEAD..origin/main")
    if atraso.isdigit() and int(atraso) > 0:
        return False, f"{atraso} commits atrás de origin/main (corre el sync primero)"
    return True, ""


def sincronizar() -> None:
    """Pone los workspaces al día antes de repartir trabajo. Reusa el script ya probado,
    que nunca descarta trabajo propio: salta lo que tenga cambios sin subir."""
    script = REPO / "scripts" / "sincronizar-workspaces.sh"
    try:
        r = subprocess.run(["bash", str(script)], capture_output=True, text=True, timeout=300)
        print(r.stdout.strip() or "(sync sin salida)")
    except Exception as e:   # noqa: BLE001
        print(f"(no se pudo sincronizar: {e})")


# --- Ejecución -----------------------------------------------------------------------
def _instruccion(tarea: Dict[str, Any]) -> str:
    """El prompt que recibe el agente. El alcance va primero y en duro: es la regla que
    más se rompe, y la que hace que dos tareas paralelas no se pisen."""
    archivos = tarea.get("archivos") or []
    alcance = ("\n".join(f"  - {a}" for a in archivos)
               if archivos else "  (no se declararon archivos: no crees ninguno nuevo "
                                "fuera de lo estrictamente necesario)")
    return f"""{tarea['prompt']}

--- REGLAS DE ESTA TAREA (no negociables) ---

SOLO puedes modificar estos archivos:
{alcance}

Cualquier cambio fuera de esa lista hace que el trabajo se descarte entero, aunque esté
bien hecho.

Además:
- NO instales dependencias ni agregues imports de terceros: el núcleo es solo stdlib.
- {motor_agente.INSTRUCCION_PRIVACIDAD}
- NO modifiques esos datos ni deploy/.
- NO borres ni debilites tests para que pasen.
- Los números de negocio van en zero/config.py, nunca dentro de la lógica.
- Al terminar, corre: python3 -m unittest discover -s tests -t .
- NO hagas commit ni push: de eso se encarga la tanda después de que el juez revise.

Trabaja y termina. No preguntes: nadie va a responderte."""


def correr_agente(tarea: Dict[str, Any], modelo: str) -> Tuple[bool, str]:
    """Lanza al agente en el worktree de la tarea. (ok, salida)."""
    t0 = time.monotonic()
    ok, salida, motor = motor_agente.correr_agente(
        "ejecutor", _instruccion(tarea), cwd=ruta_workspace(tarea["workspace"]),
        modelo_claude=modelo, timeout=TIMEOUT_AGENTE,
    )
    print(f"  ejecutor ({motor}): {'ok' if ok else 'falló'} ({time.monotonic() - t0:.0f}s)")
    return ok, salida if ok else f"{motor}: {salida}"


# --- Puerta 2: alcance ---------------------------------------------------------------
def archivos_tocados(d: Path) -> List[str]:
    """Los archivos que el worktree tiene modificados, parseados de `git status`.

    No usa el helper `_git`: ese hace `.strip()` sobre TODA la salida, y el formato
    porcelain trae dos columnas de estado seguidas de un espacio (` M README.md`), así
    que el strip se come el espacio inicial de la primera línea y desalinea el corte.
    Encontrado en la primera corrida real (2026-08-22): el alcance rechazó un
    `README.md` legítimo porque lo leyó como `EADME.md` — con ese bug, la primera
    tarea de cualquier tanda se rechazaba sola.
    """
    salida = subprocess.run(["git", "status", "--porcelain"], cwd=str(d),
                            capture_output=True, text=True, timeout=120).stdout
    return parsear_status(salida)


def parsear_status(salida: str) -> List[str]:
    """Las rutas de una salida `git status --porcelain`. Pura, para poder probarla."""
    rutas = []
    for linea in salida.split("\n"):
        if not linea.strip():
            continue
        ruta = linea[2:].strip()          # las 2 primeras columnas son el estado
        if " -> " in ruta:                # renombrado: cuenta el destino
            ruta = ruta.split(" -> ", 1)[1].strip()
        rutas.append(ruta.strip('"'))     # git entrecomilla nombres con espacios
    return rutas


def fuera_de_alcance(tarea: Dict[str, Any]) -> List[str]:
    permitidos = set(tarea.get("archivos") or [])
    if not permitidos:
        return []
    return [t for t in archivos_tocados(ruta_workspace(tarea["workspace"]))
            if t not in permitidos]


# --- Puerta 3: tests -----------------------------------------------------------------
def correr_tests(ws: str, tocados: Optional[List[str]] = None) -> Tuple[bool, str]:
    """La suite de Python siempre; el build del dashboard solo si se tocó `frontend/`.

    La suite de `unittest` no compila ni una línea de JSX: una tarea de frontend que
    rompa las 18 páginas la deja igual de verde, y el juez —que lee "822 tests ok"— la
    aprueba. `vite build` tapa ese hueco. No prueba que la página se vea bien, pero sí
    que compile: un import inexistente, un export mal escrito o un JSX sin cerrar caen
    ahí, que es la clase de error que un agente comete de verdad.

    Condicionado a que el diff toque `frontend/`, porque el build tarda y no aporta nada
    cuando la tarea fue de Python.
    """
    d = ruta_workspace(ws)
    try:
        # Entorno limpio, igual que el hook pre-push: con el .env de producción cargado,
        # tests que dependen de config.* leído al importar daban rojo sin que la tarea
        # hubiera tocado nada (15-12: dos tareas rechazadas por 4 errores ajenos).
        limpio = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                  "HOME": os.environ.get("HOME", ""), "LANG": "C.UTF-8"}
        r = subprocess.run(["python3", "-m", "unittest", "discover", "-s", "tests", "-t", "."],
                           cwd=str(d), capture_output=True, text=True, timeout=TIMEOUT_TESTS,
                           env=limpio)
        salida = (r.stdout or "") + (r.stderr or "")
        if r.returncode != 0:
            return False, salida[-4000:]
    except subprocess.TimeoutExpired:
        return False, f"la suite pasó de {TIMEOUT_TESTS}s"

    if not any(str(t).startswith("frontend/") for t in (tocados or [])):
        return True, salida[-4000:]

    ok_build, salida_build = correr_build(d)
    return ok_build, (salida[-2000:] + "\n\n--- frontend ---\n" + salida_build)


def correr_build(d: Path) -> Tuple[bool, str]:
    """`vite build` en el workspace. Si no hay `node_modules`, NO se inventa un verde.

    Un workspace recién creado no tiene dependencias instaladas, e instalarlas acá sería
    una decisión de una persona (y una descarga de red dentro de una tanda automática).
    Devolver "no se pudo verificar" como fallo es lo correcto: es preferible que la
    tarea se devuelva a la cola a que entre código de frontend sin compilar nunca.
    """
    if not (d / "frontend" / "node_modules").is_dir():
        return False, ("no hay frontend/node_modules en el workspace: el build no corrió. "
                       "Instala las dependencias ahí una vez (npm install) y reintenta.")
    # Build y tests del frontend (node --test): el juez pide ver los dos, y una tarea de
    # dashboard sin la salida de `npm test` se rechazaba por "criterio no evidenciado".
    salidas = []
    for script in ("build", "test"):
        try:
            r = subprocess.run(["npm", "run", script], cwd=str(d / "frontend"),
                               capture_output=True, text=True, timeout=TIMEOUT_BUILD)
        except subprocess.TimeoutExpired:
            return False, f"npm run {script} pasó de {TIMEOUT_BUILD}s"
        except FileNotFoundError:
            return False, "npm no está disponible: el dashboard no se pudo verificar"
        salidas.append(f"--- npm run {script} (código {r.returncode}) ---\n"
                       + ((r.stdout or "") + (r.stderr or ""))[-2500:])
        if r.returncode != 0:
            return False, "\n".join(salidas)
    return True, "\n".join(salidas)


# --- Puerta 4: el juez ---------------------------------------------------------------
def juzgar(tarea: Dict[str, Any], diff: str, salida_tests: str,
           tocados: List[str], modelo: str) -> Dict[str, Any]:
    """Somete el trabajo a prompts/juez-codigo.md. Un juez que no responde JSON válido
    NO se interpreta como aprobación: sin veredicto legible, no pasa."""
    prompt_juez = (REPO / "prompts" / "juez-codigo.md").read_text(encoding="utf-8")
    task = {
        "tarea": {"titulo": tarea["titulo"], "prompt": tarea["prompt"],
                  "archivos": tarea.get("archivos") or []},
        # El diff se acota: un juez con 200 KB de contexto juzga peor, no mejor.
        "diff": diff[:60000],
        "tests": salida_tests[-3000:],
        "archivos_tocados": tocados,
    }
    cwd = (ruta_workspace(tarea["workspace"])
           if motor_agente.motor_para("juez") == "opencode" else REPO)
    ok, crudo, motor = motor_agente.correr_agente(
        "juez", json.dumps(task, ensure_ascii=False), sistema=prompt_juez,
        cwd=cwd, modelo_claude=modelo, timeout=600,
    )
    if not ok:
        return {"aprobado": False, "motivo_rechazo": f"{motor}: {crudo}", "motor": motor,
                "riesgos": [], "hizo_lo_pedido": False, "notas": ""}

    inicio, fin = crudo.find("{"), crudo.rfind("}")
    if inicio == -1 or fin == -1:
        return {"aprobado": False, "motivo_rechazo": "el juez no devolvió JSON", "motor": motor,
                "riesgos": [], "hizo_lo_pedido": False, "notas": crudo[:300]}
    try:
        veredicto = json.loads(crudo[inicio:fin + 1])
    except json.JSONDecodeError:
        return {"aprobado": False, "motivo_rechazo": "el juez devolvió JSON inválido", "motor": motor,
                "riesgos": [], "hizo_lo_pedido": False, "notas": crudo[:300]}
    veredicto["motor"] = motor
    veredicto["aprobado"] = bool(veredicto.get("aprobado"))
    return veredicto


def commitear(tarea: Dict[str, Any], veredicto: Dict[str, Any]) -> str:
    """Commit en la rama del workspace. Nunca en main, nunca push: el merge lo decide
    una persona mirando el trabajo."""
    d = ruta_workspace(tarea["workspace"])
    mensaje = (f"{tarea['titulo']}\n\n"
               f"Tarea automática {tarea['id']} ({tarea.get('origen')}).\n"
               f"Juez: {veredicto.get('notas') or 'aprobada'}\n\n"
               f"Co-Authored-By: Claude <noreply@anthropic.com>")
    subprocess.run(["git", "add", "-A"], cwd=str(d), timeout=60)
    subprocess.run(["git", "commit", "-q", "-m", mensaje], cwd=str(d), timeout=120)
    return _git(d, "rev-parse", "--short", "HEAD")


def descartar(ws: str) -> None:
    """Deja el workspace como estaba. El trabajo rechazado no se guarda: su motivo sí
    queda en la tarea, que es lo que sirve para no repetir el error."""
    d = ruta_workspace(ws)
    subprocess.run(["git", "checkout", "--", "."], cwd=str(d), timeout=60)
    subprocess.run(["git", "clean", "-fd"], cwd=str(d), timeout=60)


# --- La tanda ------------------------------------------------------------------------
def procesar(tarea: Dict[str, Any], *, ejecutar: bool, modelo: str,
             modelo_juez: str) -> Dict[str, Any]:
    """Envoltorio: pase lo que pase, el workspace queda sin datos locales generados.

    La limpieza va en `finally` y no en cada salida porque `_procesar` tiene siete
    `return` distintos —agente caído, fuera de alcance, sin cambios, tests rojos,
    rechazada, aprobada, saltada— y el que se olvide es el que deja el bloqueo. Además
    tiene que correr DESPUÉS de los tests: la suite también levanta el pipeline, así que
    limpiar antes no serviría de nada.
    """
    ws = tarea["workspace"]
    resultado = {}
    try:
        resultado = _procesar(tarea, ejecutar=ejecutar, modelo=modelo, modelo_juez=modelo_juez)
        return resultado
    finally:
        # Una tarea saltada nunca generó datos; pueden pertenecerle al dueño.
        borrados = [] if resultado.get("resultado") == "saltada" else limpiar_datos_locales(ws)
        if borrados:
            print(f"  ⌫ datos locales generados, borrados de {ws}: {', '.join(borrados)}")


def _procesar(tarea: Dict[str, Any], *, ejecutar: bool, modelo: str,
              modelo_juez: str) -> Dict[str, Any]:
    ws = tarea["workspace"]
    print(f"\n▶ [{ws}] {tarea['titulo']}  (intento {tarea['intentos']}, {tarea['origen']})")

    ok, motivo = workspace_limpio(ws)
    if not ok:
        # No es culpa de la tarea: vuelve a la cola sin gastarle un intento.
        print(f"  ⏭  workspace no disponible: {motivo}")
        tasks.devolver(tarea["id"], f"workspace no disponible: {motivo}")
        return {"tarea": tarea["id"], "resultado": "saltada"}

    if not ejecutar:
        print(f"  (simulacro) correría el agente sobre: {', '.join(tarea.get('archivos') or ['—'])}")
        # Un simulacro no intentó nada: devolver la tarea intacta. Si no, mirar dos
        # veces qué haría la tanda dejaría la tarea atascada sin haberla corrido nunca.
        tasks.devolver(tarea["id"], "simulacro")
        return {"tarea": tarea["id"], "resultado": "simulacro"}

    ok, salida = correr_agente(tarea, modelo)
    if not ok:
        descartar(ws)
        tasks.juzgar(tarea["id"], aprobada=False,
                     veredicto={"motivo_rechazo": "el agente no terminó",
                                "notas": salida[-400:]})
        return {"tarea": tarea["id"], "resultado": "agente_falló"}

    sobrantes = fuera_de_alcance(tarea)
    if sobrantes:
        print(f"  ✗ fuera de alcance: {', '.join(sobrantes[:5])}")
        descartar(ws)
        tasks.juzgar(tarea["id"], aprobada=False,
                     veredicto={"motivo_rechazo": f"tocó archivos fuera del alcance: {sobrantes[:5]}"})
        return {"tarea": tarea["id"], "resultado": "fuera_de_alcance"}

    d = ruta_workspace(ws)
    diff = _git(d, "diff") or _git(d, "diff", "--staged")
    if not diff.strip() and not _git(d, "status", "--porcelain"):
        print("  ✗ no cambió nada")
        tasks.juzgar(tarea["id"], aprobada=False,
                     veredicto={"motivo_rechazo": "el agente no dejó ningún cambio"})
        return {"tarea": tarea["id"], "resultado": "sin_cambios"}

    tocados = archivos_tocados(d)
    verde, salida_tests = correr_tests(ws, tocados)
    print(f"  tests: {'verde' if verde else 'ROJO'}"
          + (" (+ build)" if any(t.startswith("frontend/") for t in tocados) else ""))
    if not verde:
        descartar(ws)
        tasks.juzgar(tarea["id"], aprobada=False,
                     veredicto={"motivo_rechazo": "tests en rojo",
                                "notas": salida_tests[-400:]})
        return {"tarea": tarea["id"], "resultado": "tests_rojos"}

    tasks.a_revision(tarea["id"], rama=_git(d, "rev-parse", "--abbrev-ref", "HEAD"))
    veredicto = juzgar(tarea, diff, salida_tests, tocados, modelo_juez)
    print(f"  juez ({veredicto.get('motor')}): {'APROBADA' if veredicto['aprobado'] else 'rechazada'}"
          f" — {veredicto.get('motivo_rechazo') or veredicto.get('notas') or ''}")

    if not veredicto["aprobado"]:
        descartar(ws)
        tasks.juzgar(tarea["id"], aprobada=False, veredicto=veredicto)
        return {"tarea": tarea["id"], "resultado": "rechazada"}

    commit = commitear(tarea, veredicto)
    tasks.juzgar(tarea["id"], aprobada=True, veredicto=veredicto)
    tasks._actualizar(tarea["id"], {"commit": commit}, f"commit {commit}")
    print(f"  ✓ commiteada en {ws}: {commit}")
    return {"tarea": tarea["id"], "resultado": "aprobada", "commit": commit}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ejecutar", action="store_true",
                    help="ejecuta de verdad (sin esto, solo dice qué haría)")
    ap.add_argument("--max", type=int, default=3, help="tope de tareas en esta tanda")
    ap.add_argument("--workspace", help="limitar a un workspace")
    ap.add_argument("--modelo", default=MODELO_AGENTE)
    ap.add_argument("--modelo-juez", default=MODELO_JUEZ)
    ap.add_argument("--avisar", action="store_true", help="manda el resumen al dueño")
    args = ap.parse_args()

    load_env()

    intrusos = revisar_aislamiento()
    if intrusos:
        print("✗ TANDA ABORTADA — hay credenciales o datos de producción en un workspace:")
        for i in intrusos:
            print(f"    {i}")
        print("\n  Un agente autónomo ahí puede mandar correos reales y escribir en el "
              "CRM de producción.\n  Saca esos archivos del workspace antes de correr una tanda.")
        # El aviso sale por ser un ABORTO, no por `--avisar`. La tanda estuvo ocho días
        # abortando acá (un crm.json en un workspace) sin que nadie se enterara: este
        # `return` se ejecutaba antes del único notify_owner que había, que además vivía
        # detrás de un flag que dia.sh no pasaba. Un aviso que depende de un flag
        # opcional es exactamente lo que ya falló — el día que alguien edite dia.sh
        # vuelve el silencio.
        #
        # En simulacro no se manda nada: probar a mano no puede gastar mensajes.
        # `kind` propio y no "tanda": notify_owner separa las ventanas de antirrebote por
        # kind, y con el mismo un resumen de éxito reciente se tragaría justo el aviso de
        # que la máquina está muerta.
        if args.ejecutar:
            from zero.alerts import notify_owner
            _res = notify_owner(
                "ASXUM — TANDA ABORTADA: hay credenciales o datos de producción en un "
                "workspace, así que hoy no se ejecutó ninguna tarea.\n· "
                + "\n· ".join(intrusos)
                + "\nSaca esos archivos del workspace y la tanda vuelve sola.",
                kind="tanda-abortada")
            # Se imprime el resultado, no solo se manda: un aviso que se cree enviado y
            # no salió es el modo de fallo que costó ocho días. El journal tiene que
            # decir si el mensaje llegó, se frenó por antirrebote o no había canal.
            print("  aviso →", _res["status"],
                  f"({_res['reason']})" if _res.get("reason") else "")
        return 2

    # Tareas zombi: si un proceso murió a mitad (se apagó el PC, se colgó el agente),
    # su tarea quedó "en curso" y bloquea el workspace entero, en silencio.
    for t in tasks.liberar_colgadas():
        print(f"↺ liberada tarea colgada: [{t['workspace']}] {t['titulo']}")

    if args.ejecutar:
        # Antes de repartir nada: los workspaces al día. Es barato y evita la clase de
        # error más cara del repo (trabajo duplicado sobre una rama vieja).
        sincronizar()

    workspaces = [args.workspace] if args.workspace else list(tasks.WORKSPACES)
    hechas: List[Dict[str, Any]] = []

    for ws in workspaces:
        if len(hechas) >= args.max:
            break
        tarea = tasks.tomar(ws)
        if tarea is None:
            continue
        hechas.append(procesar(tarea, ejecutar=args.ejecutar, modelo=args.modelo,
                               modelo_juez=args.modelo_juez))

    print()
    if not hechas:
        print("no había tareas pendientes")
        return 0

    for h in hechas:
        print(f"  {h['resultado']:16} {h['tarea']}")
    aprobadas = sum(1 for h in hechas if h["resultado"] == "aprobada")
    print(f"\n{aprobadas}/{len(hechas)} aprobadas")

    if args.avisar and args.ejecutar:
        from zero.alerts import notify_owner
        lineas = [f"{h['resultado']}: {h['tarea']}" for h in hechas]
        _res = notify_owner("ASXUM — tanda automática:\n· " + "\n· ".join(lineas),
                            kind="tanda")
        print("  aviso →", _res["status"],
              f"({_res['reason']})" if _res.get("reason") else "")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
