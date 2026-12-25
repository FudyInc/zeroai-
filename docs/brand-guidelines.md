# Identidad de ASXUM

Verificación local del 24 de diciembre de 2026. Diego eligió **ASXUM** como nombre comercial de la empresa y entregó la guía de cuatro páginas `ASXUM_brand_guide.pdf`. La lámina es una maqueta. Los SVG del producto reconstruyen en curvas el símbolo y las letras de esa referencia, incluida la separación entre el arco y la curva interior. Falta la aprobación visual final.

![Logotipo horizontal de ASXUM](../web/assets/asxum/horizontal.svg)

## Recursos

La [carpeta de la web](../web/assets/asxum/) contiene los originales del producto. El [dashboard](../frontend/public/asxum/) sirve una copia para poder desplegarse de forma independiente. Después de modificar los recursos, sincroniza las dos carpetas y el favicon de la raíz web. Comprueba la igualdad con `diff -qr web/assets/asxum frontend/public/asxum` y `cmp web/favicon.svg web/assets/asxum/favicon.svg`.

| Uso | Archivo |
| --- | --- |
| Portada y presentación | primary.svg |
| Encabezado y pie de página | horizontal.svg |
| Barra lateral en modo oscuro | horizontal-white.svg |
| Navegación compacta | mark-white.svg |
| Símbolo y nombre por separado | mark.svg y wordmark.svg |
| Pestañas | favicon.svg y PNG de 16, 32 y 48 px |
| Pantalla de inicio | apple-touch-icon.png de 180 px e iconos de 192 y 512 px |

Las cuatro composiciones incluyen SVG y PNG transparentes en carbón y blanco. Conserva las proporciones y deja al menos un trazo de espacio libre alrededor. Evita inclinar el logo o agregarle sombras, contornos o degradados.

## Color y tipografía

Los valores provienen de la tabla de la guía, salvo el acento: Diego cambió la terracota por un bronce más sutil el 24 de diciembre de 2026. El [archivo de variables](../web/assets/asxum/tokens.css) define carbón `#0B0B0B`, marfil `#F4F1EC`, bronce `#A08350`, gris `#77736E` y borde `#D9D5CE`. Para texto pequeño sobre marfil usa bronce oscuro `#735B2E` o gris oscuro `#655F59`.

El panel y la landing usan relieve suave por decisión de Diego (24 de diciembre de 2026), aunque la guía pide sombras mínimas. El fondo es un marfil un paso más profundo, `#EAE6DF`, para que el relieve se note. Los bloques oscuros van en carbón cálido `#2E2B27` y los botones destacados en champaña `#CBB07B` con texto carbón. La barra lateral es clara en modo claro.

Usa Space Grotesk en títulos y navegación e Inter en formularios, tablas y texto funcional. Arial y Helvetica sirven como alternativas. El nombre del logo está dibujado en curvas.

## Alcance

El nombre visible de la empresa cambia a ASXUM. Se mantienen el cliente `zeroai`, el motor ZERO, las rutas técnicas, las claves de almacenamiento y los dominios existentes. La [ficha comercial](ficha-zeroai.md) coincide con la versión local 2. Quedan pendientes la publicación y la comprobación de la web, el dashboard y el agente en producción.
