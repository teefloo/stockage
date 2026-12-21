// Explorateur: arborescence, liste, recherche instantanée, filtres, treemap, inspecteur.
import { get } from '../api.js'
import { store } from '../store.js'
import {
  esc, fmtBytes, fmtNum, fmtDate, fmtDateShort, timeAgo, icon, rankBadge, levelBadge, catDot, kindGlyph,
  RANKS, LEVELS, LEVEL_BY_KEY, CATEGORY_COLORS, CATEGORY_LABELS, shortPath, parentPath, baseName, debounce, qs, qsa,
} from '../utils.js'
import { toast, confirmDialog } from '../ui.js'

const FLAG_APP = 256
const A = {}          // refs
let ctx = null, unsubs = []
let treeKids = new Map()      // parentId -> children[]
let expanded = new Set()
let rowMap = new Map()
let searchSeq = 0
const state = {
  parentId: 1,
  chain: [],
  listing: null,
  results: null,
  selectedId: null,
  detail: null,
  sort: 'psize',
  view: 'list',
  showHidden: true,
  search: '',
  filters: { min: '', max: '', category: '', level: new Set(), kind: '', age: '', selectable: '' },
  tm: null,
}

function labelOf(n) {
  return (n.rule && n.rule.label) || n.label || n.rule || ''
}
function summaryOf(n) {
  return (n.rule && n.rule.summary) || n.summary || ''
}
function isAppNode(n) {
  return (n.flags & FLAG_APP) !== 0 || (n.name || '').endsWith('.app')
}
function isDir(n) {
  return n.kind === 1
}

// ------------------------------------------------------------------ checks
function ckState(n) {
  const inB = store.isInBasket(n.id)
  if (inB) return n.protect ? 'checked locked' : 'checked'
  if (isDir(n) && store.hasSelectedDescendant(n.path)) return 'indeterminate'
  if (n.protect === 2 || n.rank === 'F') return 'disabled'
  if (n.protect === 1) return 'locked'
  return ''
}
function ckTitle(n) {
  const inB = store.isInBasket(n.id)
  if (inB) return 'Dans le panier — cliquer pour retirer'
  if (n.protect === 2 || n.rank === 'F') return 'Protégé (rang F) : ne peut jamais être supprimé'
  if (isDir(n) && store.hasSelectedDescendant(n.path)) return 'Contient des éléments déjà dans le panier — cliquer pour ajouter le dossier entier'
  if (n.protect === 1) return `Verrouillé (rang ${n.rank}) : déverrouillage explicite requis pour ajouter au panier`
  return 'Ajouter au panier'
}

async function toggleNode(n) {
  if (!n) return
  if (store.isInBasket(n.id)) {
    try { await store.removeBasket({ node_ids: [n.id] }) } catch (e) { toast(e.message, 'error') }
    return
  }
  if (n.protect === 2 || n.rank === 'F') {
    toast('Élément protégé (rang F) : il ne peut pas être supprimé.', 'error')
    return
  }
  if (n.protect === 1) {
    const ok = await confirmDialog({
      title: `Déverrouiller « ${n.name || 'cet élément'} » ?`,
      html: `Cet élément est classé <b>${esc((RANKS[n.rank] || {}).long || '')}</b> (détail technique : rang ${esc(n.rank)}).<br>
        <b>${esc(labelOf(n))}</b><br>${esc(summaryOf(n))}<br><br>
        Il sera ajouté au panier avec un avertissement de risque. Rien n’est supprimé avant la confirmation finale par maintien du bouton.`,
      confirmLabel: 'Déverrouiller et ajouter',
      danger: true,
    })
    if (!ok) return
    try { await store.addNodes([n.id], { unlock: true }) } catch (e) { toast(e.message, 'error') }
    return
  }
  try { await store.addNodes([n.id]) } catch (e) { toast(e.message, 'error') }
}

// -------------------------------------------------------------------- tree
async function loadTreeChildren(pid) {
  if (treeKids.has(pid)) return treeKids.get(pid)
  try {
    const data = await get(`/api/tree?parent=${pid}&sort=size&limit=80`)
    const kids = (data.children || []).filter((c) => c.kind === 1)
    treeKids.set(pid, kids)
    return kids
  } catch (e) {
    treeKids.set(pid, [])
    return []
  }
}

function treeNodeHtml(n, depth) {
  if (n.kind !== 1) return ''
  const exp = expanded.has(n.id)
  const kids = treeKids.get(n.id)
  const active = state.parentId === n.id
  const hasKids = n.expandable !== false && (kids === undefined || kids.length > 0)
  let html = `<div class="tree-item ${active ? 'active' : ''}" data-tree-id="${n.id}" style="padding-left:${6 + depth * 12}px" title="${esc(n.path || n.name)}">
    <button class="tw ${hasKids ? '' : 'empty'}" data-tree-toggle="${n.id}">${icon(exp ? 'chevronDown' : 'chevronRight', 12)}</button>
    ${icon(isAppNode(n) ? 'app' : 'folder', 14, 't-ico')}
    <span class="tname">${esc(n.name || 'Stockage')}</span>
    <span class="tsize num">${fmtBytes(n.psize, 0)}</span>
  </div>`
  if (exp && kids) {
    html += `<div class="tree-children">${kids.map((k) => treeNodeHtml(k, depth + 1)).join('')}</div>`
  }
  return html
}

function renderTree() {
  const rootKids = treeKids.get(1) || []
  const rootNode = { id: 1, name: 'Stockage', kind: 1, psize: state.listing && state.listing.parent && state.parentId === 1 ? state.listing.parent.psize : (store.dashboard && store.dashboard.scanned ? store.dashboard.scanned.psize : 0), expandable: rootKids.length > 0, path: '/' }
  A.tree.innerHTML = treeNodeHtml(rootNode, 0)
}

