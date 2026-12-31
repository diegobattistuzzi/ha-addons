<template>
  <div v-if="authState === 'checking'" class="boot-check"></div>

  <div v-else-if="authState === 'denied'" class="denied-page">
    <div class="denied-icon">🔒</div>
    <div class="denied-title">{{ t('app.denied.title') }}</div>
    <div class="denied-text">{{ isMobileRoute ? t('app.denied.mobileText') : t('app.denied.appText') }}</div>
  </div>

  <div v-else-if="isMobileRoute" class="mobile-shell">
    <main class="mobile-main">
      <RouterView />
    </main>
    <nav class="mobile-tabbar">
      <RouterLink to="/mobile/scan" class="mobile-tab"><span>📷</span>{{ t('app.nav.mobileScan') }}</RouterLink>
      <RouterLink to="/mobile/transactions" class="mobile-tab"><span>↕</span>{{ t('app.nav.transactions') }}</RouterLink>
    </nav>
  </div>

  <div v-else class="app-shell">
    <div v-if="menuOpen" class="scrim" @click="menuOpen = false"></div>
    <aside class="sidebar" :class="{ open: menuOpen }">
      <div class="sidebar-logo">
        <div class="logo-icon"><NavIcon name="accounts" /></div>
        <div>
          <div class="logo-name">{{ t('app.name') }}</div>
          <div class="logo-sub">{{ t('app.sub') }}</div>
        </div>
      </div>
      <nav class="sidebar-nav">
        <template v-for="g in navGroups" :key="g.label">
          <div class="nav-label">{{ t(g.label) }}</div>
          <RouterLink v-for="i in g.items" :key="i.to" :to="i.to" class="nav-item" @click="menuOpen = false">
            <NavIcon :name="i.icon" />{{ t(i.label) }}
          </RouterLink>
        </template>
      </nav>
      <div class="sidebar-footer">
        <span v-if="currentPerson" class="identity-row">
          {{ t('app.viewAs') }} <strong>{{ currentPerson.name }}</strong>
        </span>
        <span class="lang-row">
          <button v-for="l in locales" :key="l" class="lang-btn" :class="{ active: locale === l }" @click="changeLocale(l)">{{ l.toUpperCase() }}</button>
        </span>
        <span>{{ month }} · v{{ appVersion }}</span>
      </div>
    </aside>
    <main class="main-area">
      <RouterView />
    </main>
    <nav class="bottom-bar">
      <RouterLink v-for="i in bottomItems" :key="i.to" :to="i.to" class="bottom-item" @click="menuOpen = false">
        <NavIcon :name="i.icon" />{{ t(i.label) }}
      </RouterLink>
      <button type="button" class="bottom-item" :aria-expanded="menuOpen" @click="menuOpen = !menuOpen">
        <NavIcon name="more" />{{ t('app.more') }}
      </button>
    </nav>
    <IdentityPicker />
  </div>
</template>

<script setup>
import { ref, computed, onMounted, h } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import { api } from './api.js'
import { getPersonId } from './identity.js'
import { getMobileToken } from './mobileToken.js'
import { setLocale, SUPPORTED_LOCALES } from './i18n/index.js'
import IdentityPicker from './components/IdentityPicker.vue'

const { t, locale } = useI18n()
const locales = SUPPORTED_LOCALES
const route = useRoute()
const appVersion = __APP_VERSION__

// Voci del menu, per gruppi; sul telefono le prime quattro stanno nella barra in basso.
const mainItems = [
  { to: '/dashboard', icon: 'dashboard', label: 'app.nav.dashboard' },
  { to: '/transactions', icon: 'transactions', label: 'app.nav.transactions' },
  { to: '/assistant', icon: 'assistant', label: 'app.nav.assistant' },
  { to: '/duplicati', icon: 'duplicates', label: 'app.nav.duplicates' },
  { to: '/documenti', icon: 'documents', label: 'app.nav.documents' },
  { to: '/email', icon: 'email', label: 'app.nav.email' },
]
const registryItems = [
  { to: '/persons', icon: 'persons', label: 'app.nav.persons' },
  { to: '/accounts', icon: 'accounts', label: 'app.nav.accounts' },
  { to: '/categories', icon: 'categories', label: 'app.nav.categories' },
  { to: '/projects', icon: 'projects', label: 'app.nav.projects' },
  { to: '/rules', icon: 'rules', label: 'app.nav.rules' },
]
const configItems = [
  { to: '/setup', icon: 'setup', label: 'app.nav.setup' },
  { to: '/guida', icon: 'guida', label: 'app.nav.guida' },
]
const navGroups = [
  { label: 'app.navMain', items: mainItems },
  { label: 'app.navRegistry', items: registryItems },
  { label: 'app.navConfig', items: configItems },
]
const bottomItems = mainItems.slice(0, 4)
const menuOpen = ref(false)

