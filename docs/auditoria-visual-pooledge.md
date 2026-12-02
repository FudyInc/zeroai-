# Auditoría visual y mejora de PoolEdge

Verificación: 2026-11-16. Ámbito: Excel del Escritorio y su compatibilidad con el
importador de VENDIDOS DIEGO. Se conservaron los cambios previos del workspace.

## Problemas encontrados

1. Las fuentes declaradas, Playfair Display e IBM Plex Sans, no estaban instaladas
   ni en Windows/Fonts ni en la carpeta de fuentes del usuario: el aspecto dependía
   de sustituciones de Excel. La mezcla serif y beige daba una apariencia de
   maqueta editorial poco adecuada para leer ventas y comisiones.
2. Encabezados de 9 pt y zoom 90% reducían la legibilidad efectiva.
3. Los importes destacados quedaban alineados a la derecha lejos de sus etiquetas;
   la tabla mensual no ocupaba el ancho del resumen y dejaba un bloque vacío.
4. PLATAS mostraba detalle de varias líneas sin ajuste de texto, con filas de 25 pt.
5. El formato condicional se acumulaba al reaplicar el diseño y podía mantener las
   fuentes y colores anteriores en estados específicos.

## Correcciones aplicadas

- Segoe UI 11 para datos y Bahnschrift en títulos y cifras destacadas. Ambas
  familias están instaladas; se comprobó su presencia en el PDF exportado por Excel.
- Zoom 100%, encabezados 10 pt y más espacio para filas con productos.
- Blanco, gris azulado y azul oscuro; verde y ámbar identifican cobrada y por cobrar.
- Importes destacados alineados con sus etiquetas; tabla mensual al ancho del panel,
  fusionando únicamente celdas vacías a la derecha de las fórmulas de comisión.
- Ajuste de texto en productos, direcciones y notas; anchos de INFO más contenidos.
  Las filas vacías de INFO conservan altura para las notas que importará el servicio.
- Reemplazo de las reglas propias de estado al reaplicar el diseño, sin acumularlas.

## Evidencia

Se exportó RESUMEN mediante Excel real antes y después, se visualizaron ambas
imágenes y se inspeccionaron las fuentes del PDF. La comprobación de tipografías
principales mostró Segoe UI y Bahnschrift-Bold; Excel puede usar una fuente auxiliar
para glifos específicos. El libro abre en RESUMEN y conserva las seis pestañas.

Verificación independiente de 17.230 celdas: todos los valores y las 5.544 fórmulas
idénticos. En una copia temporal, se importó una venta sintética, se comprobó
comisión solo sobre productos y se repitió sin duplicarla; estilos conservados.
47 pruebas locales aprobadas. El libro se actualizó tras cerrarlo el usuario,
comprobando hash, con respaldo y bloqueo compartido con el importador. Timer activo
y ejecución real posterior del sincronizador sin error.

La ejecución real aún leyó solo un mensaje cacheado y ningún presupuesto completo:
no se presenta esa ejecución como prueba de una venta real importada. Los PDF son
vistas de impresión de RESUMEN, no capturas de toda la aplicación de Excel.

Herramienta: `scripts/estilizar_pooledge_excel.py`. La dependencia openpyxl solo se
usa para la edición puntual; el servicio de ventas continúa usando stdlib.


## Auditoría de encaje con pedido cargado — 2026-11-16

Se midieron 143 celdas con contenido en Excel real, tomando los bloques activos de
las seis hojas, usando sus fuentes, formatos, anchos, alturas y valores calculados.
No aparecieron desbordes `####` ni recortes de texto actuales. Se confirmó una
fecha de cobro ficticia de 1900: una fórmula de COBRANZA referenciaba una fecha
vacía de PLATAS y Excel convertía ese vacío en cero.

Se corrigió la guarda de fecha vacía en G5:G504 de COBRANZA y en el generador.
Se agregaron márgenes interiores a importes y encabezados, alineación de títulos
numéricos en RESUMEN y centrado de fechas/estados en COBRANZA. Así el importe y la
columna de cobro ya no se ven pegados. Las alturas existentes se conservan al
reaplicar estilos, incluida la fila de notas ampliada. Solo los indicadores grandes
del resumen admiten reducción automática si llega a requerirla un importe largo.

La segunda medición nativa encontró 142 celdas con contenido y cero incidencias;
la diferencia es la fecha ficticia que ahora queda vacía. Se inspeccionaron las
vistas PDF generadas por Excel. Las medidas incluyen el pedido actualmente cargado;
no prueban todos los posibles textos o importes futuros.

Revisión independiente: solo cambian las 500 fórmulas de fecha vacía, sin alterar
valores del pedido ni otras fórmulas; el total sigue siendo 5.544 fórmulas.
Importación sintética y deduplicación comprobadas, abono recibido conservado,
47 pruebas locales aprobadas. Aplicado al Escritorio con respaldo, hash de fuente
sin cambios, libro cerrado y bloqueo compartido. Timer activo y ejecución real
posterior correcta. Las imágenes y mediciones con información del comprador se
mantuvieron en archivos temporales privados, fuera del repositorio.


## Auditoría funcional de ubicación y estados — 2026-11-17

Causas comprobadas en Excel real: la ubicación estaba guardada como texto y
no contenía un hipervínculo. Los controles Sí/No sí existían y las hojas no
estaban protegidas; la confusión aparecía al intentar editar estados que son
fórmulas espejo de los campos fuente.

Se agregó el enlace real en ubicación y ayudas visibles al seleccionar Retiro,
Entregado y Comisión cobrada. Las listas rechazan opciones distintas a Sí/No.
ENTREGADO en PLATAS y COBRADO/FECHA COBRO en COBRANZA enlazan desde su encabezado
a la hoja de edición. Se conservan las fórmulas que buscan pedidos por ID.

La copia se abrió en Excel sin reparación. Se siguieron los enlaces internos;
las selecciones Sí/No produjeron Por cobrar, Cobrada y Futura en sus vistas
calculadas. Se comprobó rechazo de un valor inválido. Recalcular las seis hojas
no encontró errores de fórmulas y confirmó comisión $38.400 del pedido corregido.

Al aplicar, el usuario tenía Excel abierto con cambios sin guardar. Se creó
SaveCopyAs privado de ese estado y se aplicaron las mejoras con Excel COM sobre
el mismo libro, preservando todos los valores y fórmulas presentes antes del
cambio. El libro quedó guardado y abierto. La lectura posterior del XLSX confirmó
5.544 fórmulas, montos y controles. No se reemplazó el archivo abierto ni se
perdieron cambios del usuario.

El generador, la plantilla vacía y la copia instalada del importador incorporan
las mismas ayudas y enlaces para próximas cargas. Las dos fuentes instaladas
coinciden por SHA-256 con el código comprobado. El timer estaba activo. Esta
verificación no constituye una nueva venta importada desde WhatsApp.
