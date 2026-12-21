// Journal: historique, corbeille macOS, restauration, suppression définitive.
import { get, post } from '../api.js'
import { store } from '../store.js'
import { esc, fmtBytes, fmtNum, fmtDate, timeAgo, icon, rankBadge, levelBadge, qs, qsa } from '../utils.js'
import { toast, confirmDialog } from '../ui.js'

let root, ctx, unsubs = []
let journal = null
let selected = new Set()
let busy = false
let lastExecState = null

function isRestorable(e) {
  return e.status === 'trashed' && !e.restored_at && !e.deleted_at && !!e.trash_name
}

async function load() {
  try {
    const res = await get('/api/journal')
    journal = res
    // prune selection
    const ok = new Set((journal.entries || []).filter(isRestorable).map((e) => e.id))
    selected = new Set([...selected].filter((id) => ok.has(id)))
    renderView()
  } catch (e) {
    root.innerHTML = `<div class="err-box">Impossible de charger le journal : ${esc(e.message)}</div>`
  }
}

function statusInfo(e) {
  if (e.status === 'restored' || e.restored_at) return ['green', 'Restauré', 'restore']
  if (e.status === 'deleted' || e.deleted_at) return ['gray', 'Supprimé définitivement', 'trash']
  if (e.status === 'trashed') {
    if (e.op === 'command') return ['green', 'Exécutée', 'check']
    return ['blue', 'Dans la corbeille', 'trash']
  }
  if (e.status === 'blocked') return ['orange', 'Bloqué', 'lock']
  if (e.status === 'missing') return ['orange', 'Absent de la corbeille', 'warning']
  if (e.status === 'done') return ['green', 'Exécutée', 'check']
  if (e.status === 'error') return ['red', 'Erreur', 'warning']
  return ['gray', e.status || '—', 'info']
}

function entryHtml(e) {
  const [cls, label, ic] = statusInfo(e)
  const restorable = isRestorable(e)
  const sel = selected.has(e.id)
  const isCommand = e.op === 'command'
  const dateNow = e.ts ? timeAgo(e.ts) : ''
  return `<div class="journal-entry" data-jid="${e.id}">
    <div style="padding-top:2px">${restorable
      ? `<button class="ck ${sel ? 'checked' : ''}" data-jsel="${e.id}" title="Sélectionner" aria-label="Sélectionner"></button>`
      : `<span class="row" style="width:17px;justify-content:center;color:var(--ink-4);display:inline-flex">${icon(isCommand ? 'broom' : ic, 16)}</span>`}</div>
    <div class="j-main">
      <div class="j-name">
        ${isCommand ? '<span class="chip blue">Action contrôlée</span>' : levelBadge(e.rank || '?')}
        <span>${esc(e.name || '—')}</span>
        <span class="chip ${cls}">${icon(ic, 11)} ${esc(label)}</span>
      </div>
      <div class="j-path" title="${esc(e.original_path || '')}">${esc(e.original_path || '')}</div>
      ${e.trash_name && e.status === 'trashed' ? `<div class="j-msg">Dans la corbeille sous : <span class="mono">${esc(e.trash_name)}</span></div>` : ''}
      ${e.message ? `<div class="j-msg">${esc(e.message)}</div>` : ''}
    </div>
    <div class="j-side">
      <div style="text-align:right">
        <div class="num" style="font-weight:650;font-size:12.5px">${e.psize ? fmtBytes(e.psize) : '—'}</div>
        <div class="muted num" style="font-size:10.5px" title="${esc(fmtDate(e.ts))}">${esc(dateNow)}</div>
      </div>
      ${restorable ? `<button class="btn sm" data-jrestore="${e.id}" title="Remettre l’élément à son emplacement d’origine">${icon('restore', 13)} Restaurer</button>` : ''}
    </div>
  </div>`
}

