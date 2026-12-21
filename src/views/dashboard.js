// Tableau de bord : capacité, jauge de récupération, recommandations, accès.
import { get, post } from '../api.js'
import { store } from '../store.js'
import { esc, fmtBytes, fmtNum, fmtDate, timeAgo, icon, rankBadge, levelBadge, catDot, LEVELS, LEVEL_BY_KEY, pct, shortPath, CATEGORY_COLORS } from '../utils.js'
import { toast, openModal, closeModal, confirmDialog } from '../ui.js'
import {
  loadAccess, currentAccess, setAccess, accessListHtml, accessFollowupHtml, accessSummaryHtml,
  accessStats, wireAccess, openAccessModal,
} from '../access.js'

let root, ctx, dash = null, loading = false, unsubs = []
let showAllRecs = false
let showAllCats = false
let scanBusy = false
// macOS onboarding: permissions first, then the scan.
let accessSkipped = false
let autoScan = false
let accessTimer = null
let accessError = false
let mounted = false
let stepsInitialized = false

// ------------------------------------------------------------------ helpers
function stopAccessPoll() {
  if (accessTimer) {
    clearInterval(accessTimer)
    accessTimer = null
  }
}

function accessMachine(st) {
  return (((st && st.platform) || {}).os === 'macos')
}

function ensureTopbarActions() {
  if (!ctx || !ctx.actionsEl) return
  if (!ctx.actionsEl.querySelector('#dash-rescan')) {
    ctx.actionsEl.innerHTML = `<button class="btn sm" id="dash-rescan">${icon('refresh', 14)} Relancer l’analyse complète</button>`
    ctx.actionsEl.querySelector('#dash-rescan').addEventListener('click', rescan)
  }
  const btn = ctx.actionsEl.querySelector('#dash-rescan')
  const scanDone = store.status && store.status.scan && store.status.scan.state === 'done'
  btn.classList.toggle('hidden', !scanDone)
}

async function rescan() {
  const ok = await confirmDialog({
    title: 'Relancer une analyse complète ?',
    html: 'L’index local actuel (tailles, classifications, empreintes de doublons) sera reconstruit. Le panier sera vidé. Le journal et l’historique de la corbeille sont conservés. L’analyse dure environ 1 à 3 minutes, en lecture seule.',
    confirmLabel: 'Relancer l’analyse complète',
    danger: true,
  })
  if (!ok) return
  try {
    await post('/api/scan/start', { mode: 'full', confirm: 'FULL' })
    toast('Analyse complète lancée en lecture seule.')
    await store.refreshStatus()
    renderState()
  } catch (e) { toast(e.message, 'error') }
}

// -------------------------------------------------------------- onboarding
function coverHtml() {
  return `
    <div class="ob-brand"><span class="brand-mark on-dark">${icon('drive', 18)}</span><span>Stockage</span></div>
    <div class="ob-copy">
      <div class="eyebrow light">Audit local · hors ligne</div>
      <h2 class="ob-title">Votre disque,<br><em>en clair.</em></h2>
      <p class="ob-lede">Ce qui occupe votre espace. Ce que vous pouvez libérer sans risque. Rien qui parte sans votre accord.</p>
    </div>
    <ul class="ob-points">
      <li>${icon('shield', 16)}<div><b>Lecture seule</b><span>Aucun fichier modifié pendant l’analyse.</span></div></li>
      <li>${icon('sparkles', 16)}<div><b>Cinq niveaux clairs</b><span>Chaque élément explique pourquoi il est classé ainsi.</span></div></li>
      <li>${icon('restore', 16)}<div><b>Corbeille & journal</b><span>Confirmation par maintien, retour arrière possible.</span></div></li>
    </ul>`
}

function accessZoneHtml(acc) {
  return `${accessListHtml(acc)}${accessFollowupHtml(acc)}${accessSummaryHtml(acc)}`
}

function accessActionsHtml(acc) {
  if (!acc) {
    return `<button class="btn ghost lg" id="ob-access-retry">Réessayer</button>
      <button class="btn ghost lg" id="ob-skip">Passer cette étape</button>`
  }
  if (acc.running) {
    return `<button class="btn primary lg" disabled><span class="spinner light"></span> Répondez aux fenêtres de macOS…</button>
      <button class="btn ghost lg" id="ob-skip-access">Passer cette étape</button>`
  }
  if (acc.done) {
    return `<button class="btn primary lg" id="ob-start">${icon('play', 15)} Démarrer l’analyse</button>
      <button class="btn ghost lg" id="ob-access-again">Gérer les accès</button>`
  }
  return `<button class="btn primary lg" id="ob-access-start">${icon('key', 15)} Tout autoriser et analyser</button>
    <button class="btn ghost lg" id="ob-skip">Passer cette étape</button>`
}

function accessActionsKey(acc) {
  if (!acc) return 'error'
  if (acc.running) return 'running'
  if (acc.done) return 'done'
  return 'idle'
}

