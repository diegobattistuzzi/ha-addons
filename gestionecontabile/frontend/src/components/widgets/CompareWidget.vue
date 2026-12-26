<template>
  <div>
    <div v-for="side in ['a', 'b']" :key="side" class="range">
      <strong>{{ t(`analysis.period_${side}`) }}</strong>
      <label>{{ t('analysis.from') }} <input class="ui-input" type="month" v-model.lazy="range[side].from" /></label>
      <label>{{ t('analysis.to') }} <input class="ui-input" type="month" v-model.lazy="range[side].to" /></label>
    </div>
    <div class="range">
      <span class="muted">{{ t('analysis.fillB') }}</span>
      <button type="button" class="btn btn-sm" @click="setPrevious">{{ t('analysis.previousPeriod') }}</button>
      <button type="button" class="btn btn-sm" @click="setYearBefore">{{ t('analysis.yearBefore') }}</button>
    </div>

    <div v-if="error" class="neg">{{ error }}</div>
    <div v-else-if="data" class="scroll">
      <p v-if="months(data.a) !== months(data.b)" class="muted">{{ t('analysis.unequal', { a: months(data.a), b: months(data.b) }) }}</p>
      <table class="cmp">
        <thead>
          <tr><th></th><th>A · {{ rangeLabel(data.a) }}</th><th>B · {{ rangeLabel(data.b) }}</th><th>A − B</th><th>%</th></tr>
        </thead>
        <tbody>
          <tr v-for="r in rows" :key="r.key" :class="{ strong: r.strong }">
            <th scope="row">{{ r.label }}</th>
            <td><RouterLink :to="r.aTo">{{ fmt(r.a) }}</RouterLink></td>
            <td><RouterLink :to="r.bTo">{{ fmt(r.b) }}</RouterLink></td>
            <td :class="r.tone">{{ r.diff > 0 ? '+' : '' }}{{ fmt(r.diff) }}</td>
            <td :class="r.tone">{{ r.pct }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { fmt, shiftMonth as shift, thisMonth, fetchCached, drill } from '../../utils/widgets.js'

const props = defineProps({ widget: { type: Object, required: true }, filters: { type: Object, required: true } })
const { t } = useI18n()

// Senza una scelta salvata: questo mese contro il precedente.
const initial = () => {
  const now = thisMonth()
  const before = shift(now, -1)
  return { a: { from: now, to: now }, b: { from: before, to: before } }
}
if (!props.widget.range) props.widget.range = initial()
const range = computed(() => props.widget.range)

const months = r => {
  const [fy, fm] = r.from.split('-').map(Number)
  const [ty, tm] = r.to.split('-').map(Number)
  return (ty - fy) * 12 + tm - fm + 1
}
// B lungo quanto A, subito prima oppure un anno prima.
const setPrevious = () => { range.value.b = { from: shift(range.value.a.from, -months(range.value.a)), to: shift(range.value.a.from, -1) } }
const setYearBefore = () => { range.value.b = { from: shift(range.value.a.from, -12), to: shift(range.value.a.to, -12) } }

const data = ref(null)
const error = ref('')
let request = 0
async function load() {
  const id = ++request
  error.value = ''
  const { a, b } = range.value
  if ([a, b].some(r => !r.from || !r.to || r.from > r.to)) {
    error.value = t('analysis.badRange')
    return
  }
  try {
    const res = await fetchCached('api/reports/compare', { aFrom: a.from, aTo: a.to, bFrom: b.from, bTo: b.to, ...props.filters.query })
    if (id === request) data.value = res.data
  } catch (e) {
    if (id === request) error.value = e?.response?.data?.error || e.message
  }
}
watch(() => JSON.stringify([props.widget.range, props.filters.query]), load, { immediate: true })

function rangeLabel(r) {
  const label = ym => new Date(`${ym}-01T00:00:00`).toLocaleDateString('it-IT', { month: 'short', year: 'numeric' })
  return r.from === r.to ? label(r.from) : `${label(r.from)} – ${label(r.to)}`
}
const rangeDrill = (r, label, query) =>
  drill(`${label} · ${rangeLabel(r)}`, { monthFrom: r.from, monthTo: r.to, ...props.filters.query, ...query })

// Entrate, uscite e poi le categorie, ordinate per quanto e' cambiata la spesa.
const rows = computed(() => {
  const { a, b } = data.value
  const row = (key, label, va, vb, query, higherIsGood, strong = false) => {
    const diff = va - vb
    return {
      key, label, a: va, b: vb, diff, strong,
      pct: vb ? `${diff > 0 ? '+' : ''}${Math.round((diff / vb) * 100)}%` : '—',
      tone: Math.abs(diff) < 0.005 ? '' : (diff > 0) === higherIsGood ? 'pos' : 'neg',
      aTo: rangeDrill(a, label, query),
      bTo: rangeDrill(b, label, query),
    }
  }
  const categories = new Map()
  for (const [side, list] of [['a', a.byCategory], ['b', b.byCategory]]) {
    for (const c of list) {
      const entry = categories.get(c.id) || { c, a: 0, b: 0 }
      entry[side] = c.total
      categories.set(c.id, entry)
    }
  }
  return [
    row('income', t('analysis.income'), a.income, b.income, { analysis: 'income' }, true, true),
    row('expenses', t('analysis.expenses'), a.expenses, b.expenses, { analysis: 'expense' }, false, true),
    ...[...categories.values()]
      .sort((x, y) => Math.abs(y.a - y.b) - Math.abs(x.a - x.b))
      .map(e => row(
        `c${e.c.id}`, `${e.c.icon || ''} ${e.c.name || t('analysis.uncategorized')}`, e.a, e.b,
        { analysis: 'expense', ...(e.c.id ? { categoryId: e.c.id } : { uncategorized: 'true' }) }, false,
      )),
  ]
})
</script>

<style scoped>
.range { display:flex; flex-wrap:wrap; align-items:center; gap:8px 14px; margin-bottom:10px; }
.range strong { min-width:80px; }
.muted { color:var(--text-2); font-size:13px; }
.pos { color:var(--teal); }
.neg { color:var(--coral); }
.scroll { overflow-x:auto; }
.cmp { width:100%; border-collapse:collapse; font-size:14px; font-variant-numeric:tabular-nums; }
.cmp th, .cmp td { padding:10px 8px; text-align:right; white-space:nowrap; border-bottom:1px solid var(--border); }
.cmp tr > th:first-child { text-align:left; font-weight:500; }
.cmp thead th { font-size:12px; font-weight:600; color:var(--text-2); }
.cmp tr.strong th, .cmp tr.strong td { font-weight:700; }
.cmp a { color:inherit; text-decoration:none; }
.cmp a:hover { color:var(--primary); text-decoration:underline; }
</style>
