import './style.css'
import { initSession, post, get } from './api.js'
import { store } from './store.js'
import { icon, esc, fmtBytes, fmtNum, fmtDate } from './utils.js'
import { toast, openModal, closeModal } from './ui.js'
import * as dashboard from './views/dashboard.js'
import * as explorer from './views/explorer.js'
import * as apps from './views/apps.js'
import * as duplicates from './views/duplicates.js'
import * as basket from './views/basket.js'
import * as journal from './views/journal.js'

const ROUTES = {
  dashboard: { title: 'Tableau de bord', sub: "Vue d'ensemble du stockage et recommandations", icon: 'dashboard', view: dashboard },
  explorer: { title: 'Explorateur de stockage', sub: 'Parcourez, recherchez et sélectionnez fichiers et dossiers', icon: 'tree', view: explorer },
  apps: { title: 'Applications', sub: 'Tailles, données associées, caches et désinstallation', icon: 'apps', view: apps },
  duplicates: { title: 'Doublons', sub: 'Fichiers identiques par contenu (empreinte SHA-256)', icon: 'copy', view: duplicates },
  basket: { title: 'Panier de nettoyage', sub: 'Simulation, vérifications et confirmation par maintien', icon: 'basket', view: basket },
  journal: { title: 'Journal', sub: 'Opérations, corbeille et restauration', icon: 'journal', view: journal },
}

const NAV = [
  ['Vue d’ensemble', [['dashboard', 'Tableau de bord', 'dashboard']]],
  ['Explorer', [['explorer', 'Explorateur', 'tree']]],
  ['Gérer', [['apps', 'Applications', 'apps'], ['duplicates', 'Doublons', 'copy']]],
  ['Nettoyer', [['basket', 'Panier', 'basket'], ['journal', 'Journal', 'journal']]],
]

let current = null
let lastBasketCount = -1
let lastScanState = null
let unsubs = []