function accessStepHtml() {
  const acc = currentAccess()
  const kicker = `<div class="ob-kicker"><span class="step-pill">Étape 1 sur 2</span><span>Autorisations macOS</span></div>
    <h3 class="ob-h">Autorisez tout d’un coup</h3>`
  if (!acc) {
    if (accessError) {
      return `${kicker}
        <p class="ob-p">L’état des autorisations n’a pas pu être lu. Vérifiez que Stockage est bien lancé, puis réessayez.</p>
        <div id="ob-access-zone"></div>
        <div class="ob-actions" id="ob-actions">${accessActionsHtml(null)}</div>`
    }
    return `${kicker}
      <div class="ob-loading"><span class="spinner"></span><span>Vérification des autorisations…</span></div>`
  }
  return `${kicker}
    <p class="ob-p">macOS demande chaque dossier protégé séparément. Stockage déclenche toutes les demandes à la suite, une seule fois : répondez « Autoriser » à chaque fenêtre, puis l’analyse démarre. Vous pouvez aussi passer cette étape à tout moment.</p>
    <div id="ob-access-zone">${accessZoneHtml(acc)}</div>
    <div class="ob-actions" id="ob-actions">${accessActionsHtml(acc)}</div>
    <p class="ob-note">${icon('info', 13)} Vous pourrez modifier ces choix à tout moment dans Réglages Système → Confidentialité et sécurité. Aucune donnée ne quitte votre Mac.</p>`
}

function scanStartHtml(mac) {
  const acc = currentAccess()
  return `<div class="ob-kicker"><span class="step-pill">${mac ? 'Étape 2 sur 2' : 'Prêt à commencer'}</span><span>Analyse en lecture seule</span></div>
    <h3 class="ob-h">Inventaire complet de votre stockage</h3>
    <p class="ob-p">Stockage lit les dossiers, tailles et applications de cet ordinateur, puis construit un index local. Compter 2 à 3 minutes ; l’analyse peut être mise en pause à tout moment.</p>
    <div class="ob-facts">
      <div><b>${icon('shield', 15)} Lecture seule</b><span>Aucun fichier n’est modifié, déplacé ou supprimé.</span></div>
      <div><b>${icon('lock', 15)} 100 % local</b><span>L’index reste sur cet ordinateur, rien n’est envoyé.</span></div>
      <div><b>${icon('pause', 15)} Reprenable</b><span>Mettez en pause, fermez, reprenez où vous étiez.</span></div>
    </div>
    <div class="ob-actions">
      <button class="btn primary lg" id="ob-start">${icon('play', 15)} Démarrer l’analyse</button>
      ${mac && acc && acc.supported ? `<button class="btn ghost lg" id="ob-access-again">Gérer les accès</button>` : ''}
    </div>
    <p class="ob-note">${icon('lock', 13)} Aucune donnée n’est envoyée à l’extérieur. Le serveur local n’écoute que sur cet ordinateur (127.0.0.1).</p>`
}

function progressZoneHtml(sc) {
  const pctv = sc.units_total ? Math.min(100, (sc.units_done / sc.units_total) * 100) : 0
  const determinate = sc.phase === 'scan' && sc.units_total > 0
  return `<div class="ob-progress-head">
      <span class="ob-pct num">${determinate ? Math.round(pctv) + ' %' : '…'}</span>
      <span class="muted num">${fmtNum(sc.units_done || 0)} / ${fmtNum(sc.units_total || 0)} unités</span>
    </div>
    <div class="progress ${determinate ? '' : 'indeterminate'}" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(pctv)}"><span style="width:${pctv.toFixed(1)}%"></span></div>
    <div class="ob-stats">
      <div><span class="k">Entrées analysées</span><span class="v num">${fmtNum(sc.entries || 0)}</span></div>
      <div><span class="k">Données lues</span><span class="v num">${fmtBytes(sc.bytes || 0)}</span></div>
      <div><span class="k">Accès refusés</span><span class="v num">${fmtNum(sc.errors || 0)}</span></div>
      <div><span class="k">Temps écoulé</span><span class="v num">${sc.elapsed ? Math.round(sc.elapsed) + ' s' : '—'}</span></div>
    </div>
    <div class="onboard-current" title="${esc(sc.current || '')}">${esc(sc.current || '')}</div>`
}

function phaseLabel(sc) {
  return {
    discovery: 'Découverte des volumes et des applications…',
    applications: 'Lecture des applications installées…',
    scan: 'Analyse des fichiers et dossiers (lecture seule)…',
    index: 'Indexation finale de la base locale…',
    enrich: 'Enrichissement : projets Git, applications, actions…',
    done: 'Terminé',
  }[sc.phase] || 'Analyse…'
}

function runningHtml(sc) {
  return `<div class="ob-kicker"><span class="step-pill live"><span class="dot blue"></span> Analyse en cours</span><span id="ob-phase">${esc(phaseLabel(sc))}</span></div>
    <h3 class="ob-h">Analyse de votre stockage…</h3>
    <p class="ob-p">Lecture seule : aucun fichier n’est modifié. Vous pouvez mettre l’analyse en pause à tout moment, elle reprendra là où elle s’est arrêtée.</p>
    <div id="ob-progress-zone">${progressZoneHtml(sc)}</div>
    <div class="ob-actions">
      <button class="btn lg" id="ob-pause">${icon('pause', 15)} Mettre en pause</button>
      <button class="btn lg ghost" id="ob-cancel">Arrêter</button>
    </div>`
}

