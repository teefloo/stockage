// Panier: simulation, conséquences, retrait, confirmation par maintien, exécution.
import { get, post } from '../api.js'
import { store } from '../store.js'
import { esc, fmtBytes, fmtNum, fmtDate, timeAgo, icon, rankBadge, levelBadge, catDot, RANKS, LEVELS, CATEGORY_LABELS, qs, qsa } from '../utils.js'
import { toast, confirmDialog, attachHold, openModal, closeModal } from '../ui.js'

const RISK_CLS = { 'très faible': 'tres-faible', 'faible': 'faible', 'modéré': 'modere', 'élevé': 'eleve', 'aucun': 'aucun' }
let root, ctx, unsubs = []
let execState = { state: 'idle' }
let execBusy = false
let lastSig = null
let busyRemove = false

function sleep(ms) { return new Promise((r) => setTimeout(r, ms)) }

function summaryDefault() {
  return { selected: 0, effective: 0, blocked: 0, covered: 0, recoverable: 0, by_rank: {}, risk: 'aucun', consequences: [], warnings: [] }
}

function statusChip(it) {
  if (it.status === 'ok') return `<span class="chip green">${icon('check', 11)} Prêt</span>`
  if (it.status === 'warning') return `<span class="chip orange">${icon('warning', 11)} Avertissement</span>`
  if (it.status === 'stale') return `<span class="chip gray">Obsolète</span>`
  return `<span class="chip red">${icon('lock', 11)} Bloqué</span>`
}

function itemHtml(it) {
  const isAction = it.type === 'action'
  const covered = !!it.covered_by
  const blocked = it.status === 'blocked' || it.status === 'stale'
  const reasons = it.reasons || []
  const desc = isAction ? (it.description || '') : ''
  const det = isAction && it.details ? it.details : null
  let extra = ''
  if (isAction && det) {
    const lines = det.sample || det.formulas || []
    if (lines.length) extra = `<div class="bi-path" style="margin-top:4px;font-family:var(--mono);font-size:10.5px;color:var(--ink-3)">${lines.slice(0, 4).map(esc).join('<br>')}</div>`
  }
  return `<div class="basket-item ${blocked ? 'blocked' : ''} ${covered ? 'covered' : ''}" data-key="${esc(it.key)}">
    <div class="bi-main">
      <div class="bi-name">
        ${isAction ? `<span class="chip blue">Action contrôlée</span>` : levelBadge(it.rank, true)}
        <span>${esc(it.name || (isAction ? 'Action' : 'Élément'))}</span>
        ${statusChip(it)}
        ${covered ? `<span class="chip gray" title="Compté dans « ${esc(it.covered_by_name || '')} »">Inclus dans « ${esc(it.covered_by_name || 'parent')} »</span>` : ''}
        ${it.needs_unlock ? `<span class="chip red">Déverrouillage requis</span>` : ''}
        ${!isAction && it.protect === 1 && it.unlock ? `<span class="chip orange" title="Rang D : ajouté après déverrouillage explicite">Verrouillé · déverrouillé</span>` : ''}
      </div>
      <div class="bi-path" title="${esc(it.path || '')}">${esc(it.path || '')}</div>
      ${desc ? `<div class="bi-reason info">${icon('info', 13)}<span>${esc(desc)}</span></div>` : ''}
      ${extra}
      ${reasons.map((r) => `<div class="bi-reason ${blocked ? 'block' : 'warn'}">${icon(blocked ? 'lock' : 'warning', 13)}<span>${esc(r)}</span></div>`).join('')}
      ${it.type === 'node' && it.kind === 1 && !covered && !blocked && it.files ? `<div class="muted" style="font-size:11px;margin-top:5px">Dossier : ${fmtNum(it.files)} fichier(s) — s’applique à tout son contenu.</div>` : ''}
    </div>
    <div class="bi-side">
      <div class="num" style="font-weight:700;font-size:14px" title="${covered ? 'Non compté : déjà inclus dans un dossier parent sélectionné' : 'Estimation de l’espace récupérable'}">${covered ? '<span class="muted" style="font-weight:500;font-size:12px">non compté</span>' : fmtBytes(it.psize)}</div>
      ${it.type === 'node' && !isNaN(it.basket_id) ? `<button class="btn sm ghost icon-only" data-reveal-node="${it.node_id}" title="Ouvrir l’emplacement" ${it.node_id == null ? 'disabled' : ''}>${icon('external', 14)}</button>` : ''}
      ${it.protect === 1 && !blocked && it.type === 'node' && it.unlock && it.needs_unlock === false ? `<button class="btn sm ghost" data-lock="${it.basket_id}" title="Reverrouiller cet élément (il faudra un nouveau déverrouillage explicite)">${icon('lock', 13)} Verrouiller</button>` : ''}
      ${it.needs_unlock ? `<button class="btn sm danger" data-unlock="${it.basket_id}">${icon('unlock', 13)} Déverrouiller</button>` : ''}
      <button class="btn sm ghost" data-remove="${it.basket_id}" title="Retirer du panier">${icon('x', 14)} Retirer</button>
    </div>
  </div>`
}