A.onTreeClick = async (e) => {
  const tog = e.target.closest('[data-tree-toggle]')
  if (tog) {
    e.stopPropagation()
    const id = Number(tog.dataset.treeToggle)
    if (expanded.has(id)) expanded.delete(id)
    else { expanded.add(id); await loadTreeChildren(id) }
    renderTree()
    return
  }
  const item = e.target.closest('[data-tree-id]')
  if (item) {
    const id = Number(item.dataset.treeId)
    if (id === state.parentId && !isSearchMode()) return
    openFolder(id)
  }
}

// ------------------------------------------------------------- search mode
function isSearchMode() {
  const f = state.filters
  return !!(state.search.trim() || f.min !== '' || f.max !== '' || f.category || f.level.size || f.kind || f.age || f.selectable)
}

function buildSearchParams() {
  const p = new URLSearchParams()
  if (state.search.trim()) p.set('q', state.search.trim())
  const f = state.filters
  if (f.min !== '') p.set('min_size_mb', f.min)
  if (f.max !== '') p.set('max_size_mb', f.max)
  if (f.category) p.set('category', f.category)
  if (f.level.size) p.set('level', [...f.level].join(','))
  if (f.kind) p.set('kind', f.kind)
  if (f.age === 'recent30') p.set('modified_within_days', '30')
  else if (f.age === 'old90') p.set('modified_older_days', '90')
  else if (f.age === 'old365') p.set('modified_older_days', '365')
  else if (f.age === 'old730') p.set('modified_older_days', '730')
  if (f.selectable === '1') p.set('selectable', '1')
  else if (f.selectable === '0') p.set('selectable', '0')
  if (!state.showHidden) p.set('hidden', '0')
  p.set('sort', state.sort)
  p.set('limit', '250')
  return p
}

function setFilterBarVisibility() {
  if (!A.filters) return
  // Always visible: it is a central feature. Update active chip count in footer only.
}

async function runSearch() {
  if (!isSearchMode()) { await loadListing(); return }
  if (state.view === 'treemap') { state.view = 'list'; syncViewSeg() }
  const seq = ++searchSeq
  A.listBody.innerHTML = `<div class="loading-row">Recherche…</div>`
  setFoot('Recherche en cours…')
  try {
    const res = await get('/api/search?' + buildSearchParams().toString())
    if (seq !== searchSeq) return
    state.results = res
    renderRows()
  } catch (e) {
    if (seq === searchSeq) A.listBody.innerHTML = `<div class="err-box" style="margin:14px">${esc(e.message)}</div>`
  }
}

// ------------------------------------------------------------- listing view
async function loadListing() {
  searchSeq++
  const sortParam = { psize: 'size', rank: 'rank', mtime_desc: 'mtime', mtime_asc: 'mtime', name: 'name' }[state.sort] || 'size'
  A.listBody.innerHTML = `<div class="loading-row">Chargement du dossier…</div>`
  try {
    const data = await get(`/api/tree?parent=${state.parentId}&sort=${sortParam}&limit=600`)
    state.listing = data
    if (state.sort === 'mtime_asc') {
      data.children.sort((a, b) => (a.mtime || 0) - (b.mtime || 0))
    }
    renderCrumbs()
    renderTree()
    if (state.view === 'treemap') { renderRows(); loadTreemap() } else renderRows()
  } catch (e) {
    A.listBody.innerHTML = `<div class="err-box" style="margin:14px">${esc(e.message)}</div>`
  }
}

async function openFolder(id) {
  state.parentId = id
  state.search = ''
  state.filters = { min: '', max: '', category: '', level: new Set(), kind: '', age: '', selectable: '' }
  state.results = null
  syncFilterInputs()
  try {
    const anc = await get(`/api/ancestors?id=${id}`)
    state.chain = anc.chain || []
    for (const c of state.chain) {
      expanded.add(c.id)
      await loadTreeChildren(c.id)
    }
  } catch (e) {
    state.chain = [{ id: 1, name: '' }, { id, name: '' }]
  }
  await loadListing()
  selectNode(id)
}

async function loadAncestors(id) {
  try {
    const anc = await get(`/api/ancestors?id=${id}`)
    state.chain = anc.chain || []
    for (const c of state.chain) {
      expanded.add(c.id)
      await loadTreeChildren(c.id)
    }
  } catch (e) { /* ignore */ }
}

// ------------------------------------------------------------------ crumbs
function renderCrumbs() {
  if (!A.crumbs) return
  if (isSearchMode()) {
    A.crumbs.innerHTML = `<span class="muted" style="padding:3px 6px">${icon('search', 14)} Recherche globale dans l’index</span>`
    return
  }
  const chain = state.chain && state.chain.length ? state.chain : [{ id: 1, name: '' }]
  const parts = chain.map((c, i) => {
    const last = i === chain.length - 1
    const nm = c.id === 1 && !c.name ? 'Stockage' : c.name
    return `<button class="${last ? 'cur' : ''}" data-crumb="${c.id}" title="${esc(nm)}">${esc(nm)}</button>${last ? '' : '<span class="sep">' + icon('chevronRight', 12) + '</span>'}`
  })
  A.crumbs.innerHTML = parts.join('')
}

// -------------------------------------------------------------------- rows
function visibleListingRows() {
  if (!state.listing) return []
  let rows = state.listing.children || []
  if (!state.showHidden) rows = rows.filter((r) => !r.hidden)
  return rows
}

function currentRows() {
  if (isSearchMode()) return (state.results && state.results.results) || []
  return visibleListingRows()
}

