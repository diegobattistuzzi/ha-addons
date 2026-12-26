<template>
  <div>
    <div class="topbar">
      <div class="topbar-title">{{ t('projects.title') }}</div>
      <div class="topbar-actions">
        <button class="btn btn-primary btn-sm" @click="openAdd">+ {{ t('common.add') }}</button>
      </div>
    </div>

    <div class="content">
      <div v-if="loading" class="empty">{{ t('common.loading') }}</div>
      <div v-else-if="error" class="empty err">{{ error }}</div>
      <div v-else-if="!filtered.length" class="empty">{{ t('projects.emptyState') }}</div>

      <div v-else class="cat-table">
        <div class="cat-header">
          <div>{{ t('projects.headers.icon') }}</div><div>{{ t('common.name') }}</div><div>{{ t('projects.headers.period') }}</div><div>{{ t('projects.headers.note') }}</div><div></div>
        </div>
        <div v-for="p in filtered" :key="p.id" class="cat-row" :class="{ inactive: !p.is_active }">
          <div class="cat-icon">{{ p.icon || '📁' }}</div>
          <div class="cat-name">{{ p.name }}</div>
          <div class="cat-period">
            <span v-if="p.start_date || p.end_date">{{ p.start_date || '—' }} → {{ p.end_date || '—' }}</span>
            <span v-else class="muted">—</span>
          </div>
          <div class="cat-note">{{ p.note || '—' }}</div>
          <div class="cat-actions">
            <button class="btn-icon" @click="openEdit(p)" :title="t('common.edit')">✎</button>
            <button class="btn-icon" @click="toggle(p)" :title="p.is_active ? t('projects.deactivateTitle') : t('projects.reactivateTitle')">
              {{ p.is_active ? '⏻' : '↺' }}
            </button>
            <button class="btn-icon danger" @click="remove(p)" :title="t('projects.deleteTitle')">🗑</button>
          </div>
        </div>
      </div>
    </div>

    <!-- Modal -->
    <div v-if="showModal" class="modal-backdrop" @click.self="showModal=false">
      <div class="modal">
        <div class="modal-header">
          <span>{{ editId ? t('projects.editTitle') : t('projects.newTitle') }}</span>
          <button class="btn-icon" @click="showModal=false">✕</button>
        </div>
        <div class="modal-body">
          <div class="form-row">
            <div class="form-group">
              <label class="label">{{ t('projects.form.iconLabel') }}</label>
              <input class="input" v-model="form.icon" placeholder="✈️" />
            </div>
            <div class="form-group">
              <label class="label">{{ t('projects.form.colorLabel') }}</label>
              <input class="input" type="color" v-model="form.color" />
            </div>
          </div>
          <div class="form-group">
            <label class="label">{{ t('projects.form.nameLabel') }}</label>
            <input class="input" v-model="form.name" :placeholder="t('projects.form.namePlaceholder')" autofocus />
          </div>
          <div class="form-row">
            <div class="form-group">
              <label class="label">{{ t('projects.form.startDateLabel') }}</label>
              <input class="input" type="date" v-model="form.startDate" />
            </div>
            <div class="form-group">
              <label class="label">{{ t('projects.form.endDateLabel') }}</label>
              <input class="input" type="date" v-model="form.endDate" />
            </div>
          </div>
          <div class="form-group">
            <label class="label">{{ t('projects.form.noteLabel') }}</label>
            <input class="input" v-model="form.note" :placeholder="t('projects.form.notePlaceholder')" />
          </div>
          <div v-if="formError" class="form-error">{{ formError }}</div>
        </div>
        <div class="modal-footer">
          <button class="btn" @click="showModal=false">{{ t('common.cancel') }}</button>
          <button class="btn btn-primary" @click="save" :disabled="saving">{{ saving ? '...' : t('common.save') }}</button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { api } from '../api.js'

const { t } = useI18n()

const projects  = ref([])
const loading   = ref(true)
const error     = ref('')
const showModal = ref(false)
const saving    = ref(false)
const formError = ref('')
const editId    = ref(null)

const filtered = computed(() =>
  [...projects.value]
    .filter(p => p.is_active !== false)
    .sort((a, b) => (b.start_date || '').localeCompare(a.start_date || '') || a.name.localeCompare(b.name))
)

const emptyForm = () => ({ name: '', icon: '', color: '', startDate: '', endDate: '', note: '' })
const form = ref(emptyForm())

async function load() {
  loading.value = true
  error.value = ''
  try {
    const res = await api.get('api/projects')
    projects.value = res.data
  } catch (e) {
    error.value = e?.response?.data?.error || e.message
  } finally {
    loading.value = false
  }
}

function openAdd() {
  form.value = emptyForm()
  editId.value = null
  formError.value = ''
  showModal.value = true
}