function renderItems() {
  const host = qs('#basket-items', root)
  if (!host) return
  const b = store.basket
  const items = (b && b.items) || []
  if (!items.length) {
    host.innerHTML = `<div class="empty-state">
      <div class="e-ico">${icon('basket', 28)}</div>
      <h3>Votre panier est vide</h3>
      <p>Ajoutez des éléments depuis le tableau de bord, l’explorateur, les applications ou les doublons. Rien n’est supprimé avant la confirmation finale par maintien du bouton.</p>
      <div class="row" style="justify-content:center;gap:8px">
        <button class="btn primary" id="bk-explore">${icon('tree', 14)} Explorer le stockage</button>
        <button class="btn" id="bk-dash">${icon('sparkles', 14)} Voir les recommandations</button>
      </div>
    </div>`
    qs('#bk-explore', host).onclick = () => ctx.navigate('#/explorer')
    qs('#bk-dash', host).onclick = () => ctx.navigate('#/dashboard')
    return
  }
  host.innerHTML = items.map(itemHtml).join('')
}

function renderSummary() {
  const host = qs('#basket-summary', root)
  if (!host) return
  const b = store.basket
  const sum = (b && b.summary) || summaryDefault()
  const items = (b && b.items) || []
  const risk = sum.risk || 'aucun'
  const riskCls = RISK_CLS[risk] || 'aucun'
  const running = execState.state === 'running'
  const effective = sum.effective || 0
  const canExecute = effective > 0 && !running && !execBusy
  const byLevel = sum.by_level || {}
  const rankRows = LEVELS.filter((l) => byLevel[l.key]).map((l) => {
    const d = byLevel[l.key]
    return `<div class="summary-row"><span class="row" style="gap:6px">${levelBadge((l.ranks || ['?'])[0])}<span class="muted">${d.count} élément${d.count > 1 ? 's' : ''}</span></span><span class="v num">${fmtBytes(d.psize)}</span></div>`
  }).join('')

  let execHtml = ''
  if (running) {
    const p = execState.progress || {}
    const idx = p.index != null ? p.index + 1 : 0
    const tot = p.total || effective
    const pctv = tot ? Math.min(100, (idx / tot) * 100) : 0
    execHtml = `<div class="info-box" style="margin-top:12px;flex-direction:column;gap:6px" id="exec-progress">
      <div class="row" style="width:100%"><b>${icon('refresh', 14)} Nettoyage en cours…</b><span class="spacer"></span><span class="num muted">${idx}/${tot}</span></div>
      <div class="progress" style="margin:2px 0"><span style="width:${pctv.toFixed(1)}%"></span></div>
      <div class="mono muted" style="font-size:11px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%">${esc(p.current || p.name || 'Vérification des chemins et des risques…')}</div>
    </div>`
  } else if (execState.state === 'error') {
    execHtml = `<div class="err-box" style="margin-top:12px">${icon('warning', 14)} <b>Nettoyage non exécuté.</b><br>${esc(execState.error || 'Erreur inconnue')}<div style="margin-top:8px"><button class="btn sm" id="exec-resim">${icon('refresh', 13)} Relancer la simulation</button></div></div>`
    setTimeout(() => {
      const btn = qs('#exec-resim', host)
      if (btn) btn.onclick = async () => { execState = { state: 'idle' }; await store.refreshBasket(); toast('Simulation actualisée.') }
    }, 0)
  } else if (execState.state === 'done' && execState.result) {
    const r = execState.result
    const res = r.results || []
    const trashed = res.filter((x) => x.status === 'trashed')
    const others = res.filter((x) => x.status !== 'trashed')
    execHtml = `<div class="hold-result ${r.errors ? 'error' : ''}" style="margin-top:12px" id="exec-result">
      <div class="row" style="gap:7px;margin-bottom:6px"><b>${icon(r.errors ? 'warning' : 'check', 16)} Nettoyage terminé</b></div>
      <div style="font-size:12px">
        <b>${r.trashed || 0}</b> élément(s) déplacé(s) vers la corbeille${r.commands_ok ? ` · <b>${r.commands_ok}</b> action(s) exécutée(s)` : ''}${r.blocked ? ` · <b>${r.blocked}</b> bloqué(s)` : ''}${r.errors ? ` · <b>${r.errors}</b> erreur(s)` : ''}.
      </div>
      <div style="margin-top:8px;max-height:170px;overflow:auto;font-size:11.5px">
        ${res.slice(0, 40).map((x) => `<div class="row" style="gap:6px;align-items:flex-start;padding:3px 0">
          <span style="color:${x.status === 'trashed' || x.status === 'done' ? '#1f9d55' : '#c9342b'};display:inline-flex;margin-top:1px">${icon(x.status === 'trashed' || x.status === 'done' ? 'check' : 'warning', 12)}</span>
          <div style="min-width:0;flex:1"><b>${esc(x.name)}</b><div class="muted" style="font-size:10.5px;word-break:break-all">${esc(x.message || '')}</div></div>
        </div>`).join('')}
        ${res.length > 40 ? `<div class="muted">… et ${res.length - 40} autres — voir le journal</div>` : ''}
      </div>
      <div class="row" style="margin-top:10px;gap:6px;flex-wrap:wrap">
        <button class="btn sm primary" id="exec-journal">${icon('journal', 13)} Voir le journal & restaurer</button>
        <button class="btn sm" id="exec-dismiss">Continuer</button>
      </div>
    </div>`
    setTimeout(() => {
      qs('#exec-journal', host)?.addEventListener('click', () => ctx.navigate('#/journal'))
      qs('#exec-dismiss', host)?.addEventListener('click', () => { execState = { state: 'idle' }; renderSummary() })
    }, 0)
  }

  host.innerHTML = `
    <div class="row" style="justify-content:space-between"><h3 style="font-size:14px">Récapitulatif</h3><span class="chip gray">Simulation en direct</span></div>
    <div class="s-big num" style="margin-top:10px">${fmtBytes(sum.recoverable || 0)}</div>
    <div class="muted" style="font-size:12px">estimation de l’espace récupérable${sum.covered ? ' · sans double comptage' : ''}</div>
    <div class="divider"></div>
    <div class="summary-row"><span class="k">Éléments sélectionnés</span><span class="v num">${fmtNum(sum.selected || 0)}</span></div>
    <div class="summary-row"><span class="k">Opérations effectives</span><span class="v num">${fmtNum(sum.effective || 0)}</span></div>
    ${sum.covered ? `<div class="summary-row"><span class="k">Inclus dans un parent (non comptés)</span><span class="v num">${fmtNum(sum.covered)}</span></div>` : ''}
    ${sum.blocked ? `<div class="summary-row"><span class="k" style="color:#c9342b">Bloqués ou obsolètes</span><span class="v num" style="color:#c9342b">${fmtNum(sum.blocked)}</span></div>` : ''}
    <div class="summary-row"><span class="k">Niveau de risque</span><span class="risk-badge ${riskCls}">${esc(risk)}</span></div>
    ${rankRows ? `<div class="divider"></div>${rankRows}` : ''}
    ${(sum.consequences && sum.consequences.length) ? `<div class="divider"></div>
      <div style="font-size:12px;font-weight:650;margin-bottom:2px">Conséquences potentielles</div>
      <ul class="cons-list">${sum.consequences.slice(0, 7).map((c) => `<li>${esc(c)}</li>`).join('')}</ul>` : ''}
    ${(sum.warnings && sum.warnings.length) ? `<div class="divider"></div>
      <div class="warn-box" style="font-size:11.5px;flex-direction:column;gap:4px">${sum.warnings.slice(0, 4).map((w) => `<div class="row" style="gap:6px;align-items:flex-start">${icon('warning', 13)}<span>${esc(w)}</span></div>`).join('')}</div>` : ''}
    <div class="divider"></div>
    <button class="hold-btn" id="hold-btn" ${canExecute ? '' : 'disabled'} aria-label="Maintenir pour exécuter le nettoyage">
      <span class="hold-fill"></span>
      <span class="hold-label">${icon('hold', 16)} ${running ? 'Nettoyage en cours…' : canExecute ? `Maintenir pour exécuter · ${fmtBytes(sum.recoverable || 0)}` : (effective ? 'Vérification…' : 'Panier vide')}</span>
    </button>
    <div class="muted" style="font-size:11px;margin-top:8px;line-height:1.5;text-align:center">
      ${canExecute ? 'Maintenez le bouton enfoncé 2 secondes. Les éléments seront <b>déplacés vers la corbeille</b> (restaurables depuis le Journal), pas effacés définitivement. Les chemins, tailles et risques sont revérifiés juste avant chaque opération.' : effective ? '' : (items.length ? 'Aucune opération exécutable : retirez ou débloquez les éléments.' : 'Ajoutez des éléments pour préparer un nettoyage.')}
    </div>
    ${execHtml}
    <div class="row" style="margin-top:12px;gap:6px;justify-content:center">
      <button class="btn sm ghost" id="bk-refresh" ${running ? 'disabled' : ''}>${icon('refresh', 13)} Actualiser la simulation</button>
      <button class="btn sm ghost" id="bk-clear" ${items.length && !running ? '' : 'disabled'} style="color:#c9342b">${icon('trash', 13)} Vider le panier</button>
    </div>
    <div class="muted" style="font-size:10.5px;margin-top:8px;text-align:center">
      ${b && b.token ? `Jeton de simulation ${esc(String(b.token).slice(0, 8))}… · valable 15 min` : 'Aucun jeton de simulation actif'}
      ${items.length ? ' · toute modification du panier invalide la simulation précédente' : ''}
    </div>`

  qs('#bk-refresh', host).onclick = async () => { await store.refreshBasket(); toast('Simulation actualisée.', 'success') }
  qs('#bk-clear', host).onclick = async () => {
    const ok = await confirmDialog({ title: 'Vider le panier ?', html: 'Tous les éléments sélectionnés seront retirés du panier. Aucun fichier n’est supprimé.', confirmLabel: 'Vider le panier', danger: true })
    if (!ok) return
    try { await store.clearBasket(); toast('Panier vidé.') } catch (e) { toast(e.message, 'error') }
  }
  const btn = qs('#hold-btn', host)
  if (btn && canExecute) {
    attachHold(btn, {
      duration: 2000,
      onStart: () => {},
      onCancel: () => {},
      onComplete: () => execute(),
    })
  }
}