function rowHtml(n, showPath) {
  const inB = store.isInBasket(n.id)
  const sel = state.selectedId === n.id
  const ck = ckState(n)
  const label = CATEGORY_LABELS[n.category] || n.category || '—'
  return `<tr data-id="${n.id}" class="${inB ? 'in-basket' : ''} ${sel ? 'selected' : ''}">
    <td style="width:36px"><button class="ck ${ck}" data-ck="${n.id}" title="${esc(ckTitle(n))}" aria-label="Sélectionner"></button></td>
    <td>
      <div class="c-name">
        <span style="color:${inB ? 'var(--accent)' : 'var(--ink-3)'};display:inline-flex">${kindGlyph(n.kind, n.flags, n.name)}</span>
        <div style="min-width:0">
          <span class="nm" title="${esc(n.name)}">${esc(n.name || 'Stockage')}</span>
          ${showPath ? `<span class="path" title="${esc(n.path || '')}">${esc(parentPath(n.path || ''))}</span>` : ''}
        </div>
      </div>
    </td>
    <td>${levelBadge(n.rank, true)}</td>
    <td class="nowrap col-cat"><span class="row" style="gap:6px">${catDot(n.category)}<span>${esc(label)}</span></span></td>
    <td class="right num"><b>${fmtBytes(n.psize)}</b></td>
    <td class="nowrap muted num" title="${n.mtime ? fmtDate(n.mtime) : 'Date de modification inconnue'}">${n.mtime ? fmtDateShort(n.mtime) : '—'}</td>
    <td class="nowrap" style="width:74px">
      ${isDir(n) ? `<button class="btn sm ghost icon-only" data-enter="${n.id}" title="Ouvrir ce dossier">${icon('chevronRight', 15)}</button>` : ''}
      <button class="btn sm ghost icon-only" data-reveal-node="${n.id}" title="Ouvrir l’emplacement">${icon('external', 15)}</button>
    </td>
  </tr>`
}

function renderRows() {
  const rows = currentRows()
  rowMap = new Map(rows.map((n) => [n.id, n]))
  const search = isSearchMode()
  if (!rows.length) {
    A.listBody.innerHTML = `<div class="empty-state">
      <div class="e-ico">${icon(search ? 'search' : 'folder', 26)}</div>
      <h3>${search ? 'Aucun résultat' : 'Dossier vide'}</h3>
      <p>${search ? 'Essayez un autre terme ou élargissez les filtres.' : 'Aucun élément indexé dans ce dossier.'}</p>
    </div>`
    setFoot(search ? '0 résultat' : '0 élément')
    return
  }
  const sortableTh = (key, label, cls = '') => {
    const active = state.sort === key || (key === 'mtime_desc' && state.sort === 'mtime_asc')
    const arrow = active ? (state.sort === 'mtime_asc' ? ' ' + icon('arrowUp', 11) : ' ' + icon('arrowDown', 11)) : ''
    return `<th class="sortable ${cls}" data-th-sort="${key}">${label}${arrow}</th>`
  }
  A.listBody.innerHTML = `<table class="tbl" style="border-collapse:separate;border-spacing:0">
    <thead><tr>
      <th style="width:36px"></th>
      ${sortableTh('name', 'Nom')}
      ${sortableTh('rank', 'Niveau')}
      <th class="col-cat">Catégorie</th>
      ${sortableTh('psize', 'Taille', 'right')}
      ${sortableTh('mtime_desc', 'Modifié')}
      <th></th>
    </tr></thead>
    <tbody>${rows.map((n) => rowHtml(n, search)).join('')}</tbody>
  </table>`
  renderFoot()
}

function renderFoot() {
  if (isSearchMode()) {
    const res = state.results
    if (!res) { setFoot(''); return }
    const more = res.more ? ' · limite atteinte, affinez les filtres pour voir la suite' : ''
    setFoot(`${fmtNum(res.count)} résultat${res.count > 1 ? 's' : ''}${res.query ? ` pour « ${esc(res.query)} »` : ''}${more}`)
    return
  }
  const d = state.listing
  if (!d) { setFoot(''); return }
  const shown = visibleListingRows().length
  const total = d.total_children
  const hiddenNote = !state.showHidden && shown < (d.children || []).length ? ' · fichiers cachés masqués' : ''
  setFoot(`${fmtNum(total)} élément${total > 1 ? 's' : ''} · ${fmtBytes(d.parent.psize)} au total${d.truncated ? ` · ${fmtNum(shown)} plus volumineux affichés` : ''}${hiddenNote} · ${esc(labelOf(d.parent) || '')}`)
}

function setFoot(html) {
  if (A.foot) A.foot.innerHTML = html
}

function selectRowHighlight() {
  qsa('tr[data-id]', A.listBody).forEach((tr) => tr.classList.toggle('selected', Number(tr.dataset.id) === state.selectedId))
}

