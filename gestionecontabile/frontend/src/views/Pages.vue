<template>
  <div>
    <div class="topbar">
      <div class="topbar-title">{{ t('dashboard.title') }}</div>
      <div v-if="page" class="topbar-actions">
        <template v-if="editing">
          <button type="button" class="btn" @click="cancel">{{ t('pages.cancel') }}</button>
          <button type="button" class="btn btn-primary" :disabled="!page.name.trim()" @click="save">{{ t('pages.save') }}</button>
        </template>
        <template v-else>
          <button type="button" class="btn" @click="create">+ {{ t('pages.newPage') }}</button>
          <button v-if="page.mine" type="button" class="btn" @click="edit">{{ t('pages.edit') }}</button>
          <button v-else type="button" class="btn" @click="duplicate">{{ t('pages.duplicate') }}</button>
        </template>
      </div>
    </div>

    <div class="content board">
      <div v-if="error" class="ui-card neg">{{ error }}</div>

      <div v-if="!editing" class="ui-segment tabs">
        <button v-for="p in pages" :key="p.id" type="button" :class="{ active: p.id === page?.id }" @click="select(p.id)">
          {{ p.name }}<span v-if="p.shared" :title="t('pages.shared')"> 👥</span>
        </button>
      </div>

      <template v-if="page">
        <div v-if="editing" class="ui-card settings">
          <label>{{ t('pages.name') }} <input class="ui-input" v-model="page.name" maxlength="80" /></label>
          <label><input type="checkbox" v-model="page.shared" /> {{ t('pages.share') }}</label>
          <button type="button" class="btn btn-sm" @click="duplicate">{{ t('pages.duplicate') }}</button>
          <button v-if="pages.filter(p => p.mine).length > 1" type="button" class="btn btn-sm btn-danger" @click="remove">{{ t('pages.delete') }}</button>
        </div>

        <!-- Filtri della pagina: in modifica si salvano, altrimenti valgono solo ora -->
        <div class="filters-bar">
          <select class="ui-input" v-model="page.config.period">
            <option v-for="v in PERIODS" :key="v" :value="v">{{ t(`pages.periods.${v}`) }}</option>
          </select>
          <input v-if="page.config.period === 'custom'" class="ui-input" type="month" v-model="page.config.month" />
          <template v-if="page.config.period === 'range'">
            <label>{{ t('analysis.from') }} <input class="ui-input" type="date" v-model="page.config.from" /></label>
            <label>{{ t('analysis.to') }} <input class="ui-input" type="date" v-model="page.config.to" /></label>
          </template>
          <select class="ui-input" v-model="page.config.accountId">
            <option :value="undefined">{{ t('reports.allAccounts') }}</option>
            <option v-for="a in accounts" :key="a.id" :value="a.id">{{ a.name }}</option>
          </select>
          <select class="ui-input" v-model="page.config.personId">
            <option :value="undefined">{{ t('analysis.allPersons') }}</option>
            <option v-for="p in persons" :key="p.id" :value="p.id">{{ p.name }}</option>
          </select>
          <select class="ui-input" v-model="page.config.destination">
            <option :value="undefined">{{ t('analysis.allDestinations') }}</option>
            <option v-for="d in ['family', 'personal', 'split']" :key="d" :value="d">{{ t(`transactions.destination.${d}`) }}</option>
          </select>
        </div>

        <div class="grid">
          <section v-for="(w, i) in page.config.widgets" :key="`${page.id}-${w.id}`" class="ui-card widget" :class="`span-${w.size}`">
            <header>
              <h2>{{ title(w) }}</h2>
              <span class="muted">{{ subtitle(w) }}</span>
            </header>

            <div v-if="editing" class="controls">
              <button type="button" class="btn-icon" :disabled="i === 0" :aria-label="t('pages.moveUp')" @click="move(i, -1)">↑</button>
              <button type="button" class="btn-icon" :disabled="i === page.config.widgets.length - 1" :aria-label="t('pages.moveDown')" @click="move(i, 1)">↓</button>
              <select class="ui-input" v-model.number="w.size" :aria-label="t('pages.width')">
                <option v-for="s in [1, 2, 3]" :key="s" :value="s">{{ t(`pages.sizes.${s}`) }}</option>
              </select>
              <template v-if="!['compare', 'subscriptions', 'pending', 'balances', 'report'].includes(w.type)">
                <select class="ui-input" v-model="w.period">
                  <option :value="undefined">{{ t('pages.pagePeriod') }}</option>
                  <option v-for="v in PERIODS" :key="v" :value="v">{{ t(`pages.periods.${v}`) }}</option>
                </select>
                <input v-if="w.period === 'custom'" class="ui-input" type="month" v-model="w.month" />
                <template v-if="w.period === 'range'">
                  <input class="ui-input" type="date" v-model="w.from" :aria-label="t('analysis.from')" />
                  <input class="ui-input" type="date" v-model="w.to" :aria-label="t('analysis.to')" />
                </template>
              </template>
              <button type="button" class="btn-icon" :aria-label="t('pages.remove')" @click="page.config.widgets.splice(i, 1)">✕</button>
            </div>

            <CompareWidget v-if="w.type === 'compare'" :widget="w" :filters="filtersOf(page.config, w)" />
            <DataWidget v-else :widget="w" :filters="filtersOf(page.config, w)" />
          </section>
        </div>

        <div v-if="!page.config.widgets.length" class="ui-card muted">{{ t('pages.empty') }}</div>

        <div v-if="editing" class="ui-card">
          <strong>{{ t('pages.add') }}</strong>
          <div class="catalog">
            <button v-for="type in WIDGET_TYPES.filter(x => x !== 'report')" :key="type" type="button" class="btn btn-sm" @click="add(type)">
              + {{ t(`pages.types.${type}`) }}
            </button>
            <button v-for="r in reports" :key="r.id" type="button" class="btn btn-sm" @click="add('report', r.id)">+ {{ r.name }}</button>
          </div>
        </div>
      </template>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { api } from '../api.js'