function updateExecProgress() {
  const p = execState.progress || {}
  const box = qs('#exec-progress', root)
  if (!box) { renderSummary(); return }
  const effective = (store.basket && store.basket.summary && store.basket.summary.effective) || p.total || 0
  const idx = p.index != null ? p.index + 1 : 0
  const tot = p.total || effective
  const pctv = tot ? Math.min(100, (idx / tot) * 100) : 0
  box.innerHTML = `<div class="row" style="width:100%"><b>${icon('refresh', 14)} Nettoyage en cours…</b><span class="spacer"></span><span class="num muted">${idx}/${tot}</span></div>
    <div class="progress" style="margin:2px 0"><span style="width:${pctv.toFixed(1)}%"></span></div>
    <div class="mono muted" style="font-size:11px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%">${esc(p.current || p.name || 'Vérification des chemins et des risques…')}</div>`
}

async function execute() {
  if (execBusy) return
  const b = store.basket
  const token = b && b.token
  if (!token) { toast('Jeton de simulation manquant : actualisez la simulation.', 'error'); return }
  execBusy = true
  execState = { state: 'running', progress: { index: 0, total: b.summary.effective || 0, current: 'Vérification…' } }
  renderSummary()
  try {
    await post('/api/basket/execute', { token, confirm: 'HOLD-CONFIRM' })
  } catch (e) {
    execBusy = false
    execState = { state: 'error', error: e.message }
    renderSummary()
    renderItems()
    return
  }
  pollExec()
}

