import { api } from '../api.js'

export const WIDGET_TYPES = ['kpis', 'categories', 'trend', 'compare', 'people', 'merchants', 'subscriptions', 'pending', 'balances', 'report']
// Periodi relativi: la pagina resta attuale senza doverla ritoccare ogni mese.
export const PERIODS = ['month', 'prevMonth', 'year', 'prevYear', 'all', 'custom', 'range']

export const fmt = v => new Intl.NumberFormat('it-IT', { style: 'currency', currency: 'EUR' }).format(v || 0)

export function shiftMonth(ym, by) {
  const [y, m] = ym.split('-').map(Number)
  const n = y * 12 + m - 1 + by
  return `${Math.floor(n / 12)}-${String((n % 12) + 1).padStart(2, '0')}`
}
export const thisMonth = () => new Date().toISOString().slice(0, 7)

// Filtri effettivi di un riquadro: i suoi, altrimenti quelli della pagina.
export function filtersOf(page, widget) {
  const source = widget.period ? widget : page
  const kind = source.period || 'month'
  const now = thisMonth()
  const period = {
    month: now,
    prevMonth: shiftMonth(now, -1),
    year: now.slice(0, 4),
    prevYear: String(Number(now.slice(0, 4)) - 1),
    all: 'all',
    custom: source.month || now,
    // Finche' manca un estremo vale il mese corrente.
    range: source.from && source.to && source.from <= source.to ? `${source.from}..${source.to}` : now,
  }[kind]
  const query = {}
  const accountId = widget.accountId || page.accountId
  const personId = widget.personId || page.personId
  if (accountId) query.accountId = accountId
  if (personId) query.personId = personId
  const destination = widget.destination || page.destination
  if (destination) query.destination = destination
  return { period, query }
}

// Filtri sulle date per l'elenco Transazioni.
export function dateQuery(period) {
  if (period === 'all') return {}
  if (!period.includes('..')) return { month: period }
  const [dateFrom, dateTo] = period.split('..')
  return { dateFrom, dateTo }
}

export function periodLabel(period, all) {
  if (period.includes('..')) return period.split('..').map(d => new Date(`${d}T00:00:00`).toLocaleDateString('it-IT')).join(' – ')
  if (period === 'all') return all
  if (period.length === 4) return period
  return new Date(`${period}-01T00:00:00`).toLocaleDateString('it-IT', { month: 'long', year: 'numeric' })
}

// Collegamento alle Transazioni che compongono un numero.
export const drill = (label, query) => ({ path: '/transactions', query: { from: 'analisi', label, ...query } })

// Riquadri con gli stessi filtri condividono la richiesta.
const cache = new Map()
export const clearCache = () => cache.clear()
export function fetchCached(url, params = {}) {
  const key = url + JSON.stringify(params)
  if (!cache.has(key)) {
    const request = api.get(url, { params })
    request.catch(() => cache.delete(key))
    cache.set(key, request)
  }
  return cache.get(key)
}