function pausedHtml(sc, errored) {
  return `<div class="ob-kicker"><span class="step-pill">${errored ? 'Analyse interrompue' : 'Analyse en pause'}</span><span>${fmtNum(sc.entries || 0)} entrées déjà analysées</span></div>
    <h3 class="ob-h">${errored ? 'L’analyse a rencontré une erreur' : 'Analyse en pause'}</h3>
    <p class="ob-p">${errored ? 'L’index partiel est conservé. Vous pouvez reprendre l’analyse ou relancer une analyse complète depuis le tableau de bord une fois l’index prêt.' : 'L’index local est conservé. Reprenez l’analyse pour terminer l’inventaire ; rien n’a été modifié.'}</p>
    ${errored && sc.error ? `<div class="err-box" style="margin-bottom:14px">${esc(sc.error)}</div>` : ''}
    <div class="ob-actions">
      <button class="btn primary lg" id="ob-start">${icon('play', 15)} Reprendre l’analyse</button>
    </div>`
}

function onboarding(st) {
  const sc = (st && st.scan) || { state: 'none', phase: 'idle' }
  const running = sc.state === 'running'
  const paused = sc.state === 'paused' || sc.state === 'interrupted'
  const errored = sc.state === 'error'
  const mac = accessMachine(st)
  const acc = currentAccess()
  const needAccess = mac && !running && !paused && !errored && !accessSkipped && !(acc && acc.done)
  let body
  if (running) body = runningHtml(sc)
  else if (paused || errored) body = pausedHtml(sc, errored)
  else if (needAccess) body = accessStepHtml()
  else body = scanStartHtml(mac)
  return `<div class="onboarding fade-in">
    <div class="onboard">
      <aside class="onboard-aside">${coverHtml()}</aside>
      <section class="onboard-main">${body}</section>
    </div>
  </div>`
}

// Partial updates: the main card is never rebuilt while a task is running,
// so buttons keep focus and never lose a click.
function paintAccess() {
  const acc = currentAccess()
  const zone = root.querySelector('#ob-access-zone')
  if (!zone) return
  const html = accessZoneHtml(acc)
  if (zone.dataset.html !== html) {
    zone.dataset.html = html
    zone.innerHTML = html
  }
  const actions = root.querySelector('#ob-actions')
  if (actions && accessStepHtmlActive()) {
    const key = accessActionsKey(acc)
    if (actions.dataset.key !== key) {
      actions.dataset.key = key
      actions.innerHTML = accessActionsHtml(acc)
      wireOnboardingActions()
    }
  }
  wireAccess(zone, { onChange: (s) => { setAccess(s); paintAccess() } })
}

function accessStepHtmlActive() {
  return !!root.querySelector('#ob-access-zone') && !root.querySelector('#ob-progress-zone')
}

function paintProgress(st) {
  const sc = (st && st.scan) || {}
  const zone = root.querySelector('#ob-progress-zone')
  if (!zone) return
  zone.innerHTML = progressZoneHtml(sc)
  const ph = root.querySelector('#ob-phase')
  if (ph) ph.textContent = phaseLabel(sc)
}

function wireOnboardingActions() {
  const start = root.querySelector('#ob-start')
  if (start) start.onclick = () => startScan()
  const pause = root.querySelector('#ob-pause')
  if (pause) pause.onclick = async () => {
    try { await post('/api/scan/pause', {}); await store.refreshStatus(); renderState() } catch (e) { toast(e.message, 'error') }
  }
  const cancel = root.querySelector('#ob-cancel')
  if (cancel) cancel.onclick = async () => {
    try { await post('/api/scan/cancel', {}); await store.refreshStatus(); renderState() } catch (e) { toast(e.message, 'error') }
  }
  const skip = root.querySelector('#ob-skip')
  if (skip) skip.onclick = () => skipAccess()
  const skipAccessBtn = root.querySelector('#ob-skip-access')
  if (skipAccessBtn) skipAccessBtn.onclick = () => skipAccess()
  const retry = root.querySelector('#ob-access-retry')
  if (retry) retry.onclick = () => fetchAccess()
  const accessStart = root.querySelector('#ob-access-start')
  if (accessStart) accessStart.onclick = () => startAccessFlow()
  const again = root.querySelector('#ob-access-again')
  if (again) again.onclick = () => openAccessModal()
  const zone = root.querySelector('#ob-access-zone')
  if (zone && zone.dataset.html === undefined) zone.dataset.html = zone.innerHTML
}

function wireOnboarding() {
  wireOnboardingActions()
  const zone = root.querySelector('#ob-access-zone')
  if (zone) {
    stepsInitialized = true
    wireAccess(zone, { onChange: (s) => { setAccess(s); paintAccess() } })
  }
}

// Start the scan without waiting for the remaining macOS dialogs.
function skipAccess() {
  accessSkipped = true
  autoScan = false
  stopAccessPoll()
  startScan()
}

function pausedOrDone(st) {
  const s = st.scan && st.scan.state
  return s === 'paused' || s === 'interrupted' || s === 'error' || s === 'done'
}

async function startScan() {
  if (scanBusy) return
  if (store.status && store.status.scan && store.status.scan.state === 'running') return
  scanBusy = true
  try {
    await post('/api/scan/start', { mode: 'resume' })
    await store.refreshStatus()
    renderState()
  } catch (e) { toast(e.message, 'error') }
  scanBusy = false
}

async function startAccessFlow() {
  autoScan = true
  accessError = false
  try {
    setAccess(await post('/api/access/request', {}))
    paintAccess()
    startAccessPoll()
  } catch (e) {
    autoScan = false
    toast(e.message, 'error')
  }
}