async function pollExec() {
  for (;;) {
    await sleep(650)
    let ex
    try { ex = await get('/api/execute/status') } catch (e) { continue }
    if (ex.state === 'running') {
      execState = { state: 'running', progress: ex.progress || execState.progress }
      updateExecProgress()
      continue
    }
    if (ex.state === 'done') {
      execBusy = false
      execState = { state: 'done', result: ex.result }
      try { await store.refreshBasket() } catch (e) { /* ignore */ }
      store.refreshStatus()
      store.refreshDashboard(true).catch(() => {})
      renderItems()
      renderSummary()
      const r = ex.result
      if (r && (r.errors || r.blocked)) toast(`Nettoyage terminé avec ${r.errors || 0} erreur(s) et ${r.blocked || 0} élément(s) bloqué(s). Voir le journal.`, '')
      else       if (r) toast(`Nettoyage terminé : ${r.trashed || 0} élément(s) déplacé(s) vers la corbeille. L’espace sera libéré après vidage de la corbeille.`, 'success')
      return
    }
    if (ex.state === 'error') {
      execBusy = false
      execState = { state: 'error', error: ex.error || 'Erreur inconnue' }
      try { await store.refreshBasket() } catch (e) { /* ignore */ }
      renderItems()
      renderSummary()
      return
    }
  }
}

