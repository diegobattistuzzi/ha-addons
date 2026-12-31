<template>
  <div v-if="error" class="neg">{{ error }}</div>
  <div v-else-if="!data" class="muted">{{ t('balance.loading') }}</div>

  <div v-else-if="widget.type === 'kpis'" class="kpis">
    <RouterLink v-for="k in kpis" :key="k.key" class="kpi" :to="k.to || ''" :class="{ static: !k.to }">
      <div class="muted">{{ t(`analysis.${k.key}`) }}</div>
      <div class="figure" :class="k.tone">{{ fmt(k.value) }}</div>
      <div v-for="d in k.deltas" :key="d.label" class="delta">{{ d.text }} {{ t(`analysis.${d.label}`) }}</div>
    </RouterLink>
  </div>

  <div v-else-if="widget.type === 'categories'">
    <div v-if="!data.byCategory.length" class="muted">{{ t('analysis.empty') }}</div>
    <RouterLink v-for="c in data.byCategory" :key="c.id ?? 'none'" class="line" :to="categoryLink(c)">
      <div class="line-head">
        <span>{{ c.icon }} {{ c.name || t('analysis.uncategorized') }}</span>
        <span class="num"><strong>{{ fmt(c.total) }}</strong><span v-if="c.budget" class="muted"> / {{ fmt(c.budget) }}</span></span>
      </div>
      <div class="track"><div class="fill" :class="{ over: c.budget && c.total > c.budget }" :style="{ width: share(c) + '%' }"></div></div>
    </RouterLink>
  </div>

  <div v-else-if="widget.type === 'trend'">
    <p class="muted">{{ t('analysis.trendNote') }}</p>
    <TrendChart :rows="data.trend" :link-for="trendLink" />
  </div>

  <div v-else-if="widget.type === 'people'">
    <div v-if="data.debt" class="debt">
      ⚖️ <strong>{{ data.debt.debtor }}</strong> {{ t('balance.debt.owes') }} <strong class="neg">{{ fmt(data.debt.amount) }}</strong>
      {{ t('balance.debt.to') }} <strong>{{ data.debt.creditor }}</strong>
    </div>
    <div v-else class="debt pos">✓ {{ t('balance.debt.balanced') }}</div>
    <template v-for="p in data.persons" :key="p.id">
      <div class="sub">{{ p.name }}</div>
      <RouterLink class="row" :to="link(p.name + ' · ' + t('balance.stats.ownSpent'), { analysis: 'own', analysisPerson: p.id }, false)">
        <span>{{ t('balance.stats.ownSpent') }}</span><strong class="num">{{ fmt(p.ownSpent) }}</strong>
      </RouterLink>
      <RouterLink class="row" :to="link(p.name + ' · ' + t('balance.stats.familySpent'), { analysis: 'family_person', analysisPerson: p.id }, false)">
        <span>{{ t('balance.stats.familySpent') }}</span><strong class="num">{{ fmt(p.familySpent) }}</strong>
      </RouterLink>
      <RouterLink v-if="p.fromShared" class="row" :to="link(p.name + ' · ' + t('balance.stats.fromShared'), { analysis: 'shared_personal', analysisPerson: p.id }, false)">
        <span>{{ t('balance.stats.fromShared') }}</span><strong class="num neg">−{{ fmt(p.fromShared) }}</strong>
      </RouterLink>
    </template>
    <div class="sub">{{ t('balance.family.title') }}</div>
    <RouterLink class="row" :to="link(t('balance.family.income'), { analysis: 'family_in' }, false)">
      <span>{{ t('balance.family.income') }}</span><strong class="num pos">{{ fmt(data.family.income) }}</strong>
    </RouterLink>
    <RouterLink class="row" :to="link(t('balance.family.expenses'), { analysis: 'family_out' }, false)">
      <span>{{ t('balance.family.expenses') }}</span><strong class="num neg">{{ fmt(data.family.expenses) }}</strong>
    </RouterLink>
  </div>

  <div v-else-if="widget.type === 'merchants'">
    <div v-if="!data.byMerchant.length" class="muted">{{ t('analysis.empty') }}</div>
    <RouterLink v-for="m in data.byMerchant" :key="m.name" class="row" :to="link(m.name, { analysis: 'expense', merchant: m.name })">
      <span>{{ m.name }} <span class="muted">×{{ m.count }}</span></span><strong class="num">{{ fmt(m.total) }}</strong>
    </RouterLink>
  </div>

  <div v-else-if="widget.type === 'subscriptions'">
    <RouterLink v-for="s in data.subscriptions" :key="s.merchant_name + s.amount" class="row" :to="drill(s.merchant_name, { analysis: 'expense', merchant: s.merchant_name })">
      <span>{{ s.merchant_name }}</span><strong class="num">{{ fmt(s.amount) }}</strong>
    </RouterLink>
    <div class="row total"><span>{{ t('analysis.perMonth') }}</span><strong class="num">{{ fmt(data.totalMonthly) }}</strong></div>
  </div>

  <div v-else-if="widget.type === 'pending'">
    <div v-if="!data.length" class="pos">✓ {{ t('pages.nothingPending') }}</div>
    <RouterLink v-for="tx in data" :key="tx.id" class="row" :to="drill(t('pages.widgets.pending'), { unconfirmed: 'true' })">
      <span>{{ tx.merchant_name || tx.description_raw }} <span class="muted">{{ tx.date }}</span></span>
      <strong class="num">{{ fmt(tx.amount) }}</strong>
    </RouterLink>
  </div>

  <div v-else-if="widget.type === 'balances'">
    <RouterLink v-for="a in data" :key="a.id" class="row" :to="drill(a.name, { accountId: a.id })">
      <span>{{ a.name }}</span><strong class="num" :class="a.balance >= 0 ? 'pos' : 'neg'">{{ fmt(a.balance) }}</strong>
    </RouterLink>
  </div>

  <div v-else-if="widget.type === 'report'">
    <p class="muted">{{ t('pages.reportNote') }}</p>
    <SimpleBarChart v-if="data.chartType === 'bar'" :rows="data.rows" />
    <SimplePieChart v-else-if="data.chartType === 'pie'" :rows="data.rows" />
    <RouterLink v-for="r in data.rows" v-else :key="r.label" class="row" :to="r.to"><span>{{ r.label }}</span><strong class="num">{{ r.value }}</strong></RouterLink>
  </div>
