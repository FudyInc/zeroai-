# Planilla de pedidos y ventas de PoolEdge

**Verificación:** 2026-11-16. El libro preparado se copió al archivo del
Escritorio y se comprobó que coincide con el XLSX generado.

El archivo `entregables/PEDIDOS POOLEDGE Y VENTAS.xlsx` es una versión operativa
preparada para sustituir el libro vacío del Escritorio. Incluye:

- `INICIO`: instrucciones de uso y reglas que ya constan en `zero/config.py`.
- `INFO PEDIDOS POOLEDGE`: cliente, contacto, entrega, despacho, abono e ID.
- `PLATAS 2026`: venta neta, comisión, estado de entrega y cobro, con fórmulas.
- `RESUMEN`: comisiones por estado, venta neta y totales mensuales por año.
- `COBRANZA`: vista filtrable de ventas y estado de comisión.
- `PRECIOS PRODUCTOS`: lista de precios confirmados por unidad en CLP.

Se prepararon 500 filas de pedidos. La comisión usa el 10% vigente en
`zero/config.py`; el libro no incluye IVA. No se importaron precios ni ventas:
la planilla que Diego señaló tenía únicamente una pestaña vacía `Sheet1`.

**Estado de aplicación:** la versión se generó en el repositorio, se validó la
estructura del archivo XLSX y el XML de sus seis pestañas, y se copió al libro
del Escritorio después de que desapareció el bloqueo de Excel. La copia coincide
con el archivo generado. El flujo WhatsApp→Google Sheets sigue desactivado en esta rama. El entorno
activo sí tiene el ID de Sheets configurado; no se modificó esa conexión.

Para regenerar el archivo local:

```bash
python3 scripts/generar_pedidos_pooledge_excel.py
```


## Operación vigente, verificada el 2026-11-20

Publicar el presupuesto completo como texto en **Vendidos Diego**. Usar el mismo número PE al corregir cantidades, artículos, precios o despacho. La captura está vinculada al identificador de ese grupo y recibe también mensajes enviados desde la cuenta vinculada. El temporizador procesa la cola aproximadamente cada minuto mientras el equipo está encendido. Si Excel está abierto, el pedido espera al siguiente ciclo con el libro cerrado.

El flujo conserva la fecha original de venta, los pagos recibidos y los estados de entrega y cobro. Calcula saldo con el abono registrado en Excel y comisión sobre productos. Guarda respaldo antes de escribir. El historial identifica reenvíos de versiones ya vistas para evitar duplicados y retrocesos. Con piezas o montos inconsistentes, conserva la última versión válida y muestra el motivo en **Pipeline → Presupuestos de Vendidos Diego**, para el administrador o el operador asignado a PoolEdge.

La captura privada queda en `~/.local/state/pooledge-excel/inbox`; el archivo `source.json` identifica el grupo y puente del sondeo. El puente usa `vendidos-diego-group` dentro del directorio de sesión. El importador conserva versiones en la base SQLite privada junto al libro y escribe el informe del panel en `~/.local/state/pooledge-excel/revision.json`. El sondeo de respaldo lee hasta 100 mensajes disponibles. Las desconexiones prolongadas pueden dejar mensajes fuera de ese historial.

Se verificaron la reconexión del puente, la captura habilitada, el temporizador y la lectura de las tres versiones históricas de una venta, con cero discrepancias vigentes. En una copia del XLSX operativo se comprobó una ampliación en Excel de Windows, el saldo, la comisión y la conservación de 5.557 fórmulas. Queda pendiente observar el primer presupuesto nuevo publicado por el equipo tras la activación.

## Estados e historial en Pipeline, verificados el 2026-11-20

En **Presupuestos de Vendidos Diego**, cada número PE indica si la versión está aplicada al Excel, en cola o requiere revisión. El panel muestra las piezas y el total vigente, además de las cifras pendientes cuando el libro está abierto. El historial incluye la hora de publicación de cada versión y el motivo de rechazo cuando corresponde. Para pedidos anteriores a esta mejora, se omite la hora de aplicación si el importador carece de ese registro.

El informe privado omite nombres, teléfonos, direcciones y textos de WhatsApp. El equipo sigue publicando únicamente los presupuestos habituales en el grupo. La comprobación de cola y aplicación pasó en una copia de prueba. En el informe del sincronizador activo se verificaron 68 piezas por $548.000 y la versión histórica de 64 piezas por $524.000, con discrepancia en el total declarado de piezas.

## Automatización instalada el 2026-11-16

Diego confirmó que presupuesto publicado en `VENDIDOS DIEGO` equivale a venta.
`pooledge-excel-sync.timer` consulta ese grupo cada minuto mientras el equipo y el
puente local estén disponibles. Ejecuta una copia aislada en
`~/.local/lib/pooledge-excel`, sin reiniciar el backend ni enviar mensajes.

**Comisión: 10% exclusivamente de productos, sin despacho.** Por ejemplo,
$300.000 de productos más $100.000 de envío producen $30.000 de comisión.
El importador valida los subtotales de líneas y que productos más despacho sumen
el total. El abono requerido no se registra como recibido. Un intervalo de entrega
se conserva en detalles, sin inventar una fecha exacta.

