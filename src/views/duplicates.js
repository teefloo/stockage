// Gestionnaire de doublons (contenu identique, empreinte SHA-256).
import { get, post } from '../api.js'
import { store } from '../store.js'
import { esc, fmtBytes, fmtNum, fmtDate, fmtDateShort, timeAgo, icon, rankBadge, catDot, CATEGORY_LABELS, debounce, qs, qsa } from '../utils.js'
import { toast, confirmDialog } from '../ui.js'

let root, ctx, unsubs = []
let data = null
let loading = false
const keeper = {}     // groupId -> node_id
const picked = {}     // groupId -> Set(node_id)
let limit = 30
let minSize = '1'
let lastState = null
const A = {}

function dupStatus() {
  return (store.status && store.status.duplicates) || { state: 'idle' }
}

async function startDup() {
  try {
    const mb = Number(minSize) || 1
    await post('/api/duplicates/start', { min_size_mb: mb })
    toast(`Recherche de doublons lancée (fichiers ≥ ${mb} Mo).`)
    await store.refreshStatus()
    renderView()
  } catch (e) { toast(e.message, 'error') }
}

async function loadResults(keepLimit = true) {
  if (!keepLimit) limit = 30
  loading = true
  try {
    data = await get(`/api/duplicates?limit=${limit}&offset=0`)
    renderView()
  } catch (e) {
    qs('#dup-list', root).innerHTML = `<div class="err-box">${esc(e.message)}</div>`
  }
  loading = false
}

function keeperOf(g) {
  return keeper[g.id] != null ? keeper[g.id] : g.members[0].id
}