function fetchAccess(force = true) {
  accessError = false
  return loadAccess(force).then((st) => {
    setAccess(st)
    if (!mounted) return
    if (stepsInitialized) {
      accessTimer = -1
      paintAccess()
      accessTimer = null
    } else if (root.querySelector('.onboarding')) {
      if (store.status && store.status.scan && store.status.scan.state !== 'done' && !pausedOrDone(store.status)) {
        renderState()
      }
    }
  }).catch(() => {
    if (!mounted) return
    accessError = true
    if (root.querySelector('.onboarding')) renderState()
  })
}

function startAccessPoll() {
  stopAccessPoll()
  accessTimer = setInterval(async () => {
    if (!mounted) { stopAccessPoll(); return }
    const st0 = store.status
    if (pausedOrDone(st0 || {})) { stopAccessPoll(); return }
    try {
      const st = await get('/api/access/status')
      setAccess(st)
      if (st.running) { paintAccess(); return }
      stopAccessPoll()
      if (autoScan) {
        autoScan = false
        await startScan()
      } else if (!root.querySelector('#ob-progress-zone')) {
        paintAccess()
      }
    } catch (e) { /* keep polling */ }
  }, 600)
}

// --------------------------------------------------------------- dashboard
function gaugeHtml({ total, used, free, green, blue }) {
  const usedPct = total ? Math.min(100, Math.max(0, (used / total) * 100)) : 0
  const usedClamped = Math.min(used, total || used)
  const g = Math.min(green, usedClamped)
  const b = Math.min(blue, Math.max(0, usedClamped - g))
  const rest = Math.max(0, usedClamped - g - b)
  const wRest = total ? (rest / total) * 100 : 0
  const wGreen = total ? (g / total) * 100 : 0
  const wBlue = total ? (b / total) * 100 : 0
  const usedAfter = Math.max(0, used - green)
  const usedAfterAll = Math.max(0, used - green - blue)
  const pctAfter = total ? Math.round((usedAfter / total) * 100) : 0
  const pctAfterAll = total ? Math.round((usedAfterAll / total) * 100) : 0
  const aria = `Espace utilisé : ${Math.round(usedPct)} %. Après nettoyage recommandé : ${pctAfter} %.`
  return `
    <div class="gauge" role="img" aria-label="${esc(aria)}">
      <div class="gauge-bar">
        ${wRest > 0 ? `<span class="seg rest" style="width:${wRest.toFixed(2)}%"></span>` : ''}
        ${wGreen > 0 ? `<span class="seg green" style="width:${wGreen.toFixed(2)}%"></span>` : ''}
        ${wBlue > 0 ? `<span class="seg blue" style="width:${wBlue.toFixed(2)}%"></span>` : ''}
      </div>
      <div class="gauge-ticks" aria-hidden="true"><span>0</span><span>25</span><span>50</span><span>75</span><span>100 %</span></div>
    </div>
    <div class="gauge-legend">
      <span><i class="sw rest"></i>Utilisé <b class="num">${fmtBytes(used)}</b></span>
      ${g > 0 ? `<span><i class="sw green"></i>Récupérable <b class="num">${fmtBytes(g)}</b></span>` : ''}
      ${b > 0 ? `<span><i class="sw blue"></i>Optionnel <b class="num">${fmtBytes(b)}</b></span>` : ''}
      <span><i class="sw free"></i>Libre <b class="num">${fmtBytes(free)}</b></span>
    </div>
    <div class="gauge-read">
      <div><span class="gr-k">Aujourd’hui</span><span class="gr-v num">${Math.round(usedPct)} %</span></div>
      <span class="gr-arrow" aria-hidden="true">${icon('arrowRight', 15)}</span>
      <div><span class="gr-k">Après nettoyage recommandé</span><span class="gr-v num">${pctAfter} %</span></div>
      ${b > 0 ? `<div><span class="gr-k">Après nettoyage complet</span><span class="gr-v num">${pctAfterAll} %</span></div>` : ''}
    </div>`
}

function recRow(r) {
  const lv = LEVEL_BY_KEY[r.level || 'gray'] || LEVEL_BY_KEY.gray
  return `<div class="rec-card" style="--lv:${lv.color};--lvb:${lv.bg};--lvd:${lv.dot}">
    <div class="r-body">
      <div class="r-title">${levelBadge(r.rank, true)}<span>${esc(r.label || r.name)}</span>
        ${r.name && r.name !== r.label ? `<span class="r-alias">· ${esc(r.name)}</span>` : ''}</div>
      <div class="r-path" title="${esc(r.path || '')}">${esc(r.path || '')}</div>
      <div class="r-desc">${esc(r.summary || '')}</div>
      <div class="r-meta">
        ${r.mtime ? `<span>Modifié ${esc(timeAgo(r.mtime))}</span>` : ''}
        ${r.regenerate ? `<span>Régénération : ${esc(r.regenerate)}</span>` : ''}
      </div>
    </div>
    <div class="r-side">
      <div class="r-size num">${fmtBytes(r.psize)}</div>
      <div class="row" style="gap:5px">
        <button class="btn sm ghost" data-goto-node="${r.id}" title="Voir dans l’explorateur">${icon('tree', 14)} Détails</button>
        <button class="btn sm tinted" data-add-node="${r.id}">${icon('plus', 14)} Ajouter</button>
      </div>
    </div>
  </div>`
}