Los números PE evitan duplicados. Importes corregidos o inconsistentes quedan
para revisión sin impedir otras ventas válidas. Se comprueban los encabezados y
se conservan fórmulas y otras hojas. Si el Excel está abierto, se espera al próximo
ciclo. Los pedidos leídos se guardan en `.pooledge-pendientes.sqlite3`, junto al
libro, y los respaldos previos en `.pooledge-respaldos`. Contienen datos privados
y permanecen fuera del repositorio.

**Comprobado localmente:** timer activo y dos ejecuciones reales correctas,
un mensaje disponible, cero presupuestos completos y cero ventas agregadas.
47 pruebas de importación y flujo de pedidos aprobadas. Falta comprobar la carga
de una venta real posterior y abrir su resultado en Excel.

**Límite de lectura:** la API del puente entrega como máximo 100 mensajes
cacheados; no descarga todo el historial. Una venta antigua ausente debe
reenviarse como texto al grupo. No se garantiza recuperar mensajes durante una
desconexión prolongada; la cola conserva los pedidos que sí se alcancen a leer.

**Precaución al regenerar:** el generador crea una plantilla vacía; no ejecutarlo
sobre el libro del Escritorio que ya contenga ventas.


## Diseño del PDF aplicado — 2026-11-16

Se aplicó al Excel del Escritorio la referencia visual local
`PDF EXZCEL PLAILLA POOLEDGE DFISENO CLAUDE DESING.pdf`, adaptada a la estructura
que ya opera: encabezados tinta, fondo papel, campos calculados arena, títulos
Playfair Display y datos IBM Plex Sans (Excel usa una alternativa si la fuente
no está instalada), importes CLP, mejor espacio y colores de estado.
RESUMEN abre por defecto con indicadores grandes y tabla mensual. COBRANZA
conserva su tabla filtrable y ahora tiene siete encabezados que coinciden con las
siete columnas calculadas. No se copiaron los datos ni precios ficticios del PDF.

Comprobación independiente: 5.544 fórmulas conservadas, sin cambios en valores de
pedidos; solo cambiaron instrucciones y títulos. Una venta sintética en copia
entró sin perder estilos, excluyó despacho y no se duplicó al repetirla.
47 pruebas locales aprobadas. El original se reemplazó bajo el bloqueo del
importador, comprobando su hash y que Excel estuviera cerrado. Respaldo privado
previo en `.pooledge-respaldos`. Timer activo y una nueva ejecución real del
sincronizador correcta tras aplicar el diseño; aún sin una venta real completa
visible en la caché del puente.

La herramienta puntual `scripts/estilizar_pooledge_excel.py` genera una copia
estilizada sin modificar el original. Usa openpyxl solo para edición; la
sincronización mantiene su implementación con la biblioteca estándar. La copia
en `entregables/` está vacía de datos personales y contiene también el diseño.


## Revisión tipográfica y visual — 2026-11-16

La auditoría posterior detectó fuentes no instaladas y problemas de legibilidad.
El libro del Escritorio ahora usa Segoe UI en datos y Bahnschrift en títulos y
cifras, con zoom 100%, encabezados mayores, fondo blanco/gris azulado y detalle
multilínea. La comparación en Excel real y la preservación de valores y fórmulas
se documentan en `docs/auditoria-visual-pooledge.md`. Esta revisión sustituye la
paleta beige y las fuentes Playfair/IBM Plex de la primera adaptación del PDF.


## Primera carga puntual comprobada — 2026-11-16

Por petición de Diego, se agregó un único pedido en la fila 2 de INFO y PLATAS,
con datos del presupuesto proporcionado en esta conversación. El usuario confirmó
explícitamente el abono recibido por transferencia y se registró en ABONO CLIENTE.
Se mantuvieron productos y envío separados y las 5.544 fórmulas. La fila de notas
se amplió para mostrar condiciones y entrega. Los datos personales del pedido
no se versionan. Esta carga puntual no constituye evidencia de importación desde
WhatsApp. El abono de $10.000 es la regla indicada por Diego; el importador actual
no interpreta por sí solo la evidencia de una transferencia ni registra un pago
recibido a partir de una condición de pago sin confirmar.


## Encaje y fecha de cobro — 2026-11-16

Se midieron los bloques activos de las seis hojas en Excel real con el pedido
cargado. Se corrigió la fecha de cobro de 1900 que aparecía al referenciar un campo
vacío, y se ajustaron márgenes y alineaciones para separar cifras de estados.
La segunda medición no encontró incidencias en 142 celdas con contenido.
Se conservan datos del pedido, abono, fórmulas monetarias y alturas existentes;
solo las fórmulas de fecha vacía de COBRANZA incorporan la guarda. Aplicado al
Escritorio y documentado en `docs/auditoria-visual-pooledge.md`.


## Presupuesto corregido y uso de controles — 2026-11-17

