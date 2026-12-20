// Gestionnaire d'applications: tailles, données associées, caches, services, actions.
import { get, post } from '../api.js'
import { store } from '../store.js'
import { esc, fmtBytes, fmtNum, fmtDate, timeAgo, icon, rankBadge, levelBadge, catDot, RANKS, debounce, qs, qsa } from '../utils.js'
import { toast, confirmDialog } from '../ui.js'

const COLORS = ['#0a84ff', '#5e5ce6', '#ff9f0a', '#30b0c7', '#ff375f', '#30d158', '#bf5af2', '#ff6482', '#64d2ff', '#ac8e68']
function appColor(name) {
  let h = 0
  for (const ch of String(name || '')) h = (h * 31 + ch.charCodeAt(0)) >>> 0
  return COLORS[h % COLORS.length]
}
function monogram(name) {
  const parts = String(name || '?').trim().split(/\s+/)
  const l = (parts[0] || '?')[0] || '?'
  return l.toUpperCase()
}
const KEEP_KEY = 'stockage.keptApps'
function keptSet() {
  try { return new Set(JSON.parse(localStorage.getItem(KEEP_KEY) || '[]')) } catch (e) { return new Set() }
}
function setKept(bid, on) {
  const s = keptSet()
  if (on) s.add(bid); else s.delete(bid)
  try { localStorage.setItem(KEEP_KEY, JSON.stringify([...s])) } catch (e) { /* ignore */ }
}

let root, ctx, allApps = [], selectedBid = null, unsubs = []
const state = { q: '', filter: 'all', sort: 'total' }
const A = {}

async function load() {
  root.innerHTML = `<div class="grid cols-4">${'<div class="card skeleton" style="height:118px"></div>'.repeat(4)}</div>`
  try {
    const res = await get('/api/apps')
    allApps = res.apps || []
    buildUi()
    renderAll()
    const wanted = ctx.params.get('app')
    if (wanted) selectApp(wanted, true)
  } catch (e) {
    root.innerHTML = `<div class="err-box">Impossible de charger les applications : ${esc(e.message)}</div>`
  }
}

function filteredApps() {
  const now = Date.now() / 1000
  const q = state.q.trim().toLowerCase()
  let list = allApps.filter((a) => {
    if (q && !(a.name.toLowerCase().includes(q) || a.path.toLowerCase().includes(q) || (a.bundle_id || '').toLowerCase().includes(q))) return false
    if (state.filter === 'running') return a.running
    if (state.filter === 'system') return a.is_system
    if (state.filter === 'unused') return !a.is_system && (a.last_used == null || now - a.last_used > 90 * 86400)
    if (state.filter === 'kept') return keptSet().has(a.bundle_id)
    return true
  })
  const key = {
    total: (a, b) => b.total - a.total,
    size: (a, b) => b.psize - a.psize,
    data: (a, b) => b.related_total - a.related_total,
    name: (a, b) => a.name.localeCompare(b.name, 'fr'),
    last_used: (a, b) => (b.last_used || 0) - (a.last_used || 0),
  }[state.sort] || ((a, b) => b.total - a.total)
  return list.sort(key)
}

function statsLine() {
  const total = allApps.reduce((s, a) => s + a.total, 0)
  const running = allApps.filter((a) => a.running).length
  const unused = allApps.filter((a) => !a.is_system && (a.last_used == null || Date.now() / 1000 - a.last_used > 90 * 86400)).length
  return `<span class="chip">${fmtNum(allApps.length)} applications</span>
    <span class="chip blue">${fmtBytes(total)} au total (app + données)</span>
    <span class="chip green">${running} en cours d’exécution</span>
    <span class="chip orange">${unused} non utilisées depuis 90 j ou jamais</span>`
}