function actionRow(a) {
  const det = a.details || {}
  const sample = (det.sample || det.formulas || []).slice(0, 3).join(' · ')
  return `<div class="rec-card" style="--lv:#1d55c4;--lvb:#eaf0ff;--lvd:#2f6bf0">
    <div class="r-body">
      <div class="r-title">${levelBadge(a.rank, true)}<span>${esc(a.title)}</span><span class="chip blue">Action contrôlée</span></div>
      <div class="r-path" title="${esc(a.path || '')}">${esc(a.path || '')}</div>
      <div class="r-desc">${esc(a.description || '')}</div>
      ${sample ? `<div class="r-meta mono">${esc(sample)}</div>` : ''}
    </div>
    <div class="r-side">
      <div class="r-size num">${a.psize > 1 ? '≈ ' + fmtBytes(a.psize) : 'Estimé à l’exécution'}</div>
      <button class="btn sm tinted" data-add-action="${esc(a.id)}">${icon('plus', 14)} Ajouter</button>
    </div>
  </div>`
}

async function showAllErrors(total) {
  openModal(`<h3>Zones inaccessibles (${fmtNum(total)})</h3>
    <p style="margin-top:6px">Le système a refusé l’accès à ces emplacements (permissions ou protection système). Ils ne sont pas inclus dans les tailles analysées. L’application ne contourne jamais ces protections.</p>
    <div class="m-field" id="err-list"><div class="loading-row">Chargement…</div></div>
    <div class="m-actions"><button class="btn" data-act="close">Fermer</button></div>`, {
    label: 'Zones inaccessibles',
    onMount(modal) {
      modal.querySelector('[data-act="close"]').onclick = closeModal
      get('/api/errors').then((res) => {
        const box = modal.querySelector('#err-list')
        if (!box) return
        box.innerHTML = `<div class="err-list-box">
          ${res.errors.map((e) => `<div class="err-row">
            <div class="mono">${esc(e.path)}</div>
            <div class="muted">${esc((e.err || '').replace(/^PermissionError: /, ''))}</div>
          </div>`).join('')}
          ${res.total > res.errors.length ? `<div class="loading-row">… et ${fmtNum(res.total - res.errors.length)} autres entrées</div>` : ''}
        </div>`
      }).catch((e) => { const box = modal.querySelector('#err-list'); if (box) box.innerHTML = `<div class="err-box">${esc(e.message)}</div>` })
    },
  })
}

function syncAddButtons() {
  for (const b of root.querySelectorAll('[data-add-node]')) {
    const id = Number(b.dataset.addNode)
    if (store.isInBasket(id)) {
      b.disabled = true
      b.classList.remove('tinted')
      b.innerHTML = `${icon('check', 14)} Dans le panier`
    }
  }
  for (const b of root.querySelectorAll('[data-add-action]')) {
    const id = b.dataset.addAction
    const inB = store.basketItems().some((it) => it.type === 'action' && it.action === id)
    if (inB) {
      b.disabled = true
      b.innerHTML = `${icon('check', 14)} Dans le panier`
    }
  }
}

