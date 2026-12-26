<template>
  <div class="cat-picker">
    <input
      ref="inputEl"
      class="input cat-picker-input"
      :class="inputClass"
      v-model="query"
      :placeholder="placeholder"
      autocomplete="off"
      @focus="onFocus"
      @blur="onBlur"
      @keydown="onKeydown"
    />
    <div v-if="open" class="cat-picker-list">
      <div class="cat-picker-opt" :class="{ hl: highlighted === -1 }" @mousedown.prevent="choose(null)">
        {{ clearLabel }}
      </div>
      <div v-for="(p, i) in filtered" :key="p.id" class="cat-picker-opt" :class="{ hl: i === highlighted }"
        @mousedown.prevent="choose(p)">
        {{ p.icon }} {{ p.name }}
      </div>
      <div v-if="!filtered.length" class="cat-picker-empty">{{ t('projectPicker.noResults') }}</div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, watch, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()

const props = defineProps({
  modelValue: { type: [Number, String, null], default: '' },
  projects: { type: Array, required: true },
  clearLabel: { type: String, default: '' },
  placeholder: { type: String, default: '' },
  inputClass: { type: String, default: '' },
  autofocus: { type: Boolean, default: false },
})

const clearLabel = computed(() => props.clearLabel || t('projectPicker.clearLabel'))
const placeholder = computed(() => props.placeholder || t('projectPicker.placeholder'))
const emit = defineEmits(['update:modelValue', 'blur-close'])

const query = ref('')
const open = ref(false)
const highlighted = ref(-1)
const inputEl = ref(null)

const sorted = computed(() => [...props.projects].sort((a, b) => a.name.localeCompare(b.name)))

const selected = computed(() => props.projects.find(p => p.id === props.modelValue) || null)
const displayLabel = p => (p ? `${p.icon ? p.icon + ' ' : ''}${p.name}` : '')

watch(
  () => props.modelValue,
  () => { if (!open.value) query.value = displayLabel(selected.value) },
  { immediate: true }
)

const filtered = computed(() => {
  const q = query.value.trim().toLowerCase()
  if (!q) return sorted.value
  return sorted.value.filter(p => p.name.toLowerCase().includes(q))
})

function onFocus() {
  open.value = true
  query.value = ''
  highlighted.value = -1
}

function onBlur() {
  open.value = false
  query.value = displayLabel(selected.value)
  emit('blur-close')
}

onMounted(() => {
  if (props.autofocus) inputEl.value?.focus()
})

function choose(p) {
  emit('update:modelValue', p ? p.id : '')
  query.value = displayLabel(p)
  open.value = false
}

function onKeydown(e) {
  if (!open.value) return
  if (e.key === 'ArrowDown') {
    e.preventDefault()
    highlighted.value = Math.min(highlighted.value + 1, filtered.value.length - 1)
  } else if (e.key === 'ArrowUp') {
    e.preventDefault()
    highlighted.value = Math.max(highlighted.value - 1, -1)
  } else if (e.key === 'Enter') {
    e.preventDefault()
    if (highlighted.value === -1) choose(null)
    else choose(filtered.value[highlighted.value])
  } else if (e.key === 'Escape') {
    open.value = false
    query.value = displayLabel(selected.value)
    inputEl.value?.blur()
  }
}
</script>

<style scoped>
.cat-picker { position: relative; }
.cat-picker-input { width: 100%; }
.cat-picker-list {
  position: absolute; top: calc(100% + 2px); left: 0; right: 0; z-index: 50;
  background: var(--surface); border: 1px solid var(--border); max-height: 240px; overflow-y: auto;
  box-shadow: 0 4px 12px rgba(0,0,0,.08);
}
.cat-picker-opt { padding: 7px 11px; font-size: 13px; cursor: pointer; }
.cat-picker-opt:hover, .cat-picker-opt.hl { background: var(--primary-soft); }
.cat-picker-empty { padding: 7px 11px; font-size: 12px; color: var(--text-3); }
</style>