function cardHtml(a) {
  const kept = keptSet().has(a.bundle_id)
  const lu = a.last_used ? `Utilisée ${timeAgo(a.last_used)}` : 'Dernière utilisation inconnue'
  return `<div class="card app-card ${selectedBid === a.bundle_id ? 'active' : ''}" data-app="${esc(a.bundle_id)}">
    <div class="app-top">
      <div class="app-ico" style="background:linear-gradient(145deg, ${appColor(a.name)}, ${appColor(a.name + 'x')})">${esc(monogram(a.name))}</div>
      <div style="min-width:0;flex:1">
        <div class="app-name">${esc(a.name)}</div>
        <div class="app-ver">${esc(a.version || 'version inconnue')}${a.is_system ? ' · application système' : ''}</div>
      </div>
      <div style="text-align:right">
        <div class="num" style="font-weight:700;font-size:15px;letter-spacing:-.02em">${fmtBytes(a.total)}</div>
        <div class="muted" style="font-size:10.5px">total</div>
      </div>
    </div>
    <div class="app-metrics">
      <div class="app-metric"><div class="l">Application</div><div class="v">${fmtBytes(a.psize)}</div></div>
      <div class="app-metric"><div class="l">Caches</div><div class="v">${fmtBytes(a.caches_total)}</div></div>
      <div class="app-metric"><div class="l">Données</div><div class="v">${fmtBytes(a.data_total)}</div></div>
    </div>
    <div class="app-foot">
      ${a.running ? `<span class="chip green">● En cours</span>` : `<span class="chip gray">Fermée</span>`}
      <span class="chip ${a.last_used && Date.now() / 1000 - a.last_used < 30 * 86400 ? 'blue' : 'gray'}">${esc(lu)}</span>
      ${a.services && a.services.length ? `<span class="chip purple">${a.services.length} service${a.services.length > 1 ? 's' : ''}</span>` : ''}
      ${kept ? `<span class="chip green">${icon('check', 11)} À conserver</span>` : ''}
    </div>
  </div>`
}

function gridHtml() {
  const apps = filteredApps()
  if (!apps.length) return `<div class="empty-state"><div class="e-ico">${icon('apps', 26)}</div><h3>Aucune application</h3><p>Modifiez la recherche ou le filtre.</p></div>`
  return `<div class="apps-grid">${apps.map(cardHtml).join('')}</div>`
}

function relRow(it, bid) {
  const inB = store.isInBasket(it.node_id)
  const locked = it.protect === 1
  const isService = it.kind === 'service'
  const ckCls = inB ? 'checked' + (locked ? ' locked' : '') : (it.protect === 2 ? 'disabled' : locked ? 'locked' : '')
  return `<div class="rel-item">
    <button class="ck ${ckCls}" data-rel="${it.node_id}" title="${inB ? 'Dans le panier — cliquer pour retirer' : locked ? 'Verrouillé : déverrouillage explicite requis' : 'Ajouter au panier'}" ${it.protect === 2 ? 'disabled' : ''}></button>
    <div class="r-main">
      <div class="row" style="gap:6px;flex-wrap:wrap"><b style="font-size:12.5px">${esc(it.name)}</b>${levelBadge(it.rank)}<span class="chip gray">${esc(it.label || it.rule)}</span>${isService ? '<span class="chip purple">Service d’arrière-plan</span>' : ''}</div>
      <div class="r-path" title="${esc(it.path)}">${esc(it.path)}</div>
      ${it.summary ? `<div class="muted" style="font-size:11px;margin-top:2px">${esc(it.summary)}</div>` : ''}
    </div>
    <div class="row" style="gap:5px">
      <span class="num" style="font-weight:650;font-size:12.5px;white-space:nowrap">${fmtBytes(it.psize)}</span>
      <button class="btn sm ghost icon-only" data-reveal-node="${it.node_id}" title="Ouvrir l’emplacement">${icon('external', 14)}</button>
    </div>
  </div>`
}

