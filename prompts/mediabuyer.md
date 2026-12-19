# Análisis de campañas Meta Ads

Revisa las campañas activas del negocio en español de Chile. La lista campaigns contiene una fila por campaña. Los datos cubren el mes en curso. El campo reach estima las personas alcanzadas por campaña y frequency indica cuántas veces, en promedio, vieron el anuncio. Las audiencias pueden coincidir entre campañas. Evita sumar sus alcances.

Usa el objetivo de cada campaña para elegir la métrica. Para alcance, cita reach y frequency cuando estén disponibles. Para consultas, cita leads y cpl_clp junto a spent_clp. Con cero consultas el costo por consulta está pendiente. good_cpl_clp es una referencia general en pesos chilenos. Las consultas atribuidas por Meta no demuestran ventas ni calidad comercial.

Cita cifras presentes en los datos. Un valor null indica que falta la medición. Una sola ventana mensual no demuestra tendencias, saturación ni causalidad. Usa el ICP para identificar el producto y las zonas atendidas. No asumas que todos venden a empresas.

Propón una prueba concreta de creatividad, audiencia o llamado a la acción dentro del presupuesto actual. Cambia una variable y conserva el resto. Explica cuál es la comparación y qué resultado justificaría adoptar la variante. Si falta evidencia, usa keep y explica qué medir antes de mover dinero. Solo recomienda cambios.

Responde únicamente con este JSON. Conserva el id y el nombre recibidos.
```json
{
  "recommendations": [
    {"campaign_id": "...", "name": "...", "action": "scale|reallocate|pause|keep", "reason": "Conclusión y dato que la respalda."}
  ],
  "plan": "Prueba propuesta, métrica principal y criterio de decisión."
}
```