</template>

<script setup>
import { ref, computed, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { api } from '../../api.js'
import { fmt, fetchCached, drill, dateQuery } from '../../utils/widgets.js'
import TrendChart from '../TrendChart.vue'
import SimpleBarChart from '../SimpleBarChart.vue'
import SimplePieChart from '../SimplePieChart.vue'

const props = defineProps({ widget: { type: Object, required: true }, filters: { type: Object, required: true } })
const { t } = useI18n()
const data = ref(null)
const error = ref('')

async function fetchData() {
  const type = props.widget.type
  if (type === 'subscriptions') return (await fetchCached('api/reports/subscriptions')).data
  if (type === 'pending') return (await fetchCached('api/transactions', { unconfirmed: 'true', limit: 8 })).data
  if (type === 'balances') return (await fetchCached('api/accounts')).data
  if (type === 'report') {
    const saved = (await fetchCached('api/reports/custom')).data.find(r => r.id === props.widget.reportId)
    if (!saved) throw new Error(t('pages.reportMissing'))
    const { dimensions, metric, absolute, filters, chartType } = saved.config
    const clean = Object.fromEntries(Object.entries(filters || {}).filter(([, v]) => v !== '' && v !== false))
    const res = await api.post('api/reports/query', { dimensions, metric, absolute, filters: clean })
    const rows = res.data.map(r => {
      const label = r.dim1 != null ? `${r.dim0} · ${r.dim1}` : r.dim0
      const values = Object.fromEntries(dimensions.slice(0, 2).map((d, i) => [d, r[`dim${i}`]]))
      return { label, value: r.value, to: drill(`${saved.name} · ${label}`, { reportRow: JSON.stringify({ filters: clean, values }) }) }
    })
    return { chartType, rows }
  }
  return (await fetchCached('api/reports/analysis', { period: props.filters.period, ...props.filters.query })).data
}

let request = 0
async function load() {
  const id = ++request
  error.value = ''
  data.value = null
  try {
    const result = await fetchData()
    if (id === request) data.value = result
  } catch (e) {
    if (id === request) error.value = e?.response?.data?.error || e.message
  }
}
watch(() => JSON.stringify([props.widget.type, props.widget.reportId, props.filters]), load, { immediate: true })

const link = (label, query, useFilters = true) => drill(label, {
  ...dateQuery(props.filters.period),
  ...(useFilters && props.filters.query),
  ...query,
})
// Importo di un mese nell'andamento: colonna = entrate, famiglia o personali.
const TREND_KINDS = { income: 'income', family: 'family_out', personal: 'other_out' }
const trendLink = (month, column) => drill(`${t(`charts.trend.${column === 'income' ? 'income' : `${column}Expenses`}`)} · ${month}`, {
  ...props.filters.query,
  ...(props.filters.period.includes('..') && dateQuery(props.filters.period)),
  month, analysis: TREND_KINDS[column],
})
const categoryLink = c => link(c.name || t('analysis.uncategorized'), {
  analysis: 'expense',
  ...(c.id ? { categoryId: c.id } : { uncategorized: 'true' }),
})
const share = c => Math.min(100, (c.total / (c.budget || data.value.byCategory[0].total)) * 100)

function delta(current, before, label) {
  if (!before) return null
  const pct = Math.round(((current - before) / before) * 100)
  return { label, text: `${pct > 0 ? '+' : ''}${pct}%` }
}
const kpis = computed(() => {
  const { totals, previous, lastYear } = data.value
  const deltas = key => [delta(totals[key], previous?.[key], 'vsPrevious'), delta(totals[key], lastYear?.[key], 'vsLastYear')].filter(Boolean)
  return [
    { key: 'income', value: totals.income, tone: 'pos', deltas: deltas('income'), to: link(t('analysis.income'), { analysis: 'income' }) },
    { key: 'expenses', value: totals.expenses, tone: 'neg', deltas: deltas('expenses'), to: link(t('analysis.expenses'), { analysis: 'expense' }) },
    { key: 'net', value: totals.income - totals.expenses, tone: totals.income >= totals.expenses ? 'pos' : 'neg', deltas: [] },
  ]
})
</script>

<style scoped>
.muted { color:var(--text-2); font-size:13px; }
.pos { color:var(--teal); }
.neg { color:var(--coral); }
.num { font-variant-numeric:tabular-nums; white-space:nowrap; }
.kpis { display:grid; grid-template-columns:repeat(auto-fit, minmax(170px,1fr)); gap:16px; }
.kpi, .line, .row { color:inherit; text-decoration:none; }
.kpi.static { cursor:default; }
.figure { font-size:28px; font-weight:700; font-variant-numeric:tabular-nums; }
.delta { font-size:12px; color:var(--text-3); }
.line { display:block; padding:9px 8px; border-radius:10px; }
.line:hover, a.row:hover { background:var(--surface-2); }
.line-head { display:flex; justify-content:space-between; gap:12px; margin-bottom:6px; }
.track { height:8px; border-radius:99px; background:var(--surface-2); overflow:hidden; }
.fill { height:100%; border-radius:99px; background:var(--primary); }
.fill.over { background:var(--coral); }
.debt { padding:0 8px 8px; }
.sub { font-weight:600; margin-top:10px; padding:0 8px; }
.row { display:flex; justify-content:space-between; gap:12px; padding:7px 8px; border-radius:8px; }
.row.total { border-top:1px solid var(--border); margin-top:4px; }
</style>