function parseHash() {
  const h = (location.hash || '#/dashboard').replace(/^#\/?/, '')
  const [path, qs] = h.split('?')
  const route = ROUTES[path] ? path : 'dashboard'
  return { route, params: new URLSearchParams(qs || '') }
}

function navigate(hash) {
  if (location.hash === hash) handleRoute()
  else location.hash = hash
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch (e) { /* fallback below */ }
  try {
    const ta = document.createElement('textarea')
    ta.value = text
    ta.setAttribute('readonly', '')
    ta.style.position = 'fixed'
    ta.style.opacity = '0'
    document.body.appendChild(ta)
    ta.select()
    const ok = document.execCommand('copy')
    ta.remove()
    return ok
  } catch (e) {
    return false
  }
}

function updateFooter(box, res, retry) {
  const cur = esc(res.current)
  const latest = esc(res.latest)
  const published = res.published_at && !isNaN(Date.parse(res.published_at))
    ? ` · publiée le ${esc(fmtDate(Date.parse(res.published_at) / 1000, false))}`
    : ''
  const privacy = `La vérification contacte GitHub uniquement quand vous cliquez sur ce bouton. Rien d’autre n’est envoyé.`
  if (!res.has_update) {
    box.innerHTML = `
      <div class="eyebrow">Mises à jour</div>
      <div class="upd-ok">
        <span class="upd-badge">${icon('check', 20)}</span>
        <div><h3>Stockage est à jour</h3>
          <p>Version ${cur} · dernière version publiée : ${latest}${published}.</p></div>
      </div>
      <p class="upd-note">${esc(privacy)}</p>
      <div class="m-actions" style="justify-content:space-between;flex-wrap:wrap;gap:8px">
        <button class="btn" data-upd-retry>${icon('refresh', 13)} Vérifier à nouveau</button>
        <button class="btn primary" data-close-modal>Fermer</button>
      </div>`
  } else {
    const mac = res.platform === 'macos'
    const cmd = res.install_command || ''
    box.innerHTML = `
      <div class="eyebrow">Mises à jour</div>
      <h3>La version ${latest} est disponible</h3>
      <p style="margin-top:5px">Vous utilisez la version ${cur}${published}.</p>
      ${mac && cmd ? `
        <p style="margin-top:12px;font-size:12.5px">Pour mettre à jour, collez cette commande dans Terminal puis appuyez sur Entrée :</p>
        <div class="upd-cmd"><code id="upd-cmd-text">${esc(cmd)}</code></div>
        <div class="row" style="margin-top:8px;gap:7px;flex-wrap:wrap">
          <button class="btn primary" id="upd-copy">${icon('copy', 14)} Copier la commande</button>
        </div>` : `
        <p style="margin-top:12px;font-size:12.5px">Fermez Stockage, puis lancez le nouvel installateur : il remplace la version précédente sans toucher à vos données.</p>`}
      ${res.notes ? `<details class="upd-notes"><summary>Notes de version</summary><pre>${esc(res.notes)}</pre></details>` : ''}
      <p class="upd-note">${esc(privacy)}</p>
      <div class="m-actions" style="justify-content:space-between;flex-wrap:wrap;gap:8px">
        <span class="row" style="gap:7px;flex-wrap:wrap">
          ${res.download_url ? `<a class="btn" href="${esc(res.download_url)}" target="_blank" rel="noopener">${icon('download', 14)} ${mac ? 'Télécharger le DMG' : 'Télécharger l’installateur'}</a>` : ''}
          <a class="btn ghost" href="${esc(res.url)}" target="_blank" rel="noopener">${icon('external', 13)} Page de la version</a>
        </span>
        <span class="row" style="gap:7px">
          <button class="btn" data-upd-retry>${icon('refresh', 13)} Vérifier</button>
          <button class="btn primary" data-close-modal>Fermer</button>
        </span>
      </div>`
    const doCopy = async () => {
      const ok = await copyText(cmd)
      toast(ok ? 'Commande copiée. Collez-la dans Terminal pour mettre à jour.' : 'Copie impossible : sélectionnez la commande à la main.', ok ? 'success' : 'error')
    }
    box.querySelector('#upd-copy')?.addEventListener('click', doCopy)
    box.querySelector('#upd-cmd-text')?.addEventListener('click', () => {
      const sel = window.getSelection()
      const range = document.createRange()
      range.selectNodeContents(box.querySelector('#upd-cmd-text'))
      sel.removeAllRanges()
      sel.addRange(range)
    })
  }
  box.querySelectorAll('[data-close-modal]').forEach((b) => { b.onclick = closeModal })
  box.querySelectorAll('[data-upd-retry]').forEach((b) => { b.onclick = retry })
}

function openUpdateModal() {
  openModal(`<div id="upd-box" class="upd"></div>`, {
    label: 'Mises à jour de Stockage',
    onMount(modal) {
      const box = modal.querySelector('#upd-box')
      const load = async () => {
        box.innerHTML = `<div class="upd-loading"><span class="spinner"></span><div><b>Vérification des mises à jour…</b><p class="muted">Consultation de la dernière version publiée sur GitHub.</p></div></div>`
        try {
          const res = await get('/api/update?force=1')
          updateFooter(box, res, load)
        } catch (e) {
          box.innerHTML = `
            <div class="eyebrow">Mises à jour</div>
            <h3>Vérification impossible</h3>
            <div class="err-box" style="margin-top:10px">${esc(e.message)}</div>
            <p class="upd-note">Cette vérification a besoin d’Internet. Le reste de Stockage continue de fonctionner hors ligne.</p>
            <div class="m-actions" style="justify-content:space-between;flex-wrap:wrap;gap:8px">
              <button class="btn" data-upd-retry>${icon('refresh', 13)} Réessayer</button>
              <button class="btn primary" data-close-modal>Fermer</button>
            </div>`
          box.querySelectorAll('[data-close-modal]').forEach((b) => { b.onclick = closeModal })
          box.querySelectorAll('[data-upd-retry]').forEach((b) => { b.onclick = load })
        }
      }
      load()
    },
  })
}

function buildShell() {
  const app = document.getElementById('app')
  app.innerHTML = `
    <a class="skip-link" href="#view-root">Aller au contenu</a>
    <div class="shell">
      <aside class="sidebar" aria-label="Navigation principale">
        <div class="brand">
          <div class="brand-mark">${icon('drive', 18)}</div>
          <div><div class="brand-name">Stockage</div><div class="brand-sub">Audit local · hors ligne</div></div>
        </div>
        <nav class="nav" id="nav">
          ${NAV.map(([label, items]) => `
            <div class="nav-label">${esc(label)}</div>
            ${items.map(([route, text, ic]) => `
              <a class="nav-item" href="#/${route}" data-route="${route}">
                ${icon(ic, 17)}<span>${esc(text)}</span>
                ${route === 'basket' ? '<span class="nav-count hidden" id="nav-basket-count">0</span>' : ''}
                ${route === 'duplicates' ? '<span class="nav-count soft hidden" id="nav-dup-count">0</span>' : ''}
              </a>`).join('')}`).join('')}
        </nav>
        <div class="side-bottom">
          <div class="storage-mini">
            <div class="row"><span>Espace libre</span><span id="sm-pct" class="num">—</span></div>
            <div class="big num" id="sm-free">—</div>
            <div class="meter ticks" id="sm-meter" role="img" aria-label="Espace utilisé sur le disque" style="display:none"><span style="width:0%"></span></div>
            <div class="row sm-foot"><span id="sm-used"></span><span id="sm-total"></span></div>
          </div>
          <div class="scan-pill" id="scan-pill"><span class="dot"></span><span>Préparation…</span></div>
          <button class="btn sm ghost block hidden" id="quit-app" style="margin-top:6px" title="Arrêter le serveur local et fermer l’application">Quitter l’application</button>
          <div class="side-meta">
            <span id="side-version">Stockage</span>
            <button class="link-btn" id="update-btn">Vérifier les mises à jour</button>
          </div>
        </div>
      </aside>
      <div class="main">
        <div id="scan-banner"></div>
        <header class="topbar">
          <div class="topbar-title"><h1 id="page-title"></h1><div class="sub" id="page-sub"></div></div>
          <div class="topbar-actions" id="topbar-actions"></div>
        </header>
        <main class="content" id="main-content"><div class="content-inner" id="view-root" tabindex="-1"></div></main>
      </div>
    </div>`

  // Skip link: move focus to the view without changing the route hash.
  document.querySelector('.skip-link')?.addEventListener('click', (e) => {
    e.preventDefault()
    const target = document.getElementById('view-root')
    if (window.location.hash.length > 1) history.replaceState(null, '', window.location.pathname + window.location.search)
    if (target) target.focus()
  })

  document.getElementById('nav').addEventListener('click', (e) => {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button === 1) return
    const a = e.target.closest('[data-route]')
    if (!a) return
    // Let the browser update the hash; hashchange handles the view.
    closeModal()
  })

  document.getElementById('quit-app')?.addEventListener('click', async (e) => {
    e.preventDefault()
    try { await post('/api/shutdown', {}) } catch (err) { /* ignore */ }
    try { window.close() } catch (err) { /* ignore */ }
  })

  document.getElementById('update-btn')?.addEventListener('click', openUpdateModal)

  // Global delegation: reveal / open node from any view
  document.addEventListener('click', async (e) => {
    const rev = e.target.closest('[data-reveal-node]')
    if (rev) {
      e.stopPropagation()
      try {
        await post('/api/reveal', { node_id: Number(rev.dataset.revealNode) })
      } catch (err) { toast(err.message, 'error') }
      return
    }
    const revp = e.target.closest('[data-reveal-path]')
    if (revp) {
      e.stopPropagation()
      try {
        await post('/api/reveal', { path: revp.dataset.revealPath })
      } catch (err) { toast(err.message, 'error') }
    }
  })

  // Cmd/Ctrl+K: jump to the global search of the explorer.
  document.addEventListener('keydown', (e) => {
    if ((e.metaKey || e.ctrlKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === 'k') {
      e.preventDefault()
      closeModal()
      navigate('#/explorer')
      setTimeout(() => {
        const q = document.getElementById('ex-q')
        if (q) { q.focus(); q.select() }
      }, 140)
    }
  })
}

function setTitle(title, sub) {
  document.getElementById('page-title').textContent = title
  document.getElementById('page-sub').textContent = sub || ''
}

function updateNav(route) {
  for (const a of document.querySelectorAll('.nav-item')) {
    const on = a.dataset.route === route
    a.classList.toggle('active', on)
    if (on) a.setAttribute('aria-current', 'page')
    else a.removeAttribute('aria-current')
  }
}

function updateSidebar() {
  const st = store.status
  if (!st) return
  const d = store.dashboard
  if (d && d.volumes && d.volumes.total) {
    const v = d.volumes
    const freePct = Math.max(0, Math.min(100, (v.free / v.total) * 100))
    const usedPct = 100 - freePct
    document.getElementById('sm-free').textContent = fmtBytes(v.free)
    document.getElementById('sm-pct').textContent = Math.round(freePct) + ' % libres'
    const meter = document.getElementById('sm-meter')
    meter.style.display = ''
    meter.querySelector('span').style.width = usedPct.toFixed(1) + '%'
    meter.classList.toggle('warn', usedPct >= 80 && usedPct < 90)
    meter.classList.toggle('danger', usedPct >= 90)
    meter.setAttribute('aria-label', `Espace utilisé : ${Math.round(usedPct)} %`)
    document.getElementById('sm-used').textContent = fmtBytes(v.used) + ' utilisés'
    document.getElementById('sm-total').textContent = 'sur ' + fmtBytes(v.total)
  } else {
    document.getElementById('sm-free').textContent = '—'
    document.getElementById('sm-pct').textContent = '—'
    document.getElementById('sm-meter').style.display = 'none'
    document.getElementById('sm-used').textContent = ''
    document.getElementById('sm-total').textContent = ''
  }
  const pill = document.getElementById('scan-pill')
  const sc = st.scan || {}
  const map = {
    running: ['blue', sc.phase === 'enrich' || sc.phase === 'index' ? 'Finalisation de l’index…' : 'Analyse en cours…'],
    paused: ['orange', 'Analyse en pause'],
    interrupted: ['orange', 'Analyse interrompue'],
    error: ['red', 'Analyse en erreur'],
    done: ['green', `Index prêt · ${fmtNum(st.node_count || 0)} entrées`],
    none: ['', 'Aucun index'],
  }
  const [dot, text] = map[sc.state] || ['', 'Prêt']
  pill.innerHTML = `<span class="dot ${dot}"></span><span>${esc(text)}</span>`

  const quit = document.getElementById('quit-app')
  if (quit) quit.classList.toggle('hidden', !(st.platform && st.packaged))

  const sv = document.getElementById('side-version')
  if (sv && st.app_version) sv.textContent = 'Version ' + st.app_version

  const bc = document.getElementById('nav-basket-count')
  const cnt = st.basket_count || 0
  bc.textContent = cnt
  bc.classList.toggle('hidden', cnt === 0)
  const dc = document.getElementById('nav-dup-count')
  const dcnt = (st.duplicates && st.duplicates.groups) || 0
  dc.textContent = dcnt
  dc.classList.toggle('hidden', !dcnt)
}

function renderScanBanner() {
  const host = document.getElementById('scan-banner')
  const st = store.status
  if (!st) return
  const sc = st.scan || {}
  if (sc.state !== 'running' && sc.state !== 'paused' && sc.state !== 'interrupted') {
    host.innerHTML = ''
    return
  }
  const pctv = sc.units_total ? Math.min(100, (sc.units_done / sc.units_total) * 100) : 0
  const label = sc.state === 'running'
    ? (['discovery', 'applications'].includes(sc.phase) ? 'Découverte des volumes et applications…' : sc.phase === 'enrich' ? 'Enrichissement (projets, applications, actions)…' : sc.phase === 'index' ? 'Indexation finale…' : 'Analyse en cours')
    : (sc.state === 'paused' ? 'Analyse en pause' : 'Analyse interrompue')
  host.innerHTML = `
    <div class="scan-banner">
      <span class="sb-ico">${icon('refresh', 15)}</span>
      <b>${esc(label)}</b>
      <span class="num sb-stats">${fmtNum(sc.units_done || 0)} / ${fmtNum(sc.units_total || 0)} unités · ${fmtNum(sc.entries || 0)} entrées · ${fmtBytes(sc.bytes || 0)}</span>
      <div class="bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(pctv)}"><span style="width:${pctv.toFixed(1)}%"></span></div>
      ${sc.current ? `<span class="path">${esc(sc.current)}</span>` : ''}
      <span class="spacer"></span>
      ${sc.state === 'running'
        ? `<button class="btn sm" data-scan="pause">${icon('pause', 13)} Pause</button>`
        : `<button class="btn sm" data-scan="resume">${icon('play', 13)} Reprendre</button>
           <button class="btn sm" data-scan="open">Voir</button>`}
    </div>`
  host.querySelector('[data-scan="pause"]')?.addEventListener('click', async () => {
    try { await post('/api/scan/pause', {}); store.refreshStatus() } catch (e) { toast(e.message, 'error') }
  })
  host.querySelector('[data-scan="resume"]')?.addEventListener('click', async () => {
    try { await post('/api/scan/resume', {}); store.refreshStatus() } catch (e) { toast(e.message, 'error') }
  })
  host.querySelector('[data-scan="open"]')?.addEventListener('click', () => navigate('#/dashboard'))
}

function handleRoute() {
  const { route, params } = parseHash()
  closeModal()
  if (current && current.destroy) {
    try { current.destroy() } catch (e) { console.error(e) }
  }
  for (const u of unsubs) u()
  unsubs = []
  const def = ROUTES[route]
  setTitle(def.title, def.sub)
  document.getElementById('topbar-actions').innerHTML = ''
  updateNav(route)
  document.title = def.title + ' — Stockage'
  const root = document.getElementById('view-root')
  root.innerHTML = ''
  const content = document.getElementById('main-content')
  content.scrollTop = 0

  const ctx = {
    route,
    params,
    navigate,
    setTitle,
    actionsEl: document.getElementById('topbar-actions'),
    get status() { return store.status },
    onStatus(fn) { statusFns.push(fn) },
    onBasket(fn) { unsubs.push(store.on('basket', fn)) },
    onDashboard(fn) { unsubs.push(store.on('dashboard', fn)) },
  }
  const statusFns = []
  let inst = null
  try {
    inst = def.view.render(root, ctx) || {}
  } catch (e) {
    console.error(e)
    root.innerHTML = `<div class="err-box">Erreur d'affichage : ${esc(e.message)}</div>`
  }
  // status handlers: view can return onStatus or register via ctx.onStatus
  if (inst && inst.onStatus) ctx.onStatus(inst.onStatus)
  if (inst && inst.setActions) inst.setActions(ctx.actionsEl)
  current = { route, fns: statusFns }
}

async function poll() {
  const before = store.status
  const st = await store.refreshStatus()
  if (!st) return
  updateSidebar()
  renderScanBanner()
  if (st.basket_count !== lastBasketCount) {
    lastBasketCount = st.basket_count
    await store.refreshBasket()
  }
  const scanState = st.scan && st.scan.state
  if (before && scanState === 'done' && lastScanState !== 'done') {
    try { await store.refreshDashboard(true) } catch (e) { /* ignore */ }
    updateSidebar()
  }
  lastScanState = scanState
  if (current && current.fns) {
    for (const fn of current.fns) {
      try { fn(st) } catch (e) { console.error(e) }
    }
  }
  // polling cadence
  const busy = ['running'].includes(scanState) || (st.duplicates && st.duplicates.state === 'running') || (st.execute && st.execute.state === 'running')
  schedulePoll(busy ? 1200 : 4000)
}

let pollTimeout = null
function schedulePoll(ms) {
  clearTimeout(pollTimeout)
  pollTimeout = setTimeout(poll, ms)
}

async function boot() {
  buildShell()
  try {
    await initSession()
  } catch (e) {
    document.getElementById('view-root').innerHTML = `<div class="err-box">Impossible de joindre le serveur local. Relancez l’application puis rechargez cette page.</div>`
    return
  }
  await store.refreshStatus()
  if (store.status && store.status.scan && store.status.scan.state === 'done') {
    try { await store.refreshDashboard() } catch (e) { console.error(e) }
  }
  await store.refreshBasket()
  lastBasketCount = store.count()
  lastScanState = store.status && store.status.scan && store.status.scan.state
  updateSidebar()
  renderScanBanner()
  window.addEventListener('hashchange', handleRoute)
  handleRoute()
  schedulePoll(1500)
}

boot()