function batchHtml(b) {
  const items = b.entries
  const rest = items.filter(isRestorable)
  const trashed = items.filter((e) => e.status === 'trashed' && e.op !== 'command').length
  const cmds = items.filter((e) => e.op === 'command' && e.status === 'done').length
  const blocked = items.filter((e) => e.status === 'blocked').length
  const errors = items.filter((e) => e.status === 'error').length
  const allSel = rest.length > 0 && rest.every((e) => selected.has(e.id))
  const span = (e) => e.op === 'command' ? 'commande' : 'élément'
  return `<div class="card" style="overflow:hidden">
    <div class="batch-head">
      ${rest.length ? `<button class="ck ${allSel ? 'checked' : ''}" data-jall="${esc(b.batch)}" title="Tout sélectionner dans ce lot" aria-label="Tout sélectionner dans ce lot"></button>` : `<span class="row" style="width:17px">${icon('journal', 15, 'muted')}</span>`}
      <b>Lot ${esc(String(b.batch).slice(0, 8))}</b>
      <span class="muted">· ${esc(fmtDate(b.ts))} · ${esc(timeAgo(b.ts))}</span>
      <span class="spacer"></span>
      <div class="row wrap" style="gap:5px">
        ${trashed ? `<span class="chip blue">${trashed} à la corbeille</span>` : ''}
        ${cmds ? `<span class="chip green">${cmds} action${cmds > 1 ? 's' : ''} exécutée${cmds > 1 ? 's' : ''}</span>` : ''}
        ${blocked ? `<span class="chip orange">${blocked} bloqué${blocked > 1 ? 's' : ''}</span>` : ''}
        ${errors ? `<span class="chip red">${errors} erreur${errors > 1 ? 's' : ''}</span>` : ''}
        ${rest.length ? `<button class="btn sm tinted" data-jrestorebatch="${esc(b.batch)}">${icon('restore', 13)} Tout restaurer (${rest.length})</button>` : ''}
      </div>
    </div>
    ${items.map(entryHtml).join('')}
  </div>`
}