function renderDashboard() {
  const d = dash
  const v = d.volumes || {}
  const total = v.total || 0, used = v.used || 0, free = v.free || 0
  const rec = d.recoverable || {}
  const recs = showAllRecs ? d.recommendations : d.recommendations.slice(0, 6)
  const cats = showAllCats ? d.categories : d.categories.slice(0, 8)
  const catTotal = d.categories.reduce((s, c) => s + c.psize, 0) || 1
  const levels = (d.levels && d.levels.length ? d.levels : LEVELS.map((l) => ({ ...l, psize: 0, files: 0, selectable: 0 })))
  const levelTotal = levels.reduce((s, l) => s + l.psize, 0) || 1
  const platform = (store.status && store.status.platform) || {}
  const mac = platform.os === 'macos'
  const osLabel = platform.os_label || 'Ordinateur'
  const vi = d.volumes_raw || {}
  const snapCount = (vi.snapshots || []).length
  const tm = vi.tm_destinations
  const imgCount = (vi.mounted_images || []).length
  const dup = d.duplicates || {}
  const errs = d.inaccessible || { count: 0, samples: [] }
  const green = rec.green || 0
  const blue = rec.blue || 0
  const optionalLocked = rec.optional_locked || 0

  root.innerHTML = `
  <div class="stack fade-in">
    <div class="dash-top">
      <div class="card card-pad cap-card">
        <div class="cap-head">
          <div>
            <div class="eyebrow">Stockage principal</div>
            <div class="cap-title"><span class="display-num">${fmtBytes(free)}</span> <span class="cap-title-sub">libres sur ${fmtBytes(total)}</span></div>
          </div>
          <span class="chip gray">${esc(osLabel)}${platform.machine ? ' · ' + esc(platform.machine) : ''}</span>
        </div>
        ${gaugeHtml({ total, used, free, green, blue })}
        <div class="cap-note">${icon('info', 14)}<span>L’audit a indexé <b>${fmtBytes(d.scanned.psize)}</b> de données (${fmtNum(d.scanned.files)} fichiers, ${fmtNum(d.scanned.dirs)} dossiers). L’espace utilisé comprend aussi le système, les instantanés et les zones non accessibles.</span></div>
      </div>

      <div class="card card-pad recover-card">
        <div class="card-head"><h3>Ce que vous pouvez récupérer</h3><span class="hint">estimation</span></div>
        <div class="rec-big display-num">${fmtBytes(green)}</div>
        <div class="rec-big-sub">nettoyage recommandé · ${fmtNum(d.scanned.files)} fichiers analysés</div>
        <div class="rec-breakdown">
          <button type="button" class="rb-row" data-level="green" title="Voir les éléments recommandés dans l’explorateur">
            <span class="rb-dot" style="background:${LEVEL_BY_KEY.green.dot}"></span>
            <span class="rb-name">Nettoyage recommandé</span>
            <span class="rb-val num">${fmtBytes(green)}</span>
          </button>
          <button type="button" class="rb-row" data-level="blue" title="Voir les éléments potentiellement inutiles dans l’explorateur">
            <span class="rb-dot" style="background:${LEVEL_BY_KEY.blue.dot}"></span>
            <span class="rb-name">Potentiellement inutile${optionalLocked ? `<em>dont ${fmtBytes(optionalLocked)} verrouillés</em>` : ''}</span>
            <span class="rb-val num">${fmtBytes(blue)}</span>
          </button>
          <button type="button" class="rb-row muted-row" data-level="orange" title="Voir les éléments à vérifier dans l’explorateur">
            <span class="rb-dot" style="background:${LEVEL_BY_KEY.orange.dot}"></span>
            <span class="rb-name">À vérifier<em>demande votre décision</em></span>
            <span class="rb-val num">${fmtBytes(rec.orange || 0)}</span>
          </button>
          <button type="button" class="rb-row muted-row" data-level="red" title="Voir les éléments à conserver dans l’explorateur">
            <span class="rb-dot" style="background:${LEVEL_BY_KEY.red.dot}"></span>
            <span class="rb-name">À conserver<em>protégé, jamais supprimé seul</em></span>
            <span class="rb-val num">${fmtBytes(rec.red || 0)}</span>
          </button>
        </div>
        <div class="rec-cta">
          <button class="btn primary" id="go-rec">${icon('sparkles', 14)} Voir les recommandations</button>
          <button class="btn" id="go-dup">${icon('copy', 14)} Doublons${dup.wasted ? ' · ' + fmtBytes(dup.wasted) : ''}</button>
        </div>
      </div>
    </div>

    <div class="dash-mid">
      <div class="card card-pad">
        <div class="card-head"><h3>Répartition par catégorie</h3><span class="hint">espace réel sur le disque</span></div>
        <div class="cat-list">
          ${cats.map((c) => `
            <button type="button" class="cat-row" data-cat="${esc(c.key)}" title="Explorer la catégorie ${esc(c.label)}">
              <span class="nm">${catDot(c.key)}<span>${esc(c.label)}</span></span>
              <span class="track"><span style="width:${pct(c.psize, catTotal).toFixed(2)}%;background:${c.color || CATEGORY_COLORS[c.key] || '#98a2b3'}"></span></span>
              <span class="sz num">${fmtBytes(c.psize)}</span>
              <span class="pc num">${pct(c.psize, catTotal).toFixed(1)} %</span>
            </button>`).join('')}
        </div>
        ${d.categories.length > 8 ? `<button class="btn sm ghost cat-more" id="toggle-cats">${showAllCats ? 'Réduire la liste' : `Afficher les ${d.categories.length} catégories`}</button>` : ''}
      </div>

      <div class="card card-pad">
        <div class="card-head"><h3>Répartition par niveau</h3><span class="hint">5 niveaux</span></div>
        <div class="lv-list">
          ${levels.map((l) => {
            const meta = LEVEL_BY_KEY[l.key] || LEVEL_BY_KEY.gray
            return `<button type="button" class="lv-row" data-level="${esc(l.key)}" title="${esc(l.description || '')}">
              <span class="rb-dot" style="background:${meta.dot}"></span>
              <span class="lv-main">
                <span class="lv-top"><span class="lv-name">${esc(l.label)}</span><span class="lv-pct num">${pct(l.psize, levelTotal).toFixed(1)} %</span></span>
                <span class="lv-bar"><span style="width:${Math.max(2, pct(l.psize, levelTotal)).toFixed(2)}%;background:${meta.dot}"></span></span>
              </span>
              <span class="lv-val num">${fmtBytes(l.psize)}</span>
            </button>`
          }).join('')}
        </div>
        <p class="fine-note">Chaque niveau est justifié par l’usage réel, les dépendances, l’ancienneté, la taille et le coût de régénération. Les éléments protégés ne peuvent jamais être ajoutés au panier.</p>
      </div>
    </div>

    <div class="sec-head">
      <h2>Recommandations de nettoyage</h2>
      <span class="hint">${d.recommendations.length} pistes · rien n’est supprimé sans votre confirmation</span>
    </div>
    <div class="rec-list">
      ${recs.map(recRow).join('') || '<div class="card empty-state">Aucune recommandation disponible.</div>'}
      ${d.actions.map(actionRow).join('')}
    </div>
    ${d.recommendations.length > 6 ? `<div style="text-align:center"><button class="btn sm ghost" id="toggle-recs">${showAllRecs ? 'Réduire la liste' : `Afficher les ${d.recommendations.length} recommandations`}</button></div>` : ''}

    <div class="grid cols-2">
      <div class="card card-pad">
        <div class="card-head"><h3>Dossiers les plus volumineux</h3><span class="hint">hors système</span></div>
        <div class="list">
          ${d.top_folders.slice(0, 6).map((f) => `
            <button type="button" class="list-row" data-goto-node="${f.id}">
              <span class="ico-wrap">${icon(f.is_app ? 'app' : f.kind === 0 ? 'file' : f.kind === 3 ? 'volume' : 'folder', 16)}</span>
              <span class="l-main"><span class="l-name">${esc(f.name || f.path || '/')}</span><span class="l-sub">${esc(shortPath(f.path || '', 52))} · ${esc(f.label || f.rule)}</span></span>
              <span class="l-meta">${rankBadge(f.rank)}<span class="l-size num">${fmtBytes(f.psize)}</span></span>
            </button>`).join('') || '<div class="muted" style="font-size:12.5px">Aucun dossier volumineux détecté.</div>'}
        </div>
      </div>
      <div class="card card-pad">
        <div class="card-head"><h3>Applications les plus volumineuses</h3><span class="hint">${d.app_count} applications</span></div>
        <div class="list">
          ${d.top_apps.slice(0, 6).map((a) => `
            <button type="button" class="list-row" data-open-app="${esc(a.bundle_id)}">
              <span class="ico-wrap monogram">${esc((a.name || '?').slice(0, 1).toUpperCase())}</span>
              <span class="l-main"><span class="l-name">${esc(a.name)} ${a.running ? '<span class="chip green" style="margin-left:4px">En cours</span>' : ''}</span>
                <span class="l-sub">App ${fmtBytes(a.psize)}${a.related ? ' + données ' + fmtBytes(a.related) : ''} · ${a.last_used ? 'utilisée ' + timeAgo(a.last_used) : 'dernière utilisation inconnue'}</span></span>
              <span class="l-size num">${fmtBytes(a.total)}</span>
            </button>`).join('') || '<div class="muted" style="font-size:12.5px">Aucune application détectée.</div>'}
        </div>
      </div>
    </div>

    <div class="grid cols-2">
      <div class="card card-pad">
        <div class="card-head"><h3>Volumes, instantanés et sauvegardes</h3></div>
        <div class="ins-kv">
          <div class="k">Volume principal</div><div class="v">${(vi.volumes || []).length ? `${(vi.volumes || []).length} volume(s) détecté(s)` : esc(osLabel)}</div>
          <div class="k">Instantanés</div><div class="v">${snapCount ? `${snapCount} instantané(s) local(aux)` : 'Aucun instantané local détecté'}</div>
          <div class="k">Sauvegarde</div><div class="v">${tm && (Array.isArray(tm) ? tm.length : tm) ? 'Destination configurée' : 'Aucune sauvegarde système détectée'}</div>
          <div class="k">Images montées</div><div class="v">${imgCount ? `${imgCount} image(s) disque montée(s)` : 'Aucune'}</div>
          <div class="k">Autres volumes</div><div class="v">${(vi.other_mounts || []).length ? (vi.other_mounts || []).map((m) => esc(m.point || m)).join(', ') : 'Aucun volume externe monté'}</div>
          <div class="k">Analyse</div><div class="v">${d.generated_at ? fmtDate(d.generated_at) : '—'}${store.status && store.status.enriched_at ? ' · enrichie ' + fmtDate(store.status.enriched_at) : ''}</div>
        </div>
        <details class="fineprint">
          <summary>Comment sont calculées les tailles ?</summary>
          <p><b>Tailles :</b> espace réellement alloué sur disque, unités décimales (1 Go = 1 000 Mo). Liens physiques comptés une fois, liens symboliques jamais suivis, fichiers creux et fichiers cloud signalés.<br>
          <b>Dates :</b> création, modification et dernier accès sont distincts ; « dernière utilisation réelle » n’est affichée que lorsqu’elle est fournie par le système.<br>
          <b>Limites :</b> clones de disque non détectés, contenu de la corbeille non indexé, date de dernier accès peu fiable.</p>
        </details>
      </div>

      <div class="card card-pad">
        <div class="card-head">
          <h3>Accès & zones inaccessibles</h3>
          <span class="hint">${fmtNum(errs.count)} refus d’accès</span>
        </div>
        ${errs.count
          ? `<div class="warn-box" style="margin-bottom:10px">${icon('lock', 16)}<div>Le système a refusé l’accès à <b>${fmtNum(errs.count)} emplacements</b> (permissions ou zones protégées). Leur contenu n’est pas indexé et aucune protection n’a été contournée.</div></div>
             <div class="err-samples">
               ${errs.samples.slice(0, 3).map((e) => `<div class="mono" title="${esc(e.path)}">${esc(e.path)}</div>`).join('')}
             </div>`
          : `<div class="access-clear">${icon('shield', 18)}<div><b>Aucun accès refusé pendant l’analyse.</b><span>Toutes les zones lisibles ont été indexées.</span></div></div>`}
        <div class="row wrap" style="margin-top:12px;gap:7px">
          ${mac ? `<button class="btn sm tinted" id="manage-access">${icon('key', 14)} Gérer les accès</button>` : ''}
          ${errs.count ? `<button class="btn sm" id="all-errors">Voir les ${fmtNum(errs.count)} zones inaccessibles</button>` : ''}
        </div>
        <p class="fine-note" style="margin-top:11px">${mac ? 'Sur macOS, Bureau, Documents, Téléchargements et l’accès complet au disque se règlent dans Confidentialité et sécurité. Stockage ne contourne jamais un refus.' : 'Sur Windows, aucune autorisation spéciale n’est nécessaire : Stockage lit simplement les dossiers de votre compte.'}</p>
      </div>
    </div>
  </div>`

  // interactions
  ensureTopbarActions()
  root.querySelectorAll('[data-goto-node]').forEach((elm) => elm.addEventListener('click', () => ctx.navigate('#/explorer?node=' + elm.dataset.gotoNode)))
  root.querySelectorAll('[data-cat]').forEach((elm) => elm.addEventListener('click', () => ctx.navigate('#/explorer?category=' + encodeURIComponent(elm.dataset.cat))))
  root.querySelectorAll('[data-level]').forEach((elm) => elm.addEventListener('click', () => ctx.navigate('#/explorer?level=' + encodeURIComponent(elm.dataset.level))))
  root.querySelectorAll('[data-open-app]').forEach((elm) => elm.addEventListener('click', () => ctx.navigate('#/apps?app=' + encodeURIComponent(elm.dataset.openApp))))
  root.querySelectorAll('[data-add-node]').forEach((b) => b.addEventListener('click', async (e) => {
    e.stopPropagation()
    b.disabled = true
    try { await store.addNodes([Number(b.dataset.addNode)]) } catch (err) { toast(err.message, 'error'); b.disabled = false }
  }))
  root.querySelectorAll('[data-add-action]').forEach((b) => b.addEventListener('click', async (e) => {
    e.stopPropagation()
    b.disabled = true
    try { await store.addActions([b.dataset.addAction]) } catch (err) { toast(err.message, 'error'); b.disabled = false }
  }))
  root.querySelector('#toggle-recs')?.addEventListener('click', () => { showAllRecs = !showAllRecs; renderDashboard(); syncAddButtons() })
  root.querySelector('#toggle-cats')?.addEventListener('click', () => { showAllCats = !showAllCats; renderDashboard(); syncAddButtons() })
  root.querySelector('#go-rec')?.addEventListener('click', () => {
    const smooth = !(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches)
    root.querySelector('.sec-head')?.scrollIntoView({ behavior: smooth ? 'smooth' : 'auto', block: 'start' })
  })
  root.querySelector('#go-dup')?.addEventListener('click', () => ctx.navigate('#/duplicates'))
  root.querySelector('#all-errors')?.addEventListener('click', () => showAllErrors(errs.count))
  root.querySelector('#manage-access')?.addEventListener('click', () => openAccessModal())
  syncAddButtons()
}