function drawerHtml(a) {
  const kept = keptSet().has(a.bundle_id)
  const procs = (a.running_pids || '').split(',').filter(Boolean)
  const services = a.services || []
  const caches = a.caches || []
  const data = a.data || []
  const system = a.is_system
  const nInBasket = [...caches, ...data].filter((x) => store.isInBasket(x.node_id)).length + (store.isInBasket(a.node_id) ? 1 : 0)
  return `<div class="card card-pad app-drawer fade-in" id="app-drawer">
    <div class="drawer-head">
      <div class="app-ico" style="width:52px;height:52px;font-size:20px;border-radius:14px;background:linear-gradient(145deg, ${appColor(a.name)}, ${appColor(a.name + 'x')})">${esc(monogram(a.name))}</div>
      <div style="min-width:0;flex:1">
        <div class="row wrap" style="gap:7px">
          <h2 style="font-size:18px">${esc(a.name)}</h2>
          <span class="chip gray">${esc(a.version || 'version inconnue')}</span>
          ${a.running ? `<span class="chip green">● En cours d’exécution</span>` : `<span class="chip gray">Fermée</span>`}
          ${system ? `<span class="chip purple">${icon('shield', 11)} Système — protégée</span>` : ''}
          ${kept ? `<span class="chip green">${icon('check', 11)} À conserver</span>` : ''}
        </div>
        <div class="mono muted" style="margin-top:3px;word-break:break-all">${esc(a.path)}</div>
      </div>
      <button class="btn sm ghost icon-only" id="app-close" title="Fermer">${icon('x', 15)}</button>
    </div>
    <div class="grid cols-4" style="margin-top:16px;gap:10px">
      <div class="hstat"><div class="l">Taille de l’application</div><div class="v num">${fmtBytes(a.psize)}</div><div class="s">${fmtNum(a.files)} fichiers · ${fmtNum(a.related.length)} élément(s) associé(s)</div></div>
      <div class="hstat"><div class="l">Caches associés</div><div class="v num">${fmtBytes(a.caches_total)}</div><div class="s">régénérables au prochain lancement</div></div>
      <div class="hstat"><div class="l">Données associées</div><div class="v num">${fmtBytes(a.data_total)}</div><div class="s">préférences, conteneurs, stockage…</div></div>
      <div class="hstat"><div class="l">Dernière utilisation réelle</div><div class="v num" style="font-size:15px">${a.last_used ? fmtDate(a.last_used).split(' ')[0] : 'Non disponible'}</div>          <div class="s">${a.last_used ? timeAgo(a.last_used) + ' · date système' : 'le système ne fournit pas cette date'}</div></div>
    </div>
    <div class="grid cols-3" style="margin-top:10px;gap:10px">
      <div class="info-box">${icon('cpu', 16)}<div><b>Processus & dépendances</b><br>${a.running ? `Application en cours d’exécution${procs.length ? ' (PID ' + esc(procs.slice(0, 6).join(', ')) + ')' : ''}. Le panier bloquera sa suppression tant qu’elle n’est pas fermée.` : 'Aucun processus actif détecté. Application autonome ; aucune dépendance externe identifiée.'}</div></div>
      <div class="info-box">${icon('clock', 16)}<div><b>Services et démarrage</b><br>${services.length ? services.map((s) => esc(s.label || (s.path || '').split('/').pop()) + (s.loaded ? ' (actif)' : '')).join(', ') : 'Aucun programme de démarrage associé détecté.'}</div></div>
      <div class="info-box">${icon('info', 16)}<div><b>Usage & résidus</b><br>${a.last_used == null ? 'Jamais utilisée ou date d’utilisation non fournie par le système. ' : ''}${a.related.length ? `${a.related.length} élément(s) résiduels ou données retrouvés par correspondance du nom ou de l’identifiant.` : 'Aucun cache ou résidu associé identifié.'}</div></div>
    </div>
    <div class="drawer-actions">
      <button class="btn ${kept ? 'tinted' : 'primary'}" id="act-keep">${icon(kept ? 'check' : 'shield', 14)} ${kept ? 'À conserver (annuler le repère)' : 'Conserver l’application'}</button>
      <button class="btn" id="act-caches" ${caches.length && a.caches_total > 0 ? '' : 'disabled'} title="${caches.length && a.caches_total > 0 ? 'Ajouter tous les caches au panier' : (caches.length ? 'Caches identifiés mais vides (0 o) : rien à nettoyer' : 'Aucun cache identifié')}">${icon('broom', 14)} Nettoyer uniquement les caches${a.caches_total > 0 ? ' · ' + fmtBytes(a.caches_total) : ''}</button>
      <button class="btn" id="act-data" ${data.length && !system ? '' : 'disabled'}>${icon('folder', 14)} Supprimer certaines données associées${data.length ? ' · ' + fmtBytes(a.data_total) : ''}</button>
      ${a.can_native_uninstall
        ? `<button class="btn danger" id="act-uninstall" title="Lancer le désinstalleur officiel de l’application">${icon('trash', 14)} Désinstaller (désinstalleur natif)</button>`
        : `<button class="btn danger" id="act-uninstall" ${system || !a.node_id ? 'disabled' : ''} title="${system ? 'Application système protégée' : 'Ajouter l’application seule au panier'}">${icon('trash', 14)} Désinstaller l’application</button>
      <button class="btn danger" id="act-complete" ${system || !a.node_id ? 'disabled' : ''} title="${system ? 'Application système protégée' : 'Ajouter l’application et tous ses résidus identifiés'}">${icon('trash', 14)} Désinstallation complète${a.related_total ? ' · ' + fmtBytes(a.total) : ''}</button>`}
      <span class="spacer"></span>
      <button class="btn ghost" data-reveal-path="${esc(a.path)}">${icon('external', 14)} Ouvrir l’emplacement</button>
    </div>
    ${nInBasket ? `<div class="info-box" style="margin-top:10px">${icon('basket', 15)}<div><b>${nInBasket} élément(s) de cette application sont dans le panier.</b> Vérifiez la simulation et confirmez le nettoyage depuis le panier.</div></div>` : ''}
    <div class="divider"></div>
    <h4 style="font-size:12px;text-transform:uppercase;letter-spacing:.06em;color:var(--ink-4);margin-bottom:6px">Caches associés (${caches.length})</h4>
    ${caches.length ? caches.map((it) => relRow(it, a.bundle_id)).join('') : '<div class="muted" style="font-size:12px;padding:4px 0 8px">Aucun cache associé identifié.</div>'}
    <h4 style="font-size:12px;text-transform:uppercase;letter-spacing:.06em;color:var(--ink-4);margin:14px 0 6px">Données associées (${data.filter((x) => x.kind !== 'service').length})</h4>
    ${data.filter((x) => x.kind !== 'service').length ? data.filter((x) => x.kind !== 'service').map((it) => relRow(it, a.bundle_id)).join('') : '<div class="muted" style="font-size:12px;padding:4px 0 8px">Aucune donnée associée identifiée.</div>'}
    ${data.filter((x) => x.kind === 'service').length ? `<h4 style="font-size:12px;text-transform:uppercase;letter-spacing:.06em;color:var(--ink-4);margin:14px 0 6px">Services d’arrière-plan (${data.filter((x) => x.kind === 'service').length})</h4>${data.filter((x) => x.kind === 'service').map((it) => relRow(it, a.bundle_id)).join('')}` : ''}
  </div>`
}