// ------------------------------------------------------------------ inspector
function renderInspector() {
  const d = state.detail
  if (!d) {
    A.inspector.innerHTML = `<div class="ins-empty">${icon('info', 26)}<p style="margin-top:8px">Sélectionnez un élément pour voir sa taille réelle, ses dates, sa classification, les conséquences d’une suppression et ouvrir son emplacement.</p></div>`
    return
  }
  const inB = store.isInBasket(d.id)
  const app = d.app, proj = d.project
  const sizeLine = d.size && d.size > d.psize * 1.15 ? `<div class="ins-sub">Taille logique : ${fmtBytes(d.size)}</div>` : ''
  const meta = [
    ['Type', d.kind === 1 ? (isAppNode(d) ? 'Application (.app)' : 'Dossier') : d.kind === 0 ? 'Fichier' : d.kind === 2 ? 'Lien symbolique' : d.kind === 3 ? 'Volume monté' : 'Élément'],
    ['Contenu', d.kind === 1 ? `${fmtNum(d.files)} fichiers · ${fmtNum(d.dirs)} dossiers` : null],
    ['Créé le', d.ctime ? fmtDate(d.ctime) : 'Non disponible'],
    ['Modifié le', d.mtime ? `${fmtDate(d.mtime)} (${timeAgo(d.mtime)})` : 'Non disponible'],
    ['Dernier accès', d.atime ? `${fmtDate(d.atime)} · peu fiable` : 'Non disponible'],
    ['Dernière utilisation', app && app.last_used ? `${fmtDate(app.last_used)} (date système)` : 'Non disponible'],
    ['Catégorie', d.category_label || CATEGORY_LABELS[d.category] || d.category],
    ['Sélection', d.protect_label || (d.protect === 0 ? 'Sélectionnable' : d.protect === 1 ? 'Verrouillé' : 'Protégé')],
  ].filter((x) => x[1] != null)

  A.inspector.innerHTML = `
    <div class="ins-hero">
      <div class="row" style="align-items:flex-start;gap:8px">
        <div style="flex:1;min-width:0">
          <div class="ins-name">${esc(d.name || 'Stockage')}</div>
          <div class="ins-path">${esc(d.path || '')}</div>
        </div>
        ${levelBadge(d.rank, true)}
      </div>
      <div class="ins-size num">${fmtBytes(d.psize)}</div>
      <div class="ins-sub">${d.kind === 1 ? `${fmtNum(d.files)} fichiers, ${fmtNum(d.dirs)} sous-dossiers` : 'Taille physique occupée sur le disque'}${d.protect === 2 ? ' · protégé' : ''}</div>
      ${sizeLine}
    </div>
    <div class="ins-section">
      <h4>Pourquoi ce classement ?</h4>
      <div class="ins-reasons">
        <div class="ins-reason"><div class="rk">${esc(d.rule.label || '')}</div>${esc(d.rule.summary || '')}</div>
        ${d.rule.regenerate ? `<div class="ins-reason"><div class="rk">Régénération</div>${esc(d.rule.regenerate)}</div>` : ''}
        ${d.rule.consequence ? `<div class="ins-reason"><div class="rk">Si vous le supprimez</div>${esc(d.rule.consequence)}</div>` : ''}
        <div class="ins-reason"><div class="rk">Confiance de l’analyse</div>${esc(d.rule.confidence || 'moyenne')} · règle <span class="mono">${esc(d.rule.key)}</span></div>
      </div>
    </div>
    ${app ? `<div class="ins-section">
      <h4>Application associée</h4>
      <div class="ins-kv">
        <div class="k">Application</div><div class="v">${esc(app.name)} ${app.running ? '<span class="chip green">En cours</span>' : ''}</div>
        ${app.relation ? `<div class="k">Lien</div><div class="v">${esc(app.relation)}</div>` : ''}
        ${app.version ? `<div class="k">Version</div><div class="v">${esc(app.version)}</div>` : ''}
        <div class="k">Utilisation</div><div class="v">${app.last_used ? fmtDate(app.last_used) : 'Non disponible'}</div>
        <div class="k">Services</div><div class="v">${app.services && app.services.length ? `${app.services.length} service(s) d’arrière-plan` : 'Aucun service détecté'}</div>
      </div>
      <div class="row" style="margin-top:8px"><button class="btn sm" data-open-app="${esc(app.bundle_id)}">${icon('apps', 14)} Gérer l’application</button></div>
    </div>` : ''}
    ${proj ? `<div class="ins-section">
      <h4>Projet associé</h4>
      <div class="ins-kv">
        <div class="k">Projet</div><div class="v">${esc(baseName(proj.path))}</div>
        <div class="k">État Git</div><div class="v">${proj.is_git ? (proj.dirty ? `Modifications non enregistrées (${proj.dirty_files || '?'})` : 'Propre — aucun changement en attente') : 'Dossier non Git'}</div>
        ${proj.branch ? `<div class="k">Branche</div><div class="v">${esc(proj.branch)}</div>` : ''}
        ${proj.last_commit ? `<div class="k">Dernier commit</div><div class="v">${fmtDate(proj.last_commit)}</div>` : ''}
        <div class="k">Activité</div><div class="v">${proj.last_active ? timeAgo(proj.last_active) : 'Inconnue'}${proj.dirty ? ' · actif (modifications en cours)' : ''}</div>
      </div>
    </div>` : ''}
    ${d.flag_list && d.flag_list.length ? `<div class="ins-section"><h4>Particularités détectées</h4><div class="flag-list">${d.flag_list.map((f) => `<div>${icon('info', 13)}<span>${esc(f)}</span></div>`).join('')}</div></div>` : ''}
    <div class="ins-section">
      <h4>Dates & utilisation</h4>
      <div class="ins-kv">${meta.map(([k, v]) => `<div class="k">${esc(k)}</div><div class="v">${esc(String(v))}</div>`).join('')}</div>
      <div class="muted" style="font-size:10.5px;margin-top:8px;line-height:1.45">Création, modification, dernier accès et dernière utilisation réelle sont des notions distinctes. « Non disponible » signifie que le système ne fournit pas l’information.</div>
    </div>
    ${d.children_preview && d.children_preview.length ? `<div class="ins-section">
      <h4>Éléments principaux</h4>
      ${d.children_preview.map((c) => `<div class="list-row" data-goto="${c.id}" style="padding:6px 4px;cursor:pointer">
        ${levelBadge(c.rank)}<div class="l-main"><div class="l-name" style="font-size:12px">${esc(c.name)}</div></div><span class="l-size num" style="font-size:11.5px">${fmtBytes(c.psize)}</span>
      </div>`).join('')}
    </div>` : ''}
    <div class="ins-actions">
      ${inB
        ? `<button class="btn danger" id="ins-remove">${icon('minus', 14)} Retirer du panier</button>`
        : d.protect === 2 || d.rank === 'F'
          ? `<button class="btn" disabled title="Élément protégé">${icon('lock', 14)} Protégé — non supprimable</button>`
          : d.protect === 1
            ? `<button class="btn danger" id="ins-add">${icon('unlock', 14)} Déverrouiller et ajouter</button>`
            : `<button class="btn primary" id="ins-add">${icon('plus', 14)} Ajouter au panier</button>`}
      <button class="btn" data-reveal-node="${d.id}">${icon('external', 14)} Ouvrir l’emplacement</button>
      ${isDir(d) ? `<button class="btn" id="ins-open">${icon('folder', 14)} Ouvrir le dossier</button>` : ''}
    </div>`

  A.inspector.querySelector('#ins-add')?.addEventListener('click', () => toggleNode(d))
  A.inspector.querySelector('#ins-remove')?.addEventListener('click', () => toggleNode(d))
  A.inspector.querySelector('#ins-open')?.addEventListener('click', () => openFolder(d.id))
  A.inspector.querySelectorAll('[data-goto]').forEach((el) => el.addEventListener('click', () => selectNode(Number(el.dataset.goto))))
  A.inspector.querySelectorAll('[data-open-app]').forEach((el) => el.addEventListener('click', () => ctx.navigate('#/apps?app=' + encodeURIComponent(el.dataset.openApp))))
}