function renderView() {
  if (!journal) return
  const entries = journal.entries || []
  const stats = journal.stats || {}
  const restorable = entries.filter(isRestorable)
  const deletedSpace = entries.filter((e) => e.status === 'deleted').reduce((s, e) => s + (e.psize || 0), 0)
  const trashSpace = restorable.reduce((s, e) => s + (e.psize || 0), 0)

  // group by batch, newest first
  const batches = []
  const map = new Map()
  for (const e of entries) {
    const key = e.batch_id || ('x' + e.id)
    if (!map.has(key)) { map.set(key, { batch: key, ts: e.ts, entries: [] }); batches.push(map.get(key)) }
    map.get(key).entries.push(e)
  }

  root.innerHTML = `
    <div class="stack fade-in">
      <div class="grid cols-4">
        <div class="card kpi"><div class="k-top"><span>À la corbeille (restaurables)</span><span class="k-ico" style="background:#ebefff;color:#2347d9">${icon('trash', 16)}</span></div><div class="k-val num">${fmtNum(stats.restorable || 0)}</div><div class="k-sub">${fmtBytes(trashSpace)} encore occupés jusqu’à suppression définitive</div></div>
        <div class="card kpi"><div class="k-top"><span>Restaurés</span><span class="k-ico" style="background:#e5f4ec;color:#18794e">${icon('restore', 16)}</span></div><div class="k-val num">${fmtNum(stats.restored || 0)}</div><div class="k-sub">remis à leur emplacement d’origine</div></div>
        <div class="card kpi"><div class="k-top"><span>Supprimés définitivement</span><span class="k-ico" style="background:#f1f1f3;color:#636366">${icon('broom', 16)}</span></div><div class="k-val num">${fmtNum(stats.deleted || 0)}</div><div class="k-sub">${fmtBytes(deletedSpace)} libérés sur le disque</div></div>
        <div class="card kpi"><div class="k-top"><span>Bloqués / erreurs</span><span class="k-ico" style="background:#fdf0dc;color:#a65f00">${icon('shield', 16)}</span></div><div class="k-val num">${fmtNum((stats.blocked || 0) + (stats.error || 0))}</div><div class="k-sub">refusés par les vérifications de sécurité</div></div>
      </div>
      <div class="info-box">${icon('info', 16)}<div>
        <b>Comment fonctionne le nettoyage :</b> les éléments confirmés sont d’abord <b>déplacés vers la corbeille</b> — ils restent restaurables ici tant que la corbeille n’est pas vidée. Ils continuent d’occuper de l’espace disque jusque-là. La <b>suppression définitive</b> (irréversible) libère réellement l’espace ; elle exige une confirmation supplémentaire.
      </div></div>
      ${restorable.length ? `<div class="card card-pad" id="journal-actionbar" style="display:none;position:sticky;top:0;z-index:5">
        <div class="row wrap" style="gap:8px">
          <b id="jsel-count">0 sélectionné</b>
          <span class="spacer"></span>
          <button class="btn" id="jsel-restore">${icon('restore', 14)} Restaurer la sélection</button>
          <button class="btn danger" id="jsel-purge">${icon('trash', 14)} Supprimer définitivement la sélection…</button>
          <button class="btn ghost sm" id="jsel-clear">Tout désélectionner</button>
        </div>
      </div>` : ''}
      <div id="journal-batches" class="stack">
        ${batches.length ? batches.map(batchHtml).join('') : `<div class="card empty-state"><div class="e-ico">${icon('journal', 28)}</div><h3>Aucune opération enregistrée</h3><p>Les nettoyages que vous confirmerez depuis le panier apparaîtront ici, avec le détail de chaque opération et la possibilité de restaurer les éléments mis à la corbeille.</p><button class="btn primary" id="j-go-basket">${icon('basket', 14)} Ouvrir le panier</button></div>`}
      </div>
    </div>`

  qs('#j-go-basket', root)?.addEventListener('click', () => ctx.navigate('#/basket'))
  updateSelectionBar()
}

function updateSelectionBar() {
  const bar = qs('#journal-actionbar', root)
  if (!bar) return
  const n = selected.size
  bar.style.display = n ? '' : 'none'
  const c = qs('#jsel-count', root)
  if (c) c.textContent = `${n} élément${n > 1 ? 's' : ''} sélectionné${n > 1 ? 's' : ''}`
}

function refreshSelectionUi() {
  qsa('[data-jsel]', root).forEach((b) => b.classList.toggle('checked', selected.has(Number(b.dataset.jsel))))
  qsa('[data-jall]', root).forEach((b) => {
    const batch = b.dataset.jall
    const entries = (journal.entries || []).filter((e) => e.batch_id === batch && isRestorable(e))
    b.classList.toggle('checked', entries.length > 0 && entries.every((e) => selected.has(e.id)))
  })
  updateSelectionBar()
}

async function restoreIds(ids) {
  if (busy || !ids.length) return
  busy = true
  try {
    const res = await post('/api/journal/restore', { ids })
    const out = res.results || []
    const ok = out.filter((r) => r.ok).length
    const ko = out.filter((r) => !r.ok)
    if (ok) toast(`${ok} élément${ok > 1 ? 's' : ''} restauré${ok > 1 ? 's' : ''} à leur emplacement d’origine.`, 'success')
    if (ko.length) toast(ko.length === 1 ? ko[0].message : `${ko.length} éléments non restaurés : ${ko[0].message}`, 'error', 5200)
    selected = new Set()
    await load()
    store.refreshStatus()
    store.refreshDashboard(true).catch(() => {})
  } catch (e) { toast(e.message, 'error') }
  busy = false
}