const ICONS = {
  "dashboard": "M3 3h8v8H3zM13 3h8v5h-8zM13 12h8v9h-8zM3 15h8v6H3z",
  "transactions": "M7 4v16M3 8l4-4 4 4M17 20V4M13 16l4 4 4-4",
  "reports": "M4 20V10M10 20V4M16 20v-7M22 20H2",
  "assistant": "M12 3l2 6 6 2-6 2-2 6-2-6-6-2 6-2zM19 17v4M17 19h4",
  "balance": "M12 3v18M5 21h14M4 7h16M4 7l-3 6h6zM20 7l-3 6h6z",
  "duplicates": "M9 9h12v12H9zM5 15H3V3h12v2",
  "documents": "M6 2h9l5 5v15H6zM14 2v6h6M9 13h8M9 17h8",
  "email": "M3 5h18v14H3zM3 6l9 7 9-7",
  "persons": "M9 11a4 4 0 100-8 4 4 0 000 8zM2 21a7 7 0 0114 0M17 4a4 4 0 010 7M18 14a7 7 0 014 7",
  "accounts": "M3 6h18v13H3zM3 10h18M7 15h4",
  "categories": "M3 3h8l10 10-8 8L3 11zM7.5 7.5h.01",
  "projects": "M5 22V3M5 4h13l-3 4 3 4H5",
  "rules": "M4 6h10M18 6h2M4 12h2M10 12h10M4 18h12M20 18h0M16 4v4M8 10v4M18 16v4",
  "setup": "M12 15a3 3 0 100-6 3 3 0 000 6zM12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M19 5l-2 2M7 17l-2 2",
  "guida": "M12 22a10 10 0 100-20 10 10 0 000 20zM9 9a3 3 0 115 2c-1 1-2 1.5-2 3M12 18h.01",
  "more": "M4 6h16M4 12h16M4 18h16"
}
const NavIcon = props => h('svg', { class: 'icon', viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', 'stroke-width': 1.8, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true' }, [h('path', { d: ICONS[props.name] })])
NavIcon.props = ['name']

// Le route /mobile/* sono la PWA installata sul telefono (vedi Persons.vue
// "Genera accesso mobile"): niente sidebar fissa da 220px pensata per
// desktop, solo il contenuto + una tabbar in basso. Chi ha un token mobile
// salvato resta sulla shell mobile anche se per qualche motivo si ritrova su
// una rotta non /mobile/* (vedi guardia in router.js): qui e' una seconda
// barriera, cosi' la sidebar con tutte le pagine del sito non compare mai
// nemmeno per un istante durante un redirect.
const isMobileRoute = computed(() => !!route.meta.mobile || !!getMobileToken())

const month = computed(() => new Date().toLocaleDateString(`${locale.value}-${locale.value.toUpperCase()}`, { month: 'long', year: 'numeric' }))
const currentPerson = ref(null)
const authState = ref('checking')

function changeLocale(l) {
  setLocale(l)
}

onMounted(async () => {
  // Verifica di autorizzazione prima di renderizzare l'app vera e propria:
  // il backend blocca le chiamate /api/* che non arrivano da Ingress HA ne'
  // portano un token mobile valido (vedi enforce_public_gateway_auth in
  // server.py). Senza questo controllo, un accesso negato mostrerebbe
  // comunque tutta la UI (sidebar, pagine) con ogni pannello vuoto/in errore
  // invece di una schermata di blocco chiara.
  try {
    await api.get('api/categories')
    authState.value = 'ok'
  } catch (e) {
    authState.value = e?.response?.status === 401 ? 'denied' : 'ok'
  }
  if (authState.value !== 'ok') return

  const personId = getPersonId()
  if (!personId) return
  try {
    const res = await api.get(`api/persons/${personId}`)
    currentPerson.value = res.data
  } catch {
    // profilo non trovato (es. eliminato): resta senza indicatore, IdentityPicker gestira' la richiesta
  }
})
</script>

