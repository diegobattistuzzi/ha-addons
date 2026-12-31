<template>
  <div>
    <div class="topbar">
      <div class="topbar-title">{{ t('documents.title') }}</div>
      <div class="type-tabs">
        <button :class="['tab', tab==='coverage'  && 'active']" @click="tab='coverage'">{{ t('documents.tabs.coverage') }}</button>
        <button :class="['tab', tab==='documents' && 'active']" @click="tab='documents'">{{ t('documents.tabs.documents') }}</button>
      </div>
    </div>

    <div class="content">
      <div v-if="loading" class="empty">{{ t('documents.loading') }}</div>
      <div v-else-if="error" class="empty error-msg">{{ error }}</div>

      <!-- Sintesi: fino a che giorno e' caricato ogni conto -->
      <table v-if="!loading && !error && lastLoaded.length" class="doc-table last-loaded">
        <thead>
          <tr>
            <th>{{ t('documents.list.table.account') }}</th>
            <th>{{ t('documents.summary.lastDay') }}</th>
            <th>{{ t('documents.summary.age') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in lastLoaded" :key="row.id">
            <td class="doc-name">{{ bankEmoji(row.bank) }} {{ row.name }}</td>
            <td>{{ row.last ? formatDay(row.last) : t('documents.summary.never') }}</td>
            <td>{{ row.last ? t('documents.summary.daysAgo', { days: row.days }) : '—' }}</td>
          </tr>
        </tbody>
      </table>

      <template v-if="!loading && !error && tab === 'coverage'">
        <div v-if="!coverageByAccount.length" class="empty">
          {{ t('documents.coverage.empty') }}
        </div>
        <template v-else>
          <div class="info-box">
            {{ t('documents.coverage.infoBox') }}
          </div>
          <div v-for="acc in coverageByAccount" :key="acc.accountId" class="coverage-account">
            <div class="coverage-account-header">
              <span class="coverage-account-name">{{ bankEmoji(acc.bank) }} {{ acc.accountName }}</span>
              <span class="coverage-account-range">{{ t('documents.coverage.coveredRange', { from: formatDay(acc.from), to: formatDay(acc.to) }) }}</span>
            </div>
            <table class="doc-table">
              <thead>
                <tr>
                  <th>{{ t('documents.coverage.table.file') }}</th>
                  <th>{{ t('documents.coverage.table.from') }}</th>
                  <th>{{ t('documents.coverage.table.to') }}</th>
                  <th>{{ t('documents.coverage.table.transactions') }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in acc.rows" :key="row.key" :class="row.type === 'gap' && 'coverage-gap-row'">
                  <td v-if="row.type === 'gap'" colspan="4">{{ t('documents.coverage.gapWarning', { days: row.gapDays, unit: row.gapDays === 1 ? t('documents.coverage.dayUnit.singular') : t('documents.coverage.dayUnit.plural') }) }}</td>
                  <template v-else>
                    <td class="doc-name">{{ row.filename }}</td>
                    <td>{{ formatDay(row.period_start) }}</td>
                    <td>{{ formatDay(row.period_end) }}</td>
                    <td>{{ row.tx_count }}</td>
                  </template>
                </tr>
              </tbody>
            </table>
          </div>
        </template>
      </template>

      <template v-else-if="!loading && !error">
        <div v-if="!documents.length" class="empty">
          {{ t('documents.list.empty') }}
        </div>
        <table v-else class="doc-table">
          <thead>
            <tr>
              <th>{{ t('documents.list.table.file') }}</th>
              <th>{{ t('common.type') }}</th>
              <th>{{ t('documents.list.table.account') }}</th>
              <th>{{ t('documents.list.table.uploadedAt') }}</th>
              <th>{{ t('documents.list.table.size') }}</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="d in documents" :key="d.id">
              <td class="doc-name">{{ d.filename }}</td>
              <td>
                <span v-if="d.transaction_id" class="doc-tag">{{ t('documents.list.tag.attachedTransaction', { id: d.transaction_id }) }}</span>
                <span v-else-if="d.import_batch_id" class="doc-tag">{{ t('documents.list.tag.statement') }}</span>
                <span v-else class="muted">—</span>
              </td>
              <td>{{ accountName(d.account_id) }}</td>
              <td>{{ formatDate(d.uploaded_at) }}</td>
              <td>{{ formatSize(d.size_bytes) }}</td>
              <td class="doc-actions">
                <button class="btn btn-sm" @click="download(d)">{{ t('documents.list.download') }}</button>
                <button class="btn-icon danger" @click="remove(d)" :title="t('documents.list.deleteTitle')">✕</button>
              </td>
            </tr>
          </tbody>
        </table>
      </template>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { api, downloadFile } from '../api.js'

const { t } = useI18n()

const documents = ref([])
const accounts  = ref([])
const loading   = ref(true)
const error     = ref('')
const tab       = ref('coverage')

// Solo gli estratti conto veri (import_batch_id, non un allegato singolo su
// una transazione) con almeno una transazione collegata: period_start/
// period_end/tx_count arrivano gia' calcolati da GET /api/documents (MIN/MAX
// delle date delle transazioni con quel document_id), non da un periodo
// dichiarato nel nome del file - riflettono cosa e' stato DAVVERO importato.
const coverageByAccount = computed(() => {
  const byAccount = new Map()
  for (const d of documents.value) {
    if (!d.import_batch_id || !d.period_start || !d.period_end) continue
    if (!byAccount.has(d.account_id)) byAccount.set(d.account_id, [])
    byAccount.get(d.account_id).push(d)
  }
  const result = []
  for (const [accountId, docs] of byAccount) {
    docs.sort((a, b) => a.period_start.localeCompare(b.period_start))
    // Righe gia' appiattite (l'eventuale avviso di buco e' una riga a se',
    // non un secondo elemento radice dentro lo stesso v-for): un v-for su un
    // <template> con piu' figli condizionali forza a mettere :key sul
    // <template> stesso, in conflitto con la regola eslint vue/no-v-for-
    // template-key - appiattendo qui evitiamo il problema alla radice invece
    // di doverlo sopprimere.
    const rows = []
    docs.forEach((d, i) => {
      if (i > 0) {
        const prevEnd = new Date(docs[i - 1].period_end + 'T00:00:00')
        const curStart = new Date(d.period_start + 'T00:00:00')
        const gapDays = Math.round((curStart - prevEnd) / 86400000) - 1
        if (gapDays > 0) rows.push({ type: 'gap', key: `gap-${d.id}`, gapDays })
      }
      rows.push({ type: 'doc', key: d.id, ...d })
    })
    const acc = accounts.value.find(a => a.id === accountId)
    result.push({
      accountId,
      accountName: acc ? acc.name : t('documents.list.accountFallback', { id: accountId }),
      bank: acc?.bank,
      from: docs[0].period_start,
      to: docs.reduce((max, d) => (d.period_end > max ? d.period_end : max), ''),
      rows,
    })
  }
  result.sort((a, b) => a.accountName.localeCompare(b.accountName))
  return result
})

// Ultimo giorno coperto dagli estratti di ogni conto attivo (i contanti non
// hanno estratti): in cima i conti mai caricati, poi i piu' arretrati.
const lastLoaded = computed(() => {
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  return accounts.value
    .filter(a => a.is_active !== 0 && a.type !== 'cash')
    .map(a => {
      const last = documents.value
        .filter(d => d.account_id === a.id && d.import_batch_id && d.period_end)
        .reduce((max, d) => (d.period_end > max ? d.period_end : max), '')
      const days = last ? Math.max(0, Math.round((today - new Date(last + 'T00:00:00')) / 86400000)) : null
      return { id: a.id, name: a.name, bank: a.bank, last, days }
    })
    .sort((a, b) => a.last.localeCompare(b.last) || a.name.localeCompare(b.name))
})

const bankEmoji = b => ({ fineco:'🏦', ing:'🧡', n26:'🖤', revolut:'🌐', wise:'💚', hellobank:'💙', cash:'💵', other:'🏧' })[b] || '🏧'

function accountName(accountId) {
  const acc = accounts.value.find(a => a.id === accountId)
  return acc ? acc.name : (accountId ? t('documents.list.accountFallback', { id: accountId }) : '—')
}

function formatDate(value) {
  if (!value) return '—'
  return new Date(value.replace(' ', 'T') + 'Z').toLocaleString('it-IT')
}

function formatDay(value) {
  if (!value) return '—'
  return new Date(value + 'T00:00:00').toLocaleDateString('it-IT')
}

function formatSize(bytes) {
  if (!bytes) return '—'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

function download(d) {
  downloadFile(`api/documents/${d.id}/download`, d.filename)
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const [docsRes, accountsRes] = await Promise.all([
      api.get('api/documents'),
      api.get('api/accounts'),
    ])
    documents.value = docsRes.data
    accounts.value = accountsRes.data
  } catch (e) {
    error.value = e?.response?.data?.error || e.message || t('documents.error.loadFailed')
  } finally {
    loading.value = false
  }
}

async function remove(d) {
  if (!confirm(t('documents.confirmDelete', { filename: d.filename }))) return
  try {
    await api.delete(`api/documents/${d.id}`)
    load()
  } catch (e) {
    alert(e?.response?.data?.error || t('documents.error.deleteFailed'))
  }
}

onMounted(load)
</script>

<style scoped>
.topbar { background:var(--surface); border-bottom:1px solid var(--border); padding:0 28px; height:56px; display:flex; align-items:center; justify-content:space-between; position:sticky; top:0; z-index:10; }
.topbar-title { font-size:15px; font-weight:600; }

.type-tabs { display:flex; gap:4px; }
.tab { padding:6px 14px; font-size:13px; border:none; background:none; cursor:pointer; color:var(--text-3); border-radius:4px; }
.tab.active { background:var(--border); color:var(--primary); font-weight:600; }

.content { padding:28px; max-width:1000px; }

.empty { text-align:center; padding:60px; color:var(--text-3); font-size:13px; }
.error-msg { color:var(--coral); }

.info-box { padding:10px 14px; background:var(--primary-soft); border:1px solid var(--primary); font-size:12px; color:var(--primary); line-height:1.6; margin-bottom:16px; }

.last-loaded { margin-bottom:24px; }
.coverage-account { margin-bottom:24px; }
.coverage-account-header { display:flex; justify-content:space-between; align-items:baseline; margin-bottom:6px; }
.coverage-account-name { font-size:14px; font-weight:600; color:var(--primary); }
.coverage-account-range { font-size:12px; color:var(--text-2); }
.coverage-gap-row td { background:var(--coral-soft); color:var(--coral); font-size:12px; font-weight:500; padding:6px 14px; }

.doc-table { width:100%; border-collapse:collapse; background:var(--surface); border:1px solid var(--border); }
.doc-table th { text-align:left; font-size:11px; text-transform:uppercase; letter-spacing:.05em; color:var(--text-3); padding:10px 14px; border-bottom:1px solid var(--border); }
.doc-table td { padding:10px 14px; font-size:13px; border-bottom:1px solid var(--border); }
.doc-name { font-weight:500; }
.doc-tag { font-size:11px; color:var(--text-2); white-space:nowrap; }
.muted { color:var(--border); }
.doc-actions { display:flex; gap:8px; align-items:center; white-space:nowrap; }

.btn { display:inline-flex; align-items:center; gap:6px; padding:6px 12px; font-size:12px; cursor:pointer; border:1px solid var(--border); background:var(--surface); color:var(--text-2); text-decoration:none; }
.btn-sm { padding:5px 10px; font-size:12px; }
.btn-icon { width:26px; height:26px; border:1px solid var(--border); background:var(--surface); cursor:pointer; font-size:12px; display:grid; place-items:center; }
.btn-icon.danger:hover { background:var(--coral-soft); border-color:var(--coral); color:var(--coral); }
</style>