function renderState() {
  const st = store.status
  const scanState = st && st.scan && st.scan.state
  if (!st || scanState !== 'done') {
    stepsInitialized = false
    root.innerHTML = onboarding(st)
    wireOnboarding()
    return
  }
  stopAccessPoll()
  ensureTopbarActions()
  if (!dash) {
    root.innerHTML = `<div class="grid cols-4">${'<div class="card skeleton" style="height:118px"></div>'.repeat(4)}</div>`
    return
  }
  renderDashboard()
}

async function load() {
  if (loading) return
  const scanState = store.status && store.status.scan && store.status.scan.state
  if (scanState !== 'done') { renderState(); return }
  loading = true
  try {
    dash = store.dashboard || await store.refreshDashboard()
  } catch (e) {
    root.innerHTML = `<div class="err-box">Impossible de charger le tableau de bord : ${esc(e.message)}</div>`
    loading = false
    return
  }
  loading = false
  renderState()
}

export function render(root_, ctx_) {
  root = root_
  ctx = ctx_
  mounted = true
  dash = null
  showAllRecs = false
  showAllCats = false
  autoScan = false
  accessError = false
  scanBusy = false
  unsubs = []
  unsubs.push(store.on('basket', () => { if (root.querySelector('[data-add-node]')) syncAddButtons() }))
  unsubs.push(store.on('dashboard', (d) => { if (d) { dash = d; if (store.status && store.status.scan && store.status.scan.state === 'done') renderDashboard() } }))
  const scanState = store.status && store.status.scan && store.status.scan.state
  ensureTopbarActions()
  if (scanState === 'done') {
    load()
  } else {
    renderState()
    if (accessMachine(store.status) && !accessSkipped) {
      fetchAccess(true)
      const acc = currentAccess()
      if (acc && acc.running && !accessTimer) startAccessPoll()
    }
  }
  let lastState = scanState
  let lastPhase = store.status && store.status.scan && store.status.scan.phase
  return {
    onStatus(st) {
      const s = st && st.scan ? st.scan.state : 'none'
      const p = st && st.scan ? st.scan.phase : ''
      if (s !== 'done') {
        if (s === 'running' && lastState === 'running') {
          // Same phase or not: only refresh the counters, never rebuild the card.
          if (root.querySelector('#ob-progress-zone')) paintProgress(st)
        } else if (s !== lastState || p !== lastPhase) {
          const acc = currentAccess()
          const stillAsking = s === 'running' && acc && acc.running && !accessSkipped
          if (stillAsking) {
            paintAccess()
          } else if (root.querySelector('#ob-progress-zone') && !pausedOrDone(st)) {
            paintProgress(st)
          } else {
            renderState()
          }
        }
      } else if (lastState !== 'done' || !dash) {
        load()
      }
      lastState = s
      lastPhase = p
    },
    destroy() {
      mounted = false
      stopAccessPoll()
      for (const u of unsubs) u()
    },
  }
}