async function selectNode(id) {
  state.selectedId = id
  selectRowHighlight()
  const cached = rowMap.get(id)
  let cachedDetail = null
  if (A.inspector) A.inspector.innerHTML = `<div class="loading-row">Chargement…</div>`
  try {
    const d = await get('/api/node/' + id)
    if (state.selectedId !== id) return
    state.detail = d
    renderInspector()
  } catch (e) {
    if (state.selectedId === id) A.inspector.innerHTML = `<div class="err-box" style="margin:14px">${esc(e.message)}</div>`
  }
}

// ------------------------------------------------------------------ treemap
function worstRatio(row, sum, short) {
  const max = Math.max(...row.map((r) => r.area))
  const min = Math.min(...row.map((r) => r.area))
  return Math.max((short * short * max) / (sum * sum), (sum * sum) / (short * short * min))
}

function squarify(items, x, y, w, h, out) {
  const total = items.reduce((s, i) => s + i.value, 0)
  if (total <= 0) return
  let rest = items.slice().sort((a, b) => b.value - a.value).map((i) => ({ ...i, area: (i.value / total) * w * h }))
  let rx = x, ry = y, rw = w, rh = h
  while (rest.length) {
    const short = Math.min(rw, rh)
    const row = [rest[0]]
    let rowSum = rest[0].area
    let best = worstRatio(row, rowSum, short)
    let i = 1
    while (i < rest.length) {
      const cand = row.concat([rest[i]])
      const candSum = rowSum + rest[i].area
      const wr = worstRatio(cand, candSum, short)
      if (wr > best) break
      row.push(rest[i]); rowSum = candSum; best = wr; i++
    }
    if (rw >= rh) {
      const wRow = rowSum / rh
      let yy = ry
      for (const it of row) {
        const hh = it.area / wRow
        out.push({ ...it, x: rx, y: yy, w: wRow, h: hh })
        yy += hh
      }
      rx += wRow; rw -= wRow
    } else {
      const hRow = rowSum / rw
      let xx = rx
      for (const it of row) {
        const ww = it.area / hRow
        out.push({ ...it, x: xx, y: ry, w: ww, h: hRow })
        xx += ww
      }
      ry += hRow; rh -= hRow
    }
    rest = rest.slice(row.length)
  }
}

async function loadTreemap() {
  if (!A.tmHost) return
  A.tmHost.innerHTML = `<div class="loading-row">Construction de la treemap…</div>`
  try {
    const data = await get(`/api/treemap?parent=${state.parentId}&depth=1`)
    state.tm = data
    renderTreemap()
  } catch (e) {
    A.tmHost.innerHTML = `<div class="err-box" style="margin:14px">${esc(e.message)}</div>`
  }
}