function progressHtml(st) {
  const running = st.state === 'running'
  const paused = st.state === 'paused'
  if (!running && !paused) return ''
  const phaseLabel = { collect: 'Collecte des candidats (taille ≥ seuil)', hash: 'Empreinte partielle puis SHA-256', verify: 'Vérification des groupes', group: 'Regroupement', save: 'Enregistrement' }[st.phase] || 'Analyse…'
  const ratio = st.bytes_total ? st.bytes_done / st.bytes_total : (st.candidates ? st.checked / st.candidates : 0)
  const pctv = Math.max(0, Math.min(100, ratio * 100))
  return `<div style="margin-top:14px">
    <div class="row" style="justify-content:space-between;font-size:12.5px">
      <b>${paused ? 'Recherche en pause' : esc(phaseLabel)}</b>
      <span class="muted num">${fmtNum(st.checked || 0)} / ${fmtNum(st.candidates || 0)} fichiers · ${fmtBytes(st.bytes_done || 0)} / ${fmtBytes(st.bytes_total || 0)}</span>
    </div>
    <div class="progress" style="margin:10px 0 8px"><span style="width:${pctv.toFixed(1)}%"></span></div>
    <div class="row" style="gap:14px;flex-wrap:wrap;font-size:12px;color:var(--ink-3)">
      <span>${icon('copy', 13)} ${fmtNum(st.groups || 0)} groupe(s) · ${fmtBytes(st.wasted || 0)} récupérables</span>
      <span>${icon('shield', 13)} ${fmtNum(st.hash_cache_hits || 0)} empreintes en cache</span>
      <span>${icon('clock', 13)} ${st.elapsed ? Math.round(st.elapsed) + ' s' : '—'}</span>
      ${st.current ? `<span class="mono" style="max-width:340px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(st.current)}</span>` : ''}
    </div>
  </div>`
}

function controlButtonsHtml(st) {
  const state = st.state || 'idle'
  if (state === 'running') {
    return `<button class="btn" data-dup="pause">${icon('pause', 14)} Pause</button>
            <button class="btn danger" data-dup="cancel">Arrêter</button>`
  }
  if (state === 'paused') {
    return `<button class="btn primary" data-dup="resume">${icon('play', 14)} Reprendre</button>
            <button class="btn danger" data-dup="cancel">Arrêter</button>`
  }
  return `<button class="btn primary" data-dup="start">${icon('copy', 14)} ${data && data.total_groups ? 'Relancer la recherche' : 'Lancer la recherche'}</button>`
}

function statsCardsHtml() {
  const d = data || {}
  const st = dupStatus()
  return `<div class="grid cols-4">
    <div class="card kpi"><div class="k-top"><span>Groupes de doublons</span><span class="k-ico" style="background:#e8f2ff;color:#0a7cff">${icon('copy', 16)}</span></div><div class="k-val num">${fmtNum(d.total_groups || 0)}</div><div class="k-sub">fichiers strictement identiques par contenu (SHA-256)</div></div>
    <div class="card kpi"><div class="k-top"><span>Espace récupérable</span><span class="k-ico" style="background:#e7f7ee;color:#1f9d55">${icon('sparkles', 16)}</span></div><div class="k-val num">${fmtBytes(d.total_wasted || 0)}</div><div class="k-sub">en ne conservant qu’un exemplaire par groupe</div></div>
    <div class="card kpi"><div class="k-top"><span>Taille minimale analysée</span><span class="k-ico" style="background:#fff2dc;color:#b36b00">${icon('filter', 16)}</span></div><div class="k-val num">${d.min_size ? fmtBytes(d.min_size) : '—'}</div><div class="k-sub">seuil de la dernière recherche</div></div>
    <div class="card kpi"><div class="k-top"><span>Dernière recherche</span><span class="k-ico" style="background:#efeeff;color:#5e5ce6">${icon('clock', 16)}</span></div><div class="k-val num" style="font-size:19px">${d.computed_at ? fmtDate(d.computed_at) : 'Jamais'}</div><div class="k-sub">${d.computed_at ? timeAgo(d.computed_at) : 'lancez la recherche par contenu'}</div></div>
  </div>`
}

function memberRow(g, m, keepId) {
  const isKeeper = m.id === keepId
  const isPicked = picked[g.id]?.has(m.id)
  const locked = m.protect === 1
  const ckCls = isKeeper ? '' : (isPicked ? 'checked' + (locked ? ' locked' : '') : locked ? 'locked' : '')
  return `<div class="dup-member ${isKeeper ? 'keeper' : ''}">
    <button class="radio ${isKeeper ? 'on' : ''}" data-keeper="${g.id}:${m.id}" title="${isKeeper ? 'Exemplaire conservé' : 'Conserver cet exemplaire à la place'}" aria-label="Conserver cet exemplaire"></button>
    <div>${isKeeper ? `<span class="chip green" title="Exemplaire conservé">${icon('check', 12)}</span>` : `<button class="ck ${ckCls}" data-pick="${g.id}:${m.id}" title="${locked ? 'Verrouillé (rang D) : déverrouillage explicite requis' : 'Sélectionner pour suppression'}" aria-label="Sélectionner pour suppression"></button>`}</div>
    <div>
      <div class="row wrap" style="gap:6px"><span class="m-path" style="font-weight:${isKeeper ? 650 : 550}">${esc(m.name)}</span>${rankBadge(m.rank)}${isKeeper ? '<span class="keeper-pill">Conservé</span>' : ''}</div>
      <div class="m-dir">${esc(m.path)}</div>
    </div>
    <div class="m-date muted num" title="Créé : ${esc(fmtDate(m.ctime))} · Modifié : ${esc(fmtDate(m.mtime))} · Dernier accès : ${esc(fmtDate(m.atime))} (peu fiable) · Dernière utilisation réelle : non disponible">
      <div>${fmtDateShort(m.mtime)} · ${timeAgo(m.mtime)}</div>
      <div style="font-size:10.5px;margin-top:2px">Accès ${fmtDateShort(m.atime)}</div>
    </div>
    <div class="right num" style="text-align:right;font-weight:650">${fmtBytes(m.size)}</div>
  </div>`
}

function groupHtml(g) {
  const keepId = keeperOf(g)
  const sel = picked[g.id] || new Set()
  const others = g.members.filter((m) => m.id !== keepId)
  const canAdd = sel.size > 0
  return `<div class="card dup-group">
    <div class="dup-head">
      <div class="ico-wrap" style="width:34px;height:34px;border-radius:9px;background:var(--panel-soft);border:1px solid var(--line);display:grid;place-items:center;color:var(--ink-2)">${icon('copy', 16)}</div>
      <div style="min-width:0;flex:1">
        <div class="d-name">${esc(g.name)}</div>
        <div class="d-sub">${g.count} exemplaires identiques · ${fmtBytes(g.size)} chacun · <b style="color:#18794e">${fmtBytes(g.wasted)} récupérables</b> · empreinte ${esc(g.hash.slice(0, 16))}…</div>
      </div>
      <button class="btn sm" data-pickall="${g.id}" ${others.length ? '' : 'disabled'}>Tout cocher sauf le conservé</button>
      <button class="btn sm tinted" data-addgroup="${g.id}" ${canAdd ? '' : 'disabled'}>${icon('plus', 14)} Ajouter la sélection au panier${canAdd ? ' (' + sel.size + ')' : ''}</button>
    </div>
    ${g.members.map((m) => memberRow(g, m, keepId)).join('')}
  </div>`
}

function renderView() {
  const st = dupStatus()
  const scanState = store.status && store.status.scan && store.status.scan.state
  if (scanState !== 'done') {
    root.innerHTML = `<div class="card empty-state"><div class="e-ico">${icon('copy', 26)}</div><h3>Analyse du stockage requise</h3><p>La recherche de doublons s’appuie sur l’index du stockage. Terminez d’abord l’analyse.</p><button class="btn primary" id="dup-go-dash">Aller au tableau de bord</button></div>`
    const b = qs('#dup-go-dash', root)
    if (b) b.onclick = () => ctx.navigate('#/dashboard')
    return
  }
  if (!qs('#dup-wrap', root)) {
    root.innerHTML = `
      <div class="stack fade-in" id="dup-wrap">
        <div class="card card-pad">
          <div class="row wrap" style="align-items:flex-start;gap:14px">
            <div class="ico-wrap" style="width:44px;height:44px;border-radius:12px;background:linear-gradient(145deg,#eef4ff,#dbe8ff);color:#0a6fe8;display:grid;place-items:center">${icon('copy', 22)}</div>
            <div style="flex:1;min-width:260px">
              <h3 style="font-size:15px">Détection des doublons par contenu</h3>
              <p class="muted" style="font-size:12.5px;margin-top:3px">
                Deux fichiers ne sont déclarés identiques que si leur contenu l’est : même taille, puis empreinte partielle (64 Ko au début et à la fin), puis empreinte SHA-256 complète. Les zones système, applications, caches, node_modules, .git et environnements virtuels sont exclus. Aucune empreinte n’est calculée pour les fichiers uniques en taille.
              </p>
            </div>
            <div class="row" style="gap:7px">
              <label class="muted" style="font-size:11.5px">Taille min.</label>
              <select class="select" id="dup-minsize" title="Ne comparer que les fichiers au-dessus de ce seuil">
                <option value="1">1 Mo</option><option value="5">5 Mo</option><option value="10">10 Mo</option><option value="50">50 Mo</option><option value="100">100 Mo</option>
              </select>
            </div>
          </div>
          <div class="row wrap" style="margin-top:12px;gap:8px" id="dup-controls"></div>
          <div id="dup-progress"></div>
        </div>
        <div id="dup-stats"></div>
        <div id="dup-list" class="stack"></div>
      </div>`
    qs('#dup-minsize', root).value = minSize
    qs('#dup-minsize', root).addEventListener('change', (e) => { minSize = e.target.value })
    qs('#dup-controls', root).addEventListener('click', async (e) => {
      const b = e.target.closest('[data-dup]')
      if (!b) return
      const act = b.dataset.dup
      try {
        if (act === 'start') return startDup()
        await post('/api/duplicates/' + act, {})
        await store.refreshStatus()
        renderView()
      } catch (err) { toast(err.message, 'error') }
    })
    qs('#dup-list', root).addEventListener('click', onListClick)
  }
  // update dynamic parts
  qs('#dup-controls', root).innerHTML = controlButtonsHtml(st)
  qs('#dup-progress', root).innerHTML = progressHtml(st)
  qs('#dup-stats', root).innerHTML = data ? statsCardsHtml() : ''
  const list = qs('#dup-list', root)
  if (!data) {
    list.innerHTML = `<div class="card loading-row">Chargement des résultats…</div>`
    return
  }
  if (!data.total_groups) {
    const state = st.state
    list.innerHTML = state === 'running' || state === 'paused'
      ? `<div class="card empty-state"><div class="e-ico">${icon('search', 26)}</div><h3>Recherche en cours…</h3><p>Les groupes de doublons apparaîtront ici dès la fin de l’analyse.</p></div>`
      : `<div class="card empty-state"><div class="e-ico">${icon('shield', 26)}</div><h3>Aucun doublon trouvé${data.computed_at ? '' : ' pour le moment'}</h3><p>${data.computed_at ? 'Aucun fichier identique par contenu au-dessus du seuil analysé.' : 'Lancez la recherche par contenu : seuls les fichiers ayant au moins un candidat de même taille sont empreintés.'}</p></div>`
    return
  }
  list.innerHTML = `
    ${data.groups.map(groupHtml).join('')}
    ${data.total_groups > data.groups.length ? `<div style="text-align:center"><button class="btn" id="dup-more">Afficher plus de groupes (${fmtNum(data.total_groups - data.groups.length)} restants)</button></div>` : `<div class="muted" style="text-align:center;font-size:11.5px">${fmtNum(data.total_groups)} groupe(s) affiché(s) — triés par espace récupérable</div>`}`
  const more = qs('#dup-more', root)
  if (more) more.onclick = () => { limit += 30; loadResults(true) }
}

function onListClick(e) {
  const k = e.target.closest('[data-keeper]')
  if (k) {
    const [gid, mid] = k.dataset.keeper.split(':').map(Number)
    keeper[gid] = mid
    picked[gid]?.delete(mid)
    const g = data.groups.find((x) => x.id === gid)
    const sel = picked[gid] || new Set()
    if (sel.size) renderView() // refresh buttons labels
    else renderView()
    return
  }
  const p = e.target.closest('[data-pick]')
  if (p) {
    const [gid, mid] = p.dataset.pick.split(':').map(Number)
    if (!picked[gid]) picked[gid] = new Set()
    if (picked[gid].has(mid)) picked[gid].delete(mid)
    else picked[gid].add(mid)
    renderView()
    return
  }
  const all = e.target.closest('[data-pickall]')
  if (all) {
    const gid = Number(all.dataset.pickall)
    const g = data.groups.find((x) => x.id === gid)
    if (!g) return
    const keepId = keeperOf(g)
    const others = g.members.filter((m) => m.id !== keepId)
    const cur = picked[gid] || new Set()
    picked[gid] = cur.size === others.length ? new Set() : new Set(others.map((m) => m.id))
    renderView()
    return
  }
  const add = e.target.closest('[data-addgroup]')
  if (add) {
    const gid = Number(add.dataset.addgroup)
    const g = data.groups.find((x) => x.id === gid)
    if (!g) return
    const ids = [...(picked[gid] || new Set())]
    if (!ids.length) return
    const items = g.members.filter((m) => ids.includes(m.id))
    const locked = items.filter((m) => m.protect === 1)
    const size = items.reduce((s, m) => s + m.psize, 0)
    const proceed = async () => {
      try {
        await store.addNodes(ids, { unlock: locked.length > 0 })
        picked[gid] = new Set()
        renderView()
      } catch (err) { toast(err.message, 'error') }
    }
    if (locked.length) {
      confirmDialog({
        title: 'Déverrouiller les exemplaires sélectionnés ?',
        html: `${locked.length} des ${items.length} exemplaire(s) sélectionnés sont <b>verrouillés (rang D)</b> : ils se trouvent probablement dans vos Documents ou dans un projet.<br><br>
          Vous conservez l’exemplaire marqué « Conservé ». Les autres (${fmtBytes(size)}) seront ajoutés au panier avec un avertissement. Vérifiez la simulation avant toute confirmation.`,
        confirmLabel: 'Déverrouiller et ajouter au panier',
        danger: true,
      }).then((ok) => { if (ok) proceed() })
    } else {
      proceed()
    }
  }
}

export function render(root_, ctx_) {
  root = root_
  ctx = ctx_
  limit = 30
  picked && Object.keys(picked).forEach((k) => delete picked[k])
  Object.keys(keeper).forEach((k) => delete keeper[k])
  data = null
  renderView()
  loadResults(false)
  unsubs = []
  unsubs.push(store.on('basket', () => { if (data && qs('#dup-list', root)) renderView() }))
  lastState = dupStatus().state
  return {
    onStatus(st) {
      const d = st && st.duplicates ? st.duplicates : { state: 'idle' }
      const prev = lastState
      lastState = d.state
      if (!qs('#dup-wrap', root)) { if (d.state === 'done') renderView(); return }
      if (d.state === 'running' || d.state === 'paused') {
        qs('#dup-progress', root).innerHTML = progressHtml(d)
        qs('#dup-controls', root).innerHTML = controlButtonsHtml(d)
        qs('#dup-stats', root).innerHTML = data ? statsCardsHtml() : ''
        if (prev !== d.state) renderView()
      } else if (prev !== d.state) {
        renderView()
        if (d.state === 'done') {
          loadResults(false)
          store.refreshDashboard(true).catch(() => {})
        }
      }
    },
    destroy() { for (const u of unsubs) u() },
  }
}
