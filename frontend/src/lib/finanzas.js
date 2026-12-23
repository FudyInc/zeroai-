/* El servidor manda costos en 0 cuando nadie los cargó (zero/finance.py descarta los
   montos que no son mayores que cero): sin costos, el margen que calcula es el ingreso
   completo. Aquí ese margen no se muestra. */

export const hasCosts = (month) => month?.costs_clp > 0

// Un punto por mes con ingreso y costos, sin repetir el mes consultado si ya venía.
export function marginTrend(data) {
  const months = new Map((data?.history || []).map((m) => [m.month, m]))
  if (data?.month) months.set(data.month, data)
  const all = [...months.values()].sort((a, b) => a.month.localeCompare(b.month))
  const points = all.filter((m) => hasCosts(m) && m.margin_clp != null)
  return { points, omitted: all.length - points.length }
}