import { WIDGET_TYPES, PERIODS, filtersOf, periodLabel, clearCache } from '../utils/widgets.js'
import DataWidget from '../components/widgets/DataWidget.vue'
import CompareWidget from '../components/widgets/CompareWidget.vue'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()

const pages = ref([])
const page = ref(null) // copia di lavoro della pagina aperta
const editing = ref(false)
const error = ref('')
const accounts = ref([])
const persons = ref([])
const reports = ref([])

const clone = v => JSON.parse(JSON.stringify(v))
const original = computed(() => pages.value.find(p => p.id === page.value?.id))

function open(found) {
  page.value = found ? clone(found) : null
  editing.value = false
}
function select(id) {
  open(pages.value.find(p => p.id === id))
  router.replace({ query: { page: id } })
}
async function reload(id) {
  pages.value = (await api.get('api/pages')).data
  const wanted = String(id ?? route.query.page ?? '')
  open(pages.value.find(p => String(p.id) === wanted || p.config.preset === wanted) || pages.value[0])
  if (page.value) router.replace({ query: { page: page.value.id } })
}

async function attempt(action) {
  error.value = ''
  try {
    await action()
  } catch (e) {
    error.value = e?.response?.data?.error || e.message
  }
}

const edit = () => { editing.value = true }
// Annullare una pagina appena creata la elimina, invece di lasciarla vuota.
const fresh = ref(null)
const cancel = () => {
  if (page.value.id !== fresh.value) return open(original.value)
  return attempt(async () => {
    await api.delete(`api/pages/${page.value.id}`)
    await reload('')
  })
}
const save = () => attempt(async () => {
  await api.put(`api/pages/${page.value.id}`, page.value)
  fresh.value = null
  await reload(page.value.id)
})
const make = body => attempt(async () => {
  const created = (await api.post('api/pages', body)).data
  await reload(created.id)
  fresh.value = created.id
  editing.value = true
})
const create = () => make({ name: t('pages.untitled'), config: { period: 'month', widgets: [] } })
const duplicate = () => {
  const { preset, ...config } = clone(page.value.config)
  return make({ name: `${page.value.name} (${t('pages.copy')})`, config })
}
const remove = () => {
  if (!window.confirm(t('pages.confirmDelete', { name: page.value.name }))) return
  return attempt(async () => {
    await api.delete(`api/pages/${page.value.id}`)
    await reload('')
  })
}

function add(type, reportId) {
  const widgets = page.value.config.widgets
  const size = ['kpis', 'compare'].includes(type) ? 3 : ['categories', 'trend', 'report'].includes(type) ? 2 : 1
  widgets.push({ id: `w${Date.now()}`, type, size, ...(reportId && { reportId }) })
}
function move(i, by) {
  const widgets = page.value.config.widgets
  widgets.splice(i + by, 0, ...widgets.splice(i, 1))
}

const title = w => (w.type === 'report' ? reports.value.find(r => r.id === w.reportId)?.name : '') || t(`pages.types.${w.type}`)
const subtitle = w =>
  ['compare', 'subscriptions', 'pending', 'balances', 'report'].includes(w.type)
    ? ''
    : periodLabel(filtersOf(page.value.config, w).period, t('pages.periods.all'))

onMounted(() => {
  clearCache() // i movimenti possono essere cambiati da quando si era qui
  attempt(async () => {
    await reload()
    const safe = url => api.get(url).then(r => r.data).catch(() => [])
    ;[accounts.value, persons.value, reports.value] = await Promise.all([
      safe('api/accounts'), safe('api/persons'), safe('api/reports/custom'),
    ])
  })
})
</script>

<style scoped>
.board { max-width:1200px; display:flex; flex-direction:column; gap:16px; }
.tabs { align-self:flex-start; max-width:100%; overflow-x:auto; }
.tabs button { white-space:nowrap; }
.settings, .filters-bar, .controls, .catalog { display:flex; flex-wrap:wrap; align-items:center; gap:8px; }
.catalog { margin-top:10px; }
.grid { display:grid; grid-template-columns:repeat(3, minmax(0,1fr)); gap:16px; align-items:start; }
.span-1 { grid-column:span 1; }
.span-2 { grid-column:span 2; }
.span-3 { grid-column:span 3; }
.widget header { display:flex; flex-wrap:wrap; justify-content:space-between; align-items:baseline; gap:8px; margin-bottom:12px; }
.widget h2 { font-size:15px; font-weight:600; }
.controls { margin-bottom:12px; padding-bottom:12px; border-bottom:1px dashed var(--border); }
.muted { color:var(--text-2); font-size:13px; }
.neg { color:var(--coral); }
@media (max-width: 900px) {
  .grid { grid-template-columns:minmax(0,1fr); }
  .span-1, .span-2, .span-3 { grid-column:auto; }
}
</style>