async function purgeIds(ids) {
  if (busy || !ids.length) return
  const entries = (journal.entries || []).filter((e) => ids.includes(e.id))
  const size = entries.reduce((s, e) => s + (e.psize || 0), 0)
  const ok = await confirmDialog({
    title: 'Suppression définitive — irréversible',
    html: `Vous allez supprimer <b>définitivement</b> ${ids.length} élément${ids.length > 1 ? 's' : ''} (${fmtBytes(size)}) de la corbeille.<br><br>
      <b>Cette opération est irréversible :</b> aucun retour en arrière ni restauration n’est possible. L’espace disque sera réellement libéré.<br><br>
      Pour confirmer, saisissez <b>SUPPRIMER</b> ci-dessous.`,
    confirmLabel: 'Supprimer définitivement',
    danger: true,
    requireText: 'SUPPRIMER',
  })
  if (!ok) return
  busy = true
  try {
    const res = await post('/api/journal/purge', { ids, confirm: 'PURGE-IRREVERSIBLE' })
    const out = res.results || []
    const okN = out.filter((r) => r.ok).length
    const ko = out.filter((r) => !r.ok)
    if (okN) toast(`${okN} élément${okN > 1 ? 's' : ''} supprimé${okN > 1 ? 's' : ''} définitivement. Espace libéré.`, 'success')
    if (ko.length) toast(ko.length === 1 ? ko[0].message : `${ko.length} éléments non supprimés : ${ko[0].message}`, 'error', 5200)
    selected = new Set()
    await load()
    store.refreshStatus()
    store.refreshDashboard(true).catch(() => {})
  } catch (e) { toast(e.message, 'error') }
  busy = false
}

function onClick(e) {
  const jsel = e.target.closest('[data-jsel]')
  if (jsel) {
    const id = Number(jsel.dataset.jsel)
    if (selected.has(id)) selected.delete(id); else selected.add(id)
    refreshSelectionUi()
    return
  }
  const jall = e.target.closest('[data-jall]')
  if (jall) {
    const batch = jall.dataset.jall
    const entries = (journal.entries || []).filter((x) => x.batch_id === batch && isRestorable(x))
    const all = entries.length > 0 && entries.every((x) => selected.has(x.id))
    if (all) entries.forEach((x) => selected.delete(x.id))
    else entries.forEach((x) => selected.add(x.id))
    refreshSelectionUi()
    return
  }
  const r1 = e.target.closest('[data-jrestore]')
  if (r1) { restoreIds([Number(r1.dataset.jrestore)]); return }
  const rb = e.target.closest('[data-jrestorebatch]')
  if (rb) {
    const ids = (journal.entries || []).filter((x) => x.batch_id === rb.dataset.jrestorebatch && isRestorable(x)).map((x) => x.id)
    restoreIds(ids)
    return
  }
  if (e.target.closest('#jsel-restore')) { restoreIds([...selected]); return }
  if (e.target.closest('#jsel-purge')) { purgeIds([...selected]); return }
  if (e.target.closest('#jsel-clear')) { selected = new Set(); refreshSelectionUi() }
}

export function render(root_, ctx_) {
  root = root_
  ctx = ctx_
  selected = new Set()
  busy = false
  root.innerHTML = `<div class="loading-row">Chargement du journal…</div>`
  root.addEventListener('click', onClick)
  ctx.actionsEl.innerHTML = `<button class="btn sm" id="journal-refresh">${icon('refresh', 14)} Actualiser</button>`
  qs('#journal-refresh', ctx.actionsEl).onclick = () => load()
  load()
  lastExecState = store.status && store.status.execute ? store.status.execute.state : null
  unsubs = []
  return {
    onStatus(st) {
      const s = st && st.execute ? st.execute.state : null
      if (s === 'done' && lastExecState !== 'done' && s !== lastExecState) load()
      if (lastExecState === 'running' && s !== 'running') load()
      lastExecState = s
    },
    destroy() {
      root.removeEventListener('click', onClick)
      for (const u of unsubs) u()
    },
  }
}