function openEdit(p) {
  form.value = {
    name: p.name,
    icon: p.icon || '',
    color: p.color || '',
    startDate: p.start_date || '',
    endDate: p.end_date || '',
    note: p.note || '',
  }
  editId.value = p.id
  formError.value = ''
  showModal.value = true
}

async function save() {
  formError.value = ''
  if (!form.value.name.trim()) { formError.value = t('projects.nameRequired'); return }
  saving.value = true
  try {
    const payload = {
      name:      form.value.name,
      icon:      form.value.icon || null,
      color:     form.value.color || null,
      startDate: form.value.startDate || null,
      endDate:   form.value.endDate || null,
      note:      form.value.note || null,
    }
    if (editId.value) {
      await api.put(`api/projects/${editId.value}`, payload)
    } else {
      await api.post('api/projects', payload)
    }
    showModal.value = false
    load()
  } catch (e) {
    formError.value = e?.response?.data?.error || e.message
  } finally {
    saving.value = false
  }
}

async function toggle(p) {
  await api.put(`api/projects/${p.id}`, { isActive: !p.is_active })
  load()
}

async function remove(p) {
  if (!confirm(t('projects.deleteConfirm', { name: p.name }))) return
  try {
    await api.delete(`api/projects/${p.id}`)
    load()
  } catch (e) {
    alert(e?.response?.data?.error || t('projects.deleteError'))
  }
}

onMounted(load)
</script>

<style scoped>
.topbar { background:var(--surface); border-bottom:1px solid var(--border); padding:0 28px; height:56px; display:flex; align-items:center; justify-content:space-between; position:sticky; top:0; z-index:10; }
.topbar-title { font-size:15px; font-weight:600; }
.topbar-actions { display:flex; align-items:center; gap:10px; }

.content { padding:28px; max-width:960px; }
.empty { text-align:center; padding:60px; color:var(--text-3); font-size:13px; }
.err   { color:var(--coral); }

.cat-table { background:var(--surface); border:1px solid var(--border); }
.cat-header { display:grid; grid-template-columns:44px 1fr 200px 1fr 96px; padding:10px 16px; background:var(--surface-2); font-size:11px; letter-spacing:.06em; text-transform:uppercase; color:var(--text-3); border-bottom:1px solid var(--border); gap:12px; }
.cat-row    { display:grid; grid-template-columns:44px 1fr 200px 1fr 96px; padding:10px 16px; border-bottom:1px solid var(--border); align-items:center; gap:12px; }
.cat-row:last-child { border-bottom:none; }
.cat-row:hover { background:var(--surface-2); }
.cat-row.inactive { opacity:.45; }
.cat-icon    { font-size:18px; }
.cat-name    { font-size:13px; font-weight:500; }
.cat-period  { font-size:12px; color:var(--text-2); font-variant-numeric:tabular-nums; }
.cat-note    { font-size:12px; color:var(--text-2); }
.cat-actions { display:flex; gap:4px; }
.muted   { color:var(--border); }

.btn { display:inline-flex; align-items:center; padding:7px 14px; font-size:13px; cursor:pointer; border:1px solid var(--border); background:var(--surface); color:var(--text-2); }
.btn:disabled { opacity:.5; cursor:not-allowed; }
.btn-primary { background:var(--primary); color:#fff; border-color:var(--primary); }
.btn-sm { padding:5px 10px; font-size:12px; }
.btn-icon { width:28px; height:28px; border:1px solid var(--border); background:var(--surface); cursor:pointer; font-size:12px; display:grid; place-items:center; }
.btn-icon.danger:hover { background:var(--coral-soft); border-color:var(--coral); color:var(--coral); }

.modal-backdrop { position:fixed; inset:0; background:rgba(0,0,0,.35); z-index:100; display:grid; place-items:center; }
.modal { background:var(--surface); width:520px; max-width:95vw; border:1px solid var(--border); display:flex; flex-direction:column; }
.modal-header { padding:16px 20px; border-bottom:1px solid var(--border); display:flex; justify-content:space-between; align-items:center; font-size:14px; font-weight:600; }
.modal-body   { padding:20px; display:flex; flex-direction:column; gap:14px; }
.modal-footer { padding:16px 20px; border-top:1px solid var(--border); display:flex; justify-content:flex-end; gap:8px; }
.form-row  { display:grid; grid-template-columns:1fr 1fr; gap:14px; }
.form-group { display:flex; flex-direction:column; gap:6px; }
.label { font-size:12px; font-weight:500; color:var(--text-2); }
.input { padding:8px 11px; border:1px solid var(--border); background:var(--surface-2); font-size:13px; font-family:inherit; outline:none; }
.input:focus { border-color:var(--primary); background:var(--surface); }
.form-error { font-size:12px; color:var(--coral); }
</style>