Se corrigió un pedido existente en el libro del Escritorio y en su cola local,
sin duplicarlo: productos $384.000, despacho $140.000, total $524.000, abono
confirmado $10.000 y saldo $514.000; entrega primera semana de diciembre. La
comisión calculada es $38.400, solo sobre productos. El detalle suma 64 piezas
(60 bordes y 4 esquinas); se dejó señalada la discrepancia del texto recibido,
que indica 60 como total. No se cambió el catálogo de precios.

El pipeline activo confirmó el cambio a Ganado mediante la API y una lectura
posterior. Los datos personales del pedido permanecen fuera del repositorio.

La auditoría encontró ubicación como texto sin hipervínculo y estados calculados
que podían confundirse con campos de entrada. No había protección de hojas ni
restricciones de selección. Se prepararon hipervínculos reales, ayudas de las
listas Sí/No y navegación desde encabezados a las hojas fuente.

Uso de los estados:

- Retiro y entrega: elegir Sí/No en INFO PEDIDOS POOLEDGE, columnas D y G.
- Comisión recibida: elegir Sí/No en PLATAS 2026, columna I; fecha en J. Este
  cobro corresponde a la comisión, no al abono ni al saldo del cliente.
- El encabezado ENTREGADO en PLATAS abre su campo fuente en INFO. Los encabezados
  COBRADO y FECHA COBRO en COBRANZA abren los campos fuente en PLATAS.
- Al seleccionar una celda Sí/No aparece la ayuda; la flecha o Alt+flecha abajo
  abre la lista. En ubicación, el enlace abre Maps; F2 permite editar el texto.

Validación nativa en copia: Excel abrió sin reparación, reconoció el enlace
externo, siguió los enlaces internos y calculó los estados Por cobrar, Cobrada
y Futura al cambiar Sí/No. Se rechazó un valor inválido y se conservó el original
durante esas pruebas. La aplicación definitiva se registra en Avances.


**Aplicación verificada el 2026-11-17:** las mejoras se aplicaron al libro abierto
mediante Excel COM, con respaldo que incluye los cambios sin guardar del usuario.
Todos sus valores y fórmulas se conservaron; Excel confirmó el guardado y quedó
abierto. Lectura posterior: enlace de ubicación real, ayuda de listas visible y
5.544 fórmulas. Plantilla vacía, generador e importador instalado actualizados.

## Ampliación verificada el 2026-11-20

El presupuesto final de Vendidos Diego agrega cuatro bordes al pedido existente. Se verificaron en el libro del Escritorio 64 bordes y 4 esquinas a $6.000 por unidad. El total de 68 piezas coincide con el detalle. Productos $408.000, despacho $140.000, total $548.000, abono recibido $10.000 y saldo $538.000. Excel calculó $40.800 de comisión. La cola local contiene el mismo detalle actualizado.


## Precios del catálogo verificados el 2026-11-20

Se cargaron y cotejaron 12 precios del almacén activo de PoolEdge en
**PRECIOS PRODUCTOS** del Excel del Escritorio. La hoja agrupa bordes de
piscina y pastelones e indica los modelos que comparten precio. La fecha de
inicio de cada tarifa queda vacía porque el catálogo activo no la informa.
La esquina de piscina 50×50 figura a $3.800 como precio de lista. El pedido
ya cerrado conserva el valor de $6.000 por esquina. Se guardó un respaldo
y se comprobaron los valores y fórmulas de las otras cinco pestañas.

## Google Sheets en paralelo (preparado el 2026-12-22)

Diego decidió pasar esta planilla a Google Sheets. Mientras se comprueba, el Excel sigue siendo
el que manda y el mismo proceso llena los dos. Las reglas son las mismas
(`zero/pooledge_excel.py::reconcile`): no duplica pedidos ni pisa pagos o datos editados a mano.

1. Con el Excel cerrado, subirlo a Google Drive, abrirlo y elegir **Archivo → Guardar como Hojas
   de cálculo de Google**. Así conserva pestañas y fórmulas.
2. Compartir esa hoja como **Editor** con la cuenta de servicio (`client_email` de la llave de
   `GOOGLE_SHEETS_KEY_PATH`). No hacerla pública: tiene datos de clientes.
3. Copiar el registro de lo ya aplicado, para que no se dupliquen ni se frenen correcciones:
   `cp <carpeta del Excel>/.pooledge-pendientes.sqlite3 ~/.local/state/pooledge-excel/hoja.sqlite3`
4. Comparar: `python3 scripts/comparar_pooledge_hoja.py --book "<Excel>" --sheet "<enlace>"`.
   Muestra solo ubicaciones, no datos. Corregir las fórmulas que Google haya convertido mal.
5. Poner `POOLEDGE_SHEET_ID=<ID>` en el `.env`. Desde el minuto siguiente se llenan los dos.

Durante el paralelo, lo que se edita a mano (abonos, entregas, cobros) no pasa de un libro al
otro: se sigue anotando en el Excel. Para el cambio definitivo se repiten los pasos 1 a 4 con el
Excel al día, y desde ahí se edita solo la hoja.
