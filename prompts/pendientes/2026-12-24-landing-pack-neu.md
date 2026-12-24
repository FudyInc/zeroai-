# Pedido a LANDING: aplicar el pack neumórfico a la landing (2026-12-24)

**De:** sesión dashboard, por pedido de Diego. **Para:** terminal de landing.
Estado: hecho · 2026-12-24 · commit `5ef2451` · [PR #130](https://github.com/FudyInc/zeroai-/pull/130).

[Comparación en escritorio y móvil](../../docs/capturas/landing/neu/README.md). Se verificaron la landing y la página de privacidad en Chromium local. La versión pública queda pendiente de revisión y publicación. La rama conserva la corrección de catálogo de producción en `4d7a2c9`.

## Qué quiere Diego
El estilo neumórfico del pack **neu** (https://neu.beyondtheinnovation.com) es ahora
**el estilo de todo el proyecto**, no solo del dashboard. En palabras de Diego: «es para
todo el proyecto, así que haga lo mismo en su UI de landing».

El dashboard ya está hecho y publicado. Va en el PR #128, merge `a74a1aa` en main, y se
ve en https://zeroai-six.vercel.app. Úsalo como referencia viva. Ahí todos los botones,
campos, tarjetas, pestañas, insignias, barras y acordeones tienen el relieve del pack.

**Esto reemplaza** la regla «sin sombras pesadas» del pedido
`2026-12-19-landing-sofisticacion-editorial.md`, solo en lo que toca al relieve. Lo demás
de ese pedido sigue vigente: Satoshi, el dorado como único acento, Fernanda, los precios
publicados y lo que está prohibido inventar.

## Cómo (la landing no es React)
`web/` es HTML, CSS y JS plano, así que **no** se instalan los componentes React del pack.
Lo que se porta es su **tema**, que es CSS puro y funciona en cualquier HTML:

1. **Fuente del tema.** Tienes dos, elige una:
   - El campo `css` de https://neu.beyondtheinnovation.com/r/neu-theme.json.
   - Los bloques del pack ya adaptados en el dashboard: `frontend/src/index.css` en
     `origin/main`. Busca `@property --neu-*`, las variables `--neu-*` de `:root` y `.dark`,
     y las clases `.neu`, `.neu-pressed`, `.neu-convex`, `.neu-concave`, `.neu-field`,
     `.neu-active-sink`, `.neu-state-sink` y `.neu-line*`. Es la forma más rápida: ya está
     probada.
   - Cópialo a `web/styles.css` o a un `web/neu.css` propio. Hay que quitar lo que sea
     sintaxis de Tailwind. Por ejemplo, `@layer components` puede quedar como capa CSS
     normal; `@apply` no existe en CSS plano.
2. **Valores del relieve:** los del pack, como en el dashboard. Son `--neu-distance: 12px`,
   `--neu-blur: 24px`, `--neu-shade: 0.1`, `--neu-face: 0.03` y `--neu-depth: 1`.
   - **Ojo con la superficie.** El neumorfismo no se ve sobre blanco puro, porque la luz
     no tiene dónde subir. El fondo `#fafafa` tiene que pasar a una superficie
     `--neu-surface` gris cálida clara. El dashboard usa `oklch(0.925 0.005 106)`. El
     cuerpo de la página usa esa misma superficie.
3. **Dónde aplicarlo:**
   - **Botones y CTA, incluido el dorado «Quiero esto en mi negocio →»:** `.neu` elevado,
     que se hunde al pulsar (`.neu-active-sink`). El dorado se tiñe con
     `--neu-surface: <dorado>` sobre el propio botón; mira `neu-tint` en el dashboard.
   - **Tarjetas de planes, de pasos y de canales:** `.neu`.
   - **Campos del formulario y del chat de Fernanda (nombre, correo, teléfono):**
     `.neu-pressed .neu-field`, es decir, hundidos.
   - **Selector de planes:** riel hundido con una tecla elevada en la opción activa.
   - **FAQ en acordeón:** cada ítem es una tecla elevada, y el abierto queda hundido.
   - **Catálogo editable / módulo «así contestaría»:** campos hundidos y botones elevados.
4. **Reglas del pack:**
   - En elementos `.neu` no se usan `box-shadow`, `transition` de sombra ni bordes
     propios, porque pisan el relieve. El foco va con `outline`.
   - Respeta `prefers-reduced-motion` y `prefers-contrast`; el tema ya trae los bloques.
   - El contraste de texto tiene que cumplir AA sobre la nueva superficie, sobre todo en
     el dorado y en los grises.
5. **Sin tocar:**
   - el logo Ø del topbar (está bloqueado);
   - la tipografía;
   - los precios, el copy y la lógica de `web/script.js`, incluido el chat de Fernanda;
   - el modo oscuro, si existe: solo cambia `--neu-surface`, como hace el dashboard.

## Antes de empezar
Tu worktree tiene trabajo sin commitear en `feat/landing-planes-zeroai`: `web/*`,
`docs/ficha-zeroai.md`, `docs/registro-avances.json` y capturas. Guárdalo primero, con un
commit o una rama de respaldo; **nada de `git stash` sin etiqueta**. Después crea una rama
nueva desde `origin/main`, por ejemplo `feat/landing-neu`.

## Cierre
- Capturas de escritorio y móvil, del antes y el después, para Diego **antes** de publicar.
- Que no haya errores de consola y que el chat de Fernanda, el selector de planes, el FAQ
  y el catálogo editable sigan funcionando igual.
- Al terminar, deja en este archivo `Estado: hecho` con el commit, el PR y la fecha.
