<template>
  <div class="dups">
    <div class="topbar">
      <div>
        <div class="topbar-title">{{ t('duplicates.title') }}</div>
        <div class="topbar-meta">{{ t('duplicates.count', { count: visible.length }) }}</div>
      </div>
      <div class="topbar-actions">
        <select class="input input-sm" v-model="accountId">
          <option value="">{{ t('duplicates.allAccounts') }}</option>
          <option v-for="a in accounts" :key="a.id" :value="a.id">{{ a.name }}</option>
        </select>
        <button class="btn btn-sm" @click="load" :disabled="loading || applying">{{ t('duplicates.reload') }}</button>
        <button class="btn btn-sm btn-primary" :disabled="!decided.length || applying" @click="apply">
          {{ applying ? '...' : t('duplicates.confirm', { count: decided.length }) }}
        </button>
      </div>
    </div>

    <div class="content">
      <p class="hint">{{ t('duplicates.hint') }}</p>
      <div v-if="error" class="empty neg">{{ error }}</div>
      <div v-if="loading" class="empty">…</div>
      <div v-else-if="!visible.length && !error" class="empty">{{ t('duplicates.empty') }}</div>

      <div v-for="pair in visible" :key="key(pair)" class="pair">
        <div class="pair-head">
          <span>{{ t('duplicates.similarity', { pct: Math.round(pair.similarity * 100) }) }}</span>
          <strong class="num" :class="pair.a.amount < 0 ? 'neg' : 'pos'">{{ fmt(pair.a.amount) }}</strong>
          <span>{{ name(accounts, pair.a.account_id) }}</span>
          <button class="btn btn-sm head-action" :class="{ 'btn-primary': pair.decision === 'dismiss' }" @click="toggle(pair, 'dismiss')">
            {{ pair.decision === 'dismiss' ? '✓ ' : '' }}{{ t('duplicates.notDuplicate') }}
          </button>
        </div>
        <table>
          <thead>
            <tr>
              <th></th>
              <th v-for="side in SIDES" :key="side" :class="{ removing: pair.decision === side }">
                <button class="btn btn-sm" :class="pair.decision === side ? 'btn-primary' : 'btn-danger'" @click="toggle(pair, side)">
                  {{ pair.decision === side ? t('duplicates.willDelete') : t('duplicates.deleteThis') }}
                </button>
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in rows(pair)" :key="row.label" :class="{ different: row.a !== row.b }">
              <th scope="row">{{ row.label }}</th>
              <td v-for="side in SIDES" :key="side" :class="{ removing: pair.decision === side }">{{ row[side] || '—' }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { api } from '../api.js'

const { t } = useI18n()
const SIDES = ['a', 'b']

const pairs = ref([])
const accounts = ref([])
const categories = ref([])
const persons = ref([])
const accountId = ref('')
const loading = ref(true)
const applying = ref(false)
const error = ref('')

const key = p => `${p.a.id}-${p.b.id}`
const visible = computed(() => pairs.value.filter(p => !accountId.value || p.a.account_id === accountId.value))
// Si applicano solo le scelte sulle coppie in vista, non quelle nascoste dal filtro.
const decided = computed(() => visible.value.filter(p => p.decision))

const fmt = v => new Intl.NumberFormat('it-IT', { style: 'currency', currency: 'EUR' }).format(v)
const day = v => (v ? new Date(`${v}T00:00:00`).toLocaleDateString('it-IT') : '')
const name = (list, id) => list.find(x => x.id === id)?.name || ''

function values(tx) {
  return {
    date: day(tx.date),
    valueDate: day(tx.value_date),
    merchant: tx.merchant_name,
    description: tx.description_raw,
    category: name(categories.value, tx.category_id ?? tx.ai_category_id),
    destination: tx.destination ? t(`transactions.destination.${tx.destination}`) : '',
    paidBy: name(persons.value, tx.paid_by_person_id),
    source: ['manual', 'android-notification', 'ha-service'].includes(tx.import_source)
      ? t(`duplicates.sources.${tx.import_source}`)
      : t('duplicates.sources.statement'),
    status: t(tx.is_confirmed ? 'duplicates.confirmed' : 'duplicates.unconfirmed'),
    notes: tx.notes,
  }
}
function rows(pair) {
  const a = values(pair.a)
  const b = values(pair.b)
  return Object.keys(a)
    .filter(field => a[field] || b[field])
    .map(field => ({ label: t(`duplicates.fields.${field}`), a: a[field], b: b[field] }))
}

function toggle(pair, decision) {
  pair.decision = pair.decision === decision ? null : decision
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const [dups, acc, cat, per] = await Promise.all(
      ['api/transactions/duplicates', 'api/accounts', 'api/categories', 'api/persons'].map(url => api.get(url)),
    )
    pairs.value = dups.data.map(pair => ({ ...pair, decision: null }))
    accounts.value = acc.data
    categories.value = cat.data
    persons.value = per.data
  } catch (e) {
    error.value = e?.response?.data?.error || t('duplicates.loadError')
  } finally {
    loading.value = false
  }
}

async function apply() {
  if (!confirm(t('duplicates.confirmApply', { count: decided.value.length }))) return
  applying.value = true
  error.value = ''
  // Lo stesso movimento puo' stare in piu' coppie: non si elimina due volte, e
  // non si elimina la copia rimasta di una gia' eliminata.
  const deleted = new Set()
  let failed = ''
  try {
    for (const pair of decided.value) {
      if (pair.decision === 'dismiss') {
        await api.post('api/transactions/duplicates/dismiss', { transactionIdA: pair.a.id, transactionIdB: pair.b.id })
      } else if (!deleted.has(pair.a.id) && !deleted.has(pair.b.id)) {
        await api.delete(`api/transactions/${pair[pair.decision].id}`)
        deleted.add(pair[pair.decision].id)
      }
    }
  } catch (e) {
    failed = e?.response?.data?.error || t('duplicates.applyError')
  }
  await load()
  if (failed) error.value = failed
  applying.value = false
}

onMounted(load)
</script>

<style scoped>
.topbar { background:var(--surface); border-bottom:1px solid var(--border); padding:8px 28px; min-height:56px; display:flex; flex-wrap:wrap; gap:8px; align-items:center; justify-content:space-between; position:sticky; top:0; z-index:10; }
.topbar-title { font-size:15px; font-weight:600; }
.topbar-meta, .hint { font-size:12px; color:var(--text-3); }
.topbar-actions { display:flex; flex-wrap:wrap; gap:8px; }
.content { padding:20px 28px; }
.empty { text-align:center; padding:60px; color:var(--text-3); font-size:13px; }
.pos { color:var(--teal); }
.neg { color:var(--coral); }
.num { font-variant-numeric:tabular-nums; }
.pair { background:var(--surface); border:1px solid var(--border); border-radius:12px; margin-top:14px; overflow-x:auto; }
.pair-head { display:flex; flex-wrap:wrap; align-items:center; gap:14px; padding:10px 12px; font-size:13px; border-bottom:1px solid var(--border); }
.head-action { margin-left:auto; }
table { width:100%; border-collapse:collapse; table-layout:fixed; min-width:520px; font-size:13px; }
th, td { padding:6px 12px; text-align:left; vertical-align:top; overflow-wrap:anywhere; }
th:first-child { width:140px; font-weight:500; color:var(--text-3); }
tbody tr { border-top:1px solid var(--surface-2); }
tr.different td { font-weight:700; }
.removing { background:var(--coral-soft); }
</style>