<style scoped>
.app-shell { display:flex; height:100vh; height:100dvh; overflow:hidden; background:var(--bg); }
.sidebar { width:248px; flex-shrink:0; background:var(--surface); border-right:1px solid var(--border); display:flex; flex-direction:column; }
.sidebar-logo { display:flex; align-items:center; gap:12px; padding:20px 20px 12px; }
.logo-icon { width:40px; height:40px; border-radius:12px; background:var(--primary); color:#fff; display:grid; place-items:center; flex-shrink:0; }
.logo-name { font-size:16px; font-weight:700; }
.logo-sub { font-size:11px; color:var(--text-3); }
.sidebar-nav { padding:4px 12px; flex:1; overflow-y:auto; }
.nav-label { font-size:11px; font-weight:600; color:var(--text-3); padding:16px 12px 6px; }
.nav-item { display:flex; align-items:center; gap:12px; min-height:40px; padding:8px 12px; border-radius:999px; font-size:14px; font-weight:500; color:var(--text-2); text-decoration:none; }
.nav-item:hover { background:var(--surface-2); color:var(--text); }
.nav-item.router-link-active { background:var(--primary-soft); color:var(--primary); font-weight:700; }
.icon { width:20px; height:20px; flex-shrink:0; }
.sidebar-footer { padding:14px 24px; border-top:1px solid var(--border); font-size:12px; color:var(--text-3); display:flex; flex-direction:column; gap:6px; }
.identity-row strong { color:var(--text); }
.lang-row { display:flex; gap:6px; }
.lang-btn { border:1px solid var(--border); border-radius:999px; color:var(--text-2); font-size:11px; padding:2px 10px; cursor:pointer; }
.lang-btn.active { background:var(--primary); border-color:var(--primary); color:#fff; }
.main-area { flex:1; min-width:0; overflow-y:auto; }
.bottom-bar, .scrim { display:none; }

.mobile-shell { display:flex; flex-direction:column; height:100vh; height:100dvh; overflow:hidden; }
.mobile-main { flex:1; overflow-y:auto; background:var(--bg); }
.mobile-tabbar { display:flex; border-top:1px solid var(--border); background:var(--surface); padding-bottom:env(safe-area-inset-bottom); }
.mobile-tab { flex:1; display:flex; flex-direction:column; align-items:center; gap:2px; padding:8px 0; font-size:11px; color:var(--text-3); text-decoration:none; }
.mobile-tab span { font-size:18px; }
.mobile-tab.router-link-active { color:var(--primary); font-weight:600; }

/* Schermi stretti: barra in basso, menu completo a scomparsa. */
@media (max-width: 700px) {
  .app-shell { flex-direction:column; }
  .main-area { min-height:0; }
  .bottom-bar { display:flex; flex-shrink:0; background:var(--surface); border-top:1px solid var(--border); padding-bottom:env(safe-area-inset-bottom); position:relative; z-index:60; }
  .bottom-item { flex:1; min-width:0; display:flex; flex-direction:column; align-items:center; gap:2px; padding:8px 2px; font-size:11px; color:var(--text-3); text-decoration:none; }
  .bottom-item.router-link-active { color:var(--primary); font-weight:700; }
  .scrim { display:block; position:fixed; inset:0; background:rgb(0 0 0 / .4); z-index:40; }
  .sidebar { display:none; position:fixed; left:0; right:0; bottom:calc(56px + env(safe-area-inset-bottom)); width:auto; max-height:75dvh; z-index:50; border-right:0; border-radius:20px 20px 0 0; }
  .sidebar.open { display:flex; }
  .sidebar-logo { display:none; }
}

.boot-check { height:100vh; }
.denied-page { height:100vh; display:flex; flex-direction:column; align-items:center; justify-content:center; gap:10px; padding:24px; text-align:center; background:var(--bg); }
.denied-icon { font-size:40px; }
.denied-title { font-size:16px; font-weight:600; }
.denied-text { font-size:13px; color:var(--text-2); max-width:360px; line-height:1.5; }
</style>