async function onItemsClick(e) {
  const rm = e.target.closest('[data-remove]')
  if (rm) {
    if (busyRemove) return
    busyRemove = true
    try {
      const bid = Number(rm.dataset.remove)
      await store.removeBasket({ basket_ids: [bid] })
    } catch (err) { toast(err.message, 'error') }
    busyRemove = false
    return
  }
  const lock = e.target.closest('[data-lock]')
  if (lock) {
    try {
      const ok = await confirmDialog({ title: 'Reverrouiller cet élément ?', html: 'Il ne pourra plus être supprimé tant que vous ne l’aurez pas déverrouillé à nouveau explicitement.', confirmLabel: 'Reverrouiller' })
      if (!ok) return
      await post('/api/basket/unlock', { basket_id: Number(lock.dataset.lock), unlock: false })
      await store.refreshBasket()
    } catch (err) { toast(err.message, 'error') }
    return
  }
  const unlock = e.target.closest('[data-unlock]')
  if (unlock) {
    const key = [...(root.querySelectorAll('.basket-item'))].find((el) => el.querySelector('[data-unlock]') === unlock)?.dataset.key
    const it = store.basketItems().find((x) => x.key === key)
    const ok = await confirmDialog({
      title: `Déverrouiller « ${it ? it.name : 'cet élément'} » ?`,
      html: `Cet élément est classé <b>À conserver</b> (risque élevé de suppression). Le déverrouillage est explicite et sera journalisé lors de l’exécution.<br><br>Vérifiez les conséquences dans le récapitulatif avant de confirmer le nettoyage.`,
      confirmLabel: 'Déverrouiller',
      danger: true,
    })
    if (!ok) return
    try {
      await post('/api/basket/unlock', { basket_id: Number(unlock.dataset.unlock), unlock: true })
      await store.refreshBasket()
    } catch (err) { toast(err.message, 'error') }
  }
}

export function render(root_, ctx_) {
  root = root_
  ctx = ctx_
  execState = { state: 'idle' }
  execBusy = false
  root.innerHTML = `
    <div class="basket-grid fade-in">
      <div class="card" style="overflow:hidden">
        <div class="pane-head" style="background:rgba(250,250,252,.9)">
          ${icon('basket', 16, 'muted')}<h3>Éléments du panier</h3>
          <span class="spacer"></span>
          <div class="row wrap" id="basket-chips" style="gap:5px;font-size:11px"></div>
        </div>
        <div id="basket-items"><div class="loading-row">Simulation du panier…</div></div>
      </div>
      <div class="card summary-card" id="basket-summary"><div class="loading-row">Calcul de la simulation…</div></div>
    </div>`
  qs('#basket-items', root).addEventListener('click', onItemsClick)

  const updateChips = () => {
    const s = (store.basket && store.basket.summary) || summaryDefault()
    const el = qs('#basket-chips', root)
    if (!el) return
    el.innerHTML = `<span class="chip gray">${fmtNum(s.selected || 0)} sélectionné${(s.selected || 0) > 1 ? 's' : ''}</span>
      <span class="chip blue">${fmtNum(s.effective || 0)} effectif${(s.effective || 0) > 1 ? 's' : ''}</span>
      ${s.covered ? `<span class="chip gray">${fmtNum(s.covered)} inclus</span>` : ''}
      ${s.blocked ? `<span class="chip red">${fmtNum(s.blocked)} bloqué${s.blocked > 1 ? 's' : ''}</span>` : ''}`
  }

  renderItems()
  renderSummary()
  updateChips()
  unsubs = []
  unsubs.push(store.on('basket', () => {
    renderItems()
    renderSummary()
    updateChips()
  }))
  store.refreshBasket()
  return {
    onStatus(st) {
      // If an execution started elsewhere / after reload, reflect it.
      const ex = st && st.execute
      if (ex && ex.state === 'running' && !execBusy) {
        execBusy = true
        execState = { state: 'running', progress: ex.progress || {} }
        renderSummary()
        pollExec()
      }
    },
    destroy() {
      for (const u of unsubs) u()
    },
  }
}
