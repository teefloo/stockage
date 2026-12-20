import './style.css'
import { initSession, post, get } from './api.js'
import { store } from './store.js'
import { icon, esc, fmtBytes, fmtNum } from './utils.js'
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
let pollTimer = null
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

function buildShell() {
  const app = document.getElementById('app')
  app.innerHTML = `
    <div class="shell">
      <aside class="sidebar">
        <div class="traffic"><span></span><span></span><span></span></div>
        <div class="brand">
          <div class="brand-mark">${icon('drive', 20)}</div>
          <div><div class="brand-name">Stockage</div><div class="brand-sub">Audit local · hors ligne</div></div>
        </div>
        <nav class="nav" id="nav">
          ${NAV.map(([label, items]) => `
            <div class="nav-label">${esc(label)}</div>
            ${items.map(([route, text, ic]) => `
              <button class="nav-item" data-route="${route}">
                ${icon(ic, 18)}<span>${esc(text)}</span>
                ${route === 'basket' ? '<span class="nav-count hidden" id="nav-basket-count">0</span>' : ''}
                ${route === 'duplicates' ? '<span class="nav-count soft hidden" id="nav-dup-count">0</span>' : ''}
              </button>`).join('')}`).join('')}
        </nav>
        <div class="side-bottom">
          <div class="storage-mini">
            <div class="row"><span>Espace libre</span><span id="sm-pct" class="num">—</span></div>
            <div class="big num" id="sm-free">Chargement…</div>
            <div class="meter" id="sm-meter"><span style="width:0%"></span></div>
            <div class="row" style="margin-top:6px"><span id="sm-used">—</span><span id="sm-total">—</span></div>
          </div>
          <div class="scan-pill" id="scan-pill"><span class="dot"></span><span>Préparation…</span></div>
          <button class="btn sm ghost hidden" id="quit-app" style="width:100%;margin-top:6px" title="Arrêter le serveur local et fermer l’application">Quitter l’application</button>
        </div>
      </aside>
      <div class="main">
        <div id="scan-banner"></div>
        <header class="topbar">
          <div class="topbar-title"><h1 id="page-title"></h1><div class="sub" id="page-sub"></div></div>
          <div class="topbar-actions" id="topbar-actions"></div>
        </header>
        <main class="content"><div class="content-inner" id="view-root"></div></main>
      </div>
    </div>`

  document.getElementById('nav').addEventListener('click', (e) => {
    const b = e.target.closest('[data-route]')
    if (b) navigate('#/' + b.dataset.route)
  })

  document.getElementById('quit-app')?.addEventListener('click', async (e) => {
    e.preventDefault()
    try { await post('/api/shutdown', {}) } catch (err) { /* ignore */ }
    try { window.close() } catch (err) { /* ignore */ }
  })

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
}

function setTitle(title, sub) {
  document.getElementById('page-title').textContent = title
  document.getElementById('page-sub').textContent = sub || ''
}

function updateNav(route) {
  for (const b of document.querySelectorAll('.nav-item')) {
    b.classList.toggle('active', b.dataset.route === route)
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
    meter.querySelector('span').style.width = usedPct.toFixed(1) + '%'
    meter.classList.toggle('warn', usedPct >= 80 && usedPct < 90)
    meter.classList.toggle('danger', usedPct >= 90)
    document.getElementById('sm-used').textContent = fmtBytes(v.used) + ' utilisés'
    document.getElementById('sm-total').textContent = 'sur ' + fmtBytes(v.total)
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
      ${icon('refresh', 16)}
      <b>${esc(label)}</b>
      <span class="num" style="opacity:.8">${fmtNum(sc.units_done || 0)} / ${fmtNum(sc.units_total || 0)} unités · ${fmtNum(sc.entries || 0)} entrées · ${fmtBytes(sc.bytes || 0)}</span>
      <div class="bar"><span style="width:${pctv.toFixed(1)}%"></span></div>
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
  if (current && current.destroy) {
    try { current.destroy() } catch (e) { console.error(e) }
  }
  for (const u of unsubs) u()
  unsubs = []
  const def = ROUTES[route]
  setTitle(def.title, def.sub)
  document.getElementById('topbar-actions').innerHTML = ''
  updateNav(route)
  const root = document.getElementById('view-root')
  root.innerHTML = ''
  root.scrollTop = 0
  const content = root.parentElement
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