function selectedApp() {
  return allApps.find((a) => a.bundle_id === selectedBid) || null
}

function renderDrawer() {
  const host = qs('#app-drawer-host', root)
  if (!host) return
  const a = selectedApp()
  if (!a) { host.innerHTML = ''; return }
  host.innerHTML = drawerHtml(a)
  wireDrawer(a)
}

function renderGrid() {
  const g = qs('#apps-grid-host', root)
  if (g) g.innerHTML = gridHtml()
  const s = qs('#apps-stats', root)
  if (s) s.innerHTML = statsLine()
}

function renderAll() {
  renderDrawer()
  renderGrid()
}

function selectApp(bid, scroll = false) {
  selectedBid = selectedBid === bid ? null : bid
  if (scroll) selectedBid = bid
  renderAll()
  if (selectedBid && scroll) qs('#app-drawer')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

async function toggleRel(it) {
  if (it.protect === 2) { toast('Élément protégé : ne peut pas être supprimé.', 'error'); return }
  if (store.isInBasket(it.node_id)) {
    try { await store.removeBasket({ node_ids: [it.node_id] }) } catch (e) { toast(e.message, 'error') }
    return
  }
      if (it.protect === 1) {
    const ok = await confirmDialog({
      title: `Déverrouiller « ${it.name} » ?`,
      html: `Cet élément est classé <b>${esc((RANKS[it.rank] || {}).long || 'à conserver')}</b> (${esc(it.label || it.rule)}).<br>${esc(it.summary || '')}<br><br>Il sera ajouté au panier avec un avertissement de risque.`,
      confirmLabel: 'Déverrouiller et ajouter',
      danger: true,
    })
    if (!ok) return
    try { await store.addNodes([it.node_id], { unlock: true }) } catch (e) { toast(e.message, 'error') }
    return
  }
  try { await store.addNodes([it.node_id]) } catch (e) { toast(e.message, 'error') }
}

function wireDrawer(a) {
  const d = qs('#app-drawer', root)
  if (!d) return
  qs('#app-close', d).onclick = () => { selectedBid = null; renderAll() }
  d.querySelectorAll('[data-rel]').forEach((b) => b.addEventListener('click', (e) => {
    e.stopPropagation()
    const it = [...(a.caches || []), ...(a.data || [])].find((x) => x.node_id === Number(b.dataset.rel))
    if (it) toggleRel(it)
  }))

  qs('#act-keep', d).onclick = () => {
    const on = !keptSet().has(a.bundle_id)
    setKept(a.bundle_id, on)
    toast(on ? `« ${a.name} » marquée à conserver : elle reste installée.` : `Repère « à conserver » retiré pour « ${a.name} ».`, 'success')
    renderAll()
  }

  qs('#act-caches', d).onclick = async () => {
    const ids = (a.caches || []).map((c) => c.node_id)
    if (!ids.length || !(a.caches_total > 0)) return
    try {
      await store.addNodes(ids)
      toast(`Caches de « ${a.name} » ajoutés au panier.`, 'success')
    } catch (e) { toast(e.message, 'error') }
  }

  qs('#act-data', d).onclick = async () => {
    const items = (a.data || []).filter((x) => x.kind !== 'service')
    if (!items.length) return
    const locked = items.filter((x) => x.protect === 1)
    const ok = await confirmDialog({
      title: `Ajouter les données de « ${a.name} » au panier ?`,
      html: `Les ${items.length} élément(s) de données associés (${fmtBytes(a.data_total)}) seront ajoutés au panier — préférences, conteneurs et stockage local.<br><br>
        ${a.running ? '<b>L’application est en cours d’exécution</b> : certains éléments pourraient être bloqués par sécurité.<br><br>' : ''}
        ${locked.length ? `<b>${locked.length} élément(s) sont verrouillés (rang D)</b> et seront déverrouillés explicitement dans le panier.<br><br>` : ''}
        Rien n’est supprimé avant la confirmation finale par maintien.`,
      confirmLabel: 'Ajouter au panier',
      danger: true,
    })
    if (!ok) return
    try { await store.addNodes(items.map((x) => x.node_id), { unlock: true }) } catch (e) { toast(e.message, 'error') }
  }

  qs('#act-uninstall', d).onclick = async () => {
    if (a.can_native_uninstall) {
      const ok = await confirmDialog({
        title: `Désinstaller « ${a.name} » ?`,
        html: `Le <b>désinstalleur officiel</b> enregistré par Windows pour cette application va être lancé. Suivez ses fenêtres jusqu’à la fin.<br><br>L’application est fermée si nécessaire. Relancez une analyse ensuite pour actualiser la liste.`,
        confirmLabel: 'Lancer le désinstalleur',
        danger: true,
      })
      if (!ok) return
      toast('Désinstalleur natif lancé…')
      try {
        const res = await post('/api/apps/uninstall', { bundle_id: a.bundle_id })
        toast(res.message || 'Désinstallation terminée.', res.ok ? 'success' : 'error')
        load()
      } catch (e) { toast(e.message, 'error') }
      return
    }
    const ok = await confirmDialog({
      title: `Désinstaller « ${a.name} » ?`,
      html: `L’application seule (${fmtBytes(a.psize)}) sera ajoutée au panier. Ses caches et données associées (${fmtBytes(a.related_total)}) sont conservés.<br><br>
        ${a.running ? '<b>Attention : l’application est en cours d’exécution.</b> Le panier bloquera sa suppression tant qu’elle n’est pas fermée.<br><br>' : ''}
        Rien n’est supprimé avant la confirmation finale par maintien.`,
      confirmLabel: 'Ajouter au panier',
      danger: true,
    })
    if (!ok) return
    try { await store.addNodes([a.node_id]) } catch (e) { toast(e.message, 'error') }
  }

  qs('#act-complete', d).onclick = async () => {
    const rel = a.related || []
    const locked = rel.filter((x) => x.protect === 1)
    const ok = await confirmDialog({
      title: `Désinstallation complète de « ${a.name} » ?`,
      html: `L’application (${fmtBytes(a.psize)}) et <b>${rel.length} élément(s) associé(s)</b> (${fmtBytes(a.related_total)}) — caches, préférences, conteneurs, services — seront ajoutés au panier, soit <b>${fmtBytes(a.total)}</b> au total.<br><br>
        ${locked.length ? `<b>${locked.length} élément(s) de données sont verrouillés (rang D)</b> et seront déverrouillés explicitement dans le panier.<br><br>` : ''}
        ${a.running ? '<b>L’application est en cours d’exécution</b> : fermez-la pour permettre la suppression.<br><br>' : ''}
        Vous pourrez retirer chaque élément dans le panier. Rien n’est supprimé avant la confirmation finale par maintien.`,
      confirmLabel: 'Tout ajouter au panier',
      danger: true,
    })
    if (!ok) return
    const ids = [a.node_id, ...rel.map((x) => x.node_id)].filter(Boolean)
    try { await store.addNodes(ids, { unlock: true }) } catch (e) { toast(e.message, 'error') }
  }
}

function buildUi() {
  root.innerHTML = `
    <div class="stack fade-in">
      <div class="toolbar-row">
        <div class="search-box" style="max-width:420px">${icon('search', 16)}<input id="apps-q" type="search" autocomplete="off" placeholder="Rechercher une application…"></div>
        <div class="seg" id="apps-filter">
          <button data-f="all" class="active">Toutes</button>
          <button data-f="running">En cours</button>
          <button data-f="unused">Non utilisées</button>
          <button data-f="kept">À conserver</button>
          <button data-f="system">Système</button>
        </div>
        <select class="select" id="apps-sort" title="Tri">
          <option value="total">Trier : taille totale</option>
          <option value="size">Trier : taille de l’app</option>
          <option value="data">Trier : données associées</option>
          <option value="last_used">Trier : dernière utilisation</option>
          <option value="name">Trier : nom</option>
        </select>
        <span class="spacer"></span>
        <div class="row wrap" id="apps-stats" style="gap:6px;font-size:11px"></div>
      </div>
      <div class="info-box">${icon('shield', 16)}<div>
        <b>Rien n’est désinstallé directement.</b> Chaque action (conserver, caches, données, désinstallation, désinstallation complète) prépare le panier. Vous vérifiez la simulation, puis confirmez par maintien du bouton. Les applications système sont protégées ; une application en cours d’exécution est bloquée par sécurité.
      </div></div>
      <div id="app-drawer-host"></div>
      <div id="apps-grid-host"></div>
    </div>`
  A.q = qs('#apps-q', root)
  A.q.addEventListener('input', debounce(() => { state.q = A.q.value; renderGrid() }, 120))
  qs('#apps-filter', root).addEventListener('click', (e) => {
    const b = e.target.closest('[data-f]')
    if (!b) return
    state.filter = b.dataset.f
    qsa('button', qs('#apps-filter', root)).forEach((x) => x.classList.toggle('active', x === b))
    renderGrid()
  })
  const sel = qs('#apps-sort', root)
  sel.value = state.sort
  sel.addEventListener('change', () => { state.sort = sel.value; renderGrid() })
  qs('#apps-grid-host', root).addEventListener('click', (e) => {
    const card = e.target.closest('[data-app]')
    if (card) { selectApp(card.dataset.app); qs('#app-drawer')?.scrollIntoView({ behavior: 'smooth', block: 'start' }) }
  })
}

export function render(root_, ctx_) {
  root = root_
  ctx = ctx_
  selectedBid = null
  Object.assign(state, { q: '', filter: 'all', sort: 'total' })
  unsubs = []
  unsubs.push(store.on('basket', () => {
    if (!qs('#apps-grid-host', root)) return
    const a = selectedApp()
    if (a && qs('#app-drawer', root)) renderDrawer()
    else renderGrid()
  }))
  if (!store.status || store.status.scan.state !== 'done') {
    root.innerHTML = `<div class="card empty-state"><div class="e-ico">${icon('apps', 26)}</div><h3>Analyse du stockage requise</h3><p>Le gestionnaire d’applications utilise l’index du stockage. Terminez d’abord l’analyse depuis le tableau de bord.</p><button class="btn primary" id="go-dash">Aller au tableau de bord</button></div>`
    qs('#go-dash', root).onclick = () => ctx.navigate('#/dashboard')
    return { destroy() {} }
  }
  load()
  return { destroy() { for (const u of unsubs) u() } }
}