function renderTreemap() {
  const data = state.tm
  if (!data || !A.tmHost) return
  const host = A.tmHost
  const W = Math.max(320, host.clientWidth || 900)
  const H = Math.max(240, host.clientHeight || 480)
  const kids = (data.children || []).filter((c) => c.value > 0)
  if (!kids.length) {
    host.innerHTML = `<div class="empty-state"><div class="e-ico">${icon('tree', 26)}</div><h3>Aucun contenu à représenter</h3><p>Ce dossier ne contient aucun élément avec une taille physique positive.</p></div>`
    return
  }
  const rects = []
  squarify(kids, 0, 0, W, H, rects)
  const total = kids.reduce((s, k) => s + k.value, 0)
  const parts = rects.map((r) => {
    const pad = 1.5
    const x = r.x + pad, y = r.y + pad, w = Math.max(0, r.w - pad * 2), h = Math.max(0, r.h - pad * 2)
    if (w < 2 || h < 2) return ''
    const color = CATEGORY_COLORS[r.category] || '#8e8e93'
    const showLabel = w > 64 && h > 26
    const maxChars = Math.max(4, Math.floor(w / 6.6))
    const nm = (r.name || '').length > maxChars ? (r.name || '').slice(0, Math.max(2, maxChars - 1)) + '…' : (r.name || '')
    return `<g data-tm-id="${r.id}" data-tm-dir="${r.kind === 1 ? 1 : 0}">
      <rect class="tm-rect" x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" rx="${Math.min(7, w / 5, h / 5).toFixed(1)}" fill="${color}" fill-opacity="${r.category === 'systeme' ? 0.82 : 0.95}"></rect>
      ${showLabel ? `<text class="tm-label" x="${(x + 8).toFixed(1)}" y="${(y + 17).toFixed(1)}">${esc(nm)}</text>
        <text class="tm-sub" x="${(x + 8).toFixed(1)}" y="${(y + 31).toFixed(1)}">${fmtBytes(r.value)}</text>` : ''}
    </g>`
  }).join('')
  host.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="Treemap de ${esc(data.name || 'dossier')}">${parts}</svg><div class="treemap-tip hidden" id="tm-tip"></div>`
  const tip = host.querySelector('#tm-tip')
  const hostRect = () => host.getBoundingClientRect()
  host.querySelectorAll('[data-tm-id]').forEach((g) => {
    const node = kids.find((k) => k.id === Number(g.dataset.tmId))
    g.addEventListener('mousemove', (e) => {
      if (!node) return
      const hr = hostRect()
      let lx = e.clientX - hr.left + 14, ly = e.clientY - hr.top + 14
      if (lx + 280 > hr.width) lx = e.clientX - hr.left - 280
      if (ly + 110 > hr.height) ly = Math.max(4, ly - 120)
      tip.style.left = lx + 'px'
      tip.style.top = ly + 'px'
      tip.classList.remove('hidden')
      tip.innerHTML = `<div class="tt-n">${esc(node.name)}</div>
        <div style="margin-top:3px"><b>${fmtBytes(node.value)}</b> · ${((node.value / total) * 100).toFixed(1).replace('.', ',')} % du dossier</div>
        <div style="margin-top:3px;opacity:.85">${esc((LEVEL_BY_KEY[RANKS[node.rank] ? RANKS[node.rank].level : 'gray'] || {}).short || '')} · ${esc(CATEGORY_LABELS[node.category] || node.category)} · ${esc(node.label || '')}</div>
        <div class="tt-p">${esc(data.path || '')}${data.path === '/' ? '' : '/'}${esc(node.name)}</div>`
      const rect = g.querySelector('rect')
      if (rect) rect.style.opacity = '0.78'
    })
    g.addEventListener('mouseleave', () => {
      tip.classList.add('hidden')
      const rect = g.querySelector('rect')
      if (rect) rect.style.opacity = ''
    })
    g.addEventListener('click', () => { if (node) selectNode(node.id) })
    g.addEventListener('dblclick', () => { if (node && node.kind === 1) openFolder(node.id) })
  })
  // legend in footer
  const cats = [...new Set(kids.map((k) => k.category))]
  setFoot(`<span class="row" style="gap:12px;flex-wrap:wrap">${cats.map((c) => `<span class="row" style="gap:5px">${catDot(c)}<span>${esc(CATEGORY_LABELS[c] || c)}</span></span>`).join('')}<span style="opacity:.75">· Cliquez pour sélectionner, double-cliquez pour ouvrir un dossier</span></span>`)
}

// ------------------------------------------------------------------ controls
function syncViewSeg() {
  if (!A.viewSeg) return
  qsa('button', A.viewSeg).forEach((b) => b.classList.toggle('active', b.dataset.view === state.view))
  A.tmPane.style.display = state.view === 'treemap' ? '' : 'none'
  A.listPane.style.display = state.view === 'treemap' ? 'none' : ''
}

function syncFilterInputs() {
  if (!A.filters) return
  A.fMin.value = state.filters.min
  A.fMax.value = state.filters.max
  A.fCat.value = state.filters.category
  A.fAge.value = state.filters.age
  A.fKind.value = state.filters.kind
  A.fSel.value = state.filters.selectable
  qsa('[data-level-chip]', A.filters).forEach((b) => b.classList.toggle('on', state.filters.level.has(b.dataset.levelChip)))
  if (A.q) A.q.value = state.search
  if (A.qClear) A.qClear.classList.toggle('hidden', !state.search)
  if (A.hiddenToggle) A.hiddenToggle.classList.toggle('on', state.showHidden)
}

const debouncedSearch = debounce(() => { if (isSearchMode()) runSearch(); else loadListing() }, 200)

function wireControls() {
  A.tree.addEventListener('click', A.onTreeClick)

  A.crumbs.addEventListener('click', (e) => {
    const b = e.target.closest('[data-crumb]')
    if (b) openFolder(Number(b.dataset.crumb))
  })

  A.viewSeg.addEventListener('click', (e) => {
    const b = e.target.closest('[data-view]')
    if (!b) return
    const v = b.dataset.view
    if (v === state.view) return
    if (v === 'treemap' && isSearchMode()) {
      toast('La treemap montre le dossier courant. Effacez la recherche et les filtres pour l’afficher.')
      return
    }
    state.view = v
    syncViewSeg()
    if (v === 'treemap') loadTreemap()
    else { renderRows() }
  })

  A.q.addEventListener('input', () => {
    state.search = A.q.value
    if (A.qClear) A.qClear.classList.toggle('hidden', !state.search)
    if (isSearchMode()) {
      if (state.view === 'treemap') { state.view = 'list'; syncViewSeg() }
      if (A.crumbs) renderCrumbs()
      A.listBody.innerHTML = `<div class="loading-row">Recherche…</div>`
    }
    debouncedSearch()
  })
  A.q.addEventListener('keydown', (e) => { if (e.key === 'Escape') { A.q.value = ''; state.search = ''; A.qClear?.classList.add('hidden'); debouncedSearch() } })
  A.qClear.addEventListener('click', () => {
    A.q.value = ''; state.search = ''; A.qClear.classList.add('hidden'); A.q.focus()
    if (isSearchMode()) runSearch(); else loadListing()
  })

  A.sortSel.addEventListener('change', () => {
    state.sort = A.sortSel.value
    if (isSearchMode()) runSearch(); else loadListing()
  })

  const onFilterChange = () => {
    state.filters.min = A.fMin.value.trim()
    state.filters.max = A.fMax.value.trim()
    state.filters.category = A.fCat.value
    state.filters.age = A.fAge.value
    state.filters.kind = A.fKind.value
    state.filters.selectable = A.fSel.value
    if (state.view === 'treemap' && isSearchMode()) { state.view = 'list'; syncViewSeg() }
    if (isSearchMode()) runSearch(); else loadListing()
  }
  ;[A.fMin, A.fMax, A.fCat, A.fAge, A.fKind, A.fSel].forEach((el) => {
    el.addEventListener(el.tagName === 'INPUT' ? 'input' : 'change', debounce(onFilterChange, el.tagName === 'INPUT' ? 320 : 10))
  })
  A.filters.querySelectorAll('[data-level-chip]').forEach((b) => b.addEventListener('click', () => {
    const lv = b.dataset.levelChip
    if (state.filters.level.has(lv)) state.filters.level.delete(lv)
    else state.filters.level.add(lv)
    b.classList.toggle('on', state.filters.level.has(lv))
    onFilterChange()
  }))
  A.hiddenToggle.addEventListener('click', () => {
    state.showHidden = !state.showHidden
    A.hiddenToggle.classList.toggle('on', state.showHidden)
    if (isSearchMode()) runSearch(); else renderRows()
  })
  A.resetBtn.addEventListener('click', () => {
    state.search = ''
    state.filters = { min: '', max: '', category: '', level: new Set(), kind: '', age: '', selectable: '' }
    syncFilterInputs()
    if (isSearchMode()) runSearch(); else loadListing()
  })

  A.listBody.addEventListener('click', (e) => {
    const ck = e.target.closest('[data-ck]')
    if (ck) {
      e.stopPropagation()
      toggleNode(rowMap.get(Number(ck.dataset.ck)))
      return
    }
    const enter = e.target.closest('[data-enter]')
    if (enter) { e.stopPropagation(); openFolder(Number(enter.dataset.enter)); return }
    if (e.target.closest('[data-reveal-node]')) return
    const th = e.target.closest('[data-th-sort]')
    if (th) {
      let key = th.dataset.thSort
      if (key === 'mtime_desc' && state.sort === 'mtime_desc') key = 'mtime_asc'
      state.sort = key
      A.sortSel.value = key
      if (isSearchMode()) runSearch(); else loadListing()
      return
    }
    const tr = e.target.closest('tr[data-id]')
    if (tr) selectNode(Number(tr.dataset.id))
  })
  A.listBody.addEventListener('dblclick', (e) => {
    if (e.target.closest('[data-ck],[data-enter],[data-reveal-node],th')) return
    const tr = e.target.closest('tr[data-id]')
    if (!tr) return
    const n = rowMap.get(Number(tr.dataset.id))
    if (n && isDir(n)) openFolder(n.id)
  })

  // Resize observer for treemap
  if (window.ResizeObserver) {
    A.ro = new ResizeObserver(debounce(() => {
      if (state.view === 'treemap' && state.tm && A.tmPane.style.display !== 'none') renderTreemap()
    }, 120))
    A.ro.observe(A.tmPane)
  }
  A.keyHandler = (e) => {
    if (e.key === '/' && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) {
      e.preventDefault()
      A.q.focus()
    }
  }
  document.addEventListener('keydown', A.keyHandler)
}

// ------------------------------------------------------------------- render
function buildSkeleton() {
  const cats = Object.keys(CATEGORY_LABELS).map((k) => `<option value="${k}">${esc(CATEGORY_LABELS[k])}</option>`).join('')
  const levelChips = LEVELS.map((lv) => {
    return `<button class="rank-chip" data-level-chip="${lv.key}" style="--rc:${lv.color};--rb:${lv.bg}" title="${esc(lv.description)}">${esc(lv.short)}</button>`
  }).join('')
  ctx.container.innerHTML = `
    <div class="explorer-shell fade-in">
      <div class="pane">
        <div class="pane-head">${icon('folder', 15, 'muted')}<h3>Dossiers</h3><span class="spacer"></span><span class="hint muted" style="font-size:10.5px">tri par taille</span></div>
        <div class="pane-body"><div class="tree" id="ex-tree"></div></div>
      </div>
      <div class="ex-main">
        <div class="ex-toolbar">
          <div class="breadcrumb" id="ex-crumbs"></div>
          <div class="seg" id="ex-viewseg">
            <button data-view="list" class="active">${icon('list', 13)} Liste</button>
            <button data-view="treemap" title="Carte proportionnelle de l’espace occupé">${icon('tree', 13)} Treemap</button>
          </div>
        </div>
        <div class="row" style="gap:8px">
          <div class="search-box">
            ${icon('search', 16)}
            <input id="ex-q" type="search" autocomplete="off" spellcheck="false" aria-label="Rechercher partout : fichier, dossier, application" placeholder="Rechercher partout : fichier, dossier, application…  (touche /)">
            <button class="clear hidden" id="ex-qclear" title="Effacer" aria-label="Effacer la recherche">${icon('x', 14)}</button>
          </div>
          <select class="select" id="ex-sort" title="Tri" aria-label="Trier la liste">
            <option value="psize">Trier : espace occupé</option>
            <option value="rank">Trier : pertinence de suppression</option>
            <option value="mtime_desc">Trier : modifié récemment</option>
            <option value="mtime_asc">Trier : plus ancien d’abord</option>
            <option value="name">Trier : nom (A→Z)</option>
          </select>
        </div>
        <div class="filters" id="ex-filters">
          <span class="f-label">Taille</span>
          <input class="input" id="ex-fmin" inputmode="decimal" placeholder="min Mo" title="Taille minimale en Mo" aria-label="Taille minimale en Mo">
          <span class="muted">–</span>
          <input class="input" id="ex-fmax" inputmode="decimal" placeholder="max Mo" title="Taille maximale en Mo" aria-label="Taille maximale en Mo">
          <select class="select" id="ex-fcat" title="Catégorie" aria-label="Filtrer par catégorie"><option value="">Toutes catégories</option>${cats}</select>
          <span class="rank-chips" title="Niveaux à afficher (multi-sélection)">${levelChips}</span>
          <select class="select" id="ex-fage" title="Ancienneté (date de modification)" aria-label="Filtrer par ancienneté">
            <option value="">Ancienneté : toutes</option>
            <option value="recent30">Modifié &lt; 30 jours</option>
            <option value="old90">Non modifié depuis 90 j</option>
            <option value="old365">Non modifié depuis 1 an</option>
            <option value="old730">Non modifié depuis 2 ans</option>
          </select>
          <select class="select" id="ex-fkind" title="Type" aria-label="Filtrer par type">
            <option value="">Tous types</option><option value="dir">Dossiers</option><option value="file">Fichiers</option><option value="app">Applications</option>
          </select>
          <select class="select" id="ex-fsel" title="Sélection possible" aria-label="Filtrer par sélection possible">
            <option value="">Sélection : tous</option><option value="1">Sélectionnables</option><option value="0">Verrouillés / protégés</option>
          </select>
          <button class="pill-toggle on" id="ex-hidden" title="Afficher ou masquer les fichiers cachés (commençant par un point)">${icon('eye', 13)} Fichiers cachés</button>
          <button class="btn sm ghost" id="ex-reset">Réinitialiser</button>
        </div>
        <div class="pane ex-table-pane" id="ex-listpane">
          <div class="pane-body" id="ex-listbody"></div>
        </div>
        <div class="pane treemap-box" id="ex-tmpane" style="display:none;flex:1;min-height:0">
          <div id="ex-tmhost" style="width:100%;height:100%"></div>
        </div>
        <div class="muted" id="ex-foot" style="font-size:11.5px;padding:0 4px;min-height:16px"></div>
      </div>
      <div class="pane inspector">
        <div class="pane-head">${icon('info', 15, 'muted')}<h3>Informations</h3></div>
        <div class="pane-body" id="ex-inspector"></div>
      </div>
    </div>`
  Object.assign(A, {
    tree: qs('#ex-tree', ctx.container),
    crumbs: qs('#ex-crumbs', ctx.container),
    viewSeg: qs('#ex-viewseg', ctx.container),
    q: qs('#ex-q', ctx.container),
    qClear: qs('#ex-qclear', ctx.container),
    sortSel: qs('#ex-sort', ctx.container),
    filters: qs('#ex-filters', ctx.container),
    fMin: qs('#ex-fmin', ctx.container), fMax: qs('#ex-fmax', ctx.container),
    fCat: qs('#ex-fcat', ctx.container), fAge: qs('#ex-fage', ctx.container),
    fKind: qs('#ex-fkind', ctx.container), fSel: qs('#ex-fsel', ctx.container),
    hiddenToggle: qs('#ex-hidden', ctx.container), resetBtn: qs('#ex-reset', ctx.container),
    listPane: qs('#ex-listpane', ctx.container), listBody: qs('#ex-listbody', ctx.container),
    tmPane: qs('#ex-tmpane', ctx.container), tmHost: qs('#ex-tmhost', ctx.container),
    foot: qs('#ex-foot', ctx.container), inspector: qs('#ex-inspector', ctx.container),
  })
}

export function render(root, context) {
  ctx = { ...context, container: root }
  treeKids = new Map()
  expanded = new Set([1])
  rowMap = new Map()
  Object.assign(state, {
    parentId: 1, chain: [], listing: null, results: null, selectedId: null, detail: null,
    sort: 'psize', view: 'list', showHidden: true, search: '', tm: null,
    filters: { min: '', max: '', category: '', level: new Set(), kind: '', age: '', selectable: '' },
  })
  buildSkeleton()
  wireControls()
  renderInspector()
  unsubs = []
  unsubs.push(store.on('basket', () => {
    if (state.view === 'list' || isSearchMode()) renderRows()
    if (state.detail) renderInspector()
  }))
  unsubs.push(store.on('dashboard', () => { if (state.parentId === 1) renderTree() }))

  // initial params
  const p = ctx.params
  const init = async () => {
    await loadTreeChildren(1)
    if (p.get('node')) {
      const id = Number(p.get('node'))
      await openFolder(id)
    } else {
      if (p.get('search')) state.search = p.get('search')
      if (p.get('category')) state.filters.category = p.get('category')
      if (p.get('level')) p.get('level').split(',').forEach((lv) => state.filters.level.add(lv))
      if (p.get('rank')) {
        const lv = (RANKS[p.get('rank')] || {}).level
        if (lv) state.filters.level.add(lv)
      }
      syncFilterInputs()
      await openFolder(1)
      if (isSearchMode()) { syncFilterInputs(); runSearch() }
    }
  }
  init()
  return {
    destroy() {
      for (const u of unsubs) u()
      if (A.ro) A.ro.disconnect()
      document.removeEventListener('keydown', A.keyHandler)
      A.onTreeClick = null
    },
  }
}
