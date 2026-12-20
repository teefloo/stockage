// Tableau de bord: capacity, breakdowns, recommendations, inaccessible zones.
import { get, post } from '../api.js'
import { store } from '../store.js'
import { esc, fmtBytes, fmtNum, fmtDate, timeAgo, icon, rankBadge, levelBadge, catDot, RANKS, LEVELS, LEVEL_BY_KEY, pct, shortPath, CATEGORY_COLORS } from '../utils.js'
import { toast, openModal, closeModal, confirmDialog } from '../ui.js'

let root, ctx, dash = null, loading = false, unsubs = []
let showAllRecs = false
let scanBusy = false

function donut(usedPct) {
  const r = 84, c = 2 * Math.PI * r, off = c * (1 - Math.max(0, Math.min(1, usedPct / 100)))
  return `<svg viewBox="0 0 210 210" width="210" height="210" aria-hidden="true">
    <defs><linearGradient id="dg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#4aa8ff"/><stop offset="1" stop-color="#0a6fe8"/></linearGradient></defs>
    <circle cx="105" cy="105" r="84" fill="none" stroke="rgba(60,60,67,.10)" stroke-width="19"/>
    <circle cx="105" cy="105" r="84" fill="none" stroke="url(#dg)" stroke-width="19" stroke-linecap="round"
      stroke-dasharray="${c.toFixed(2)}" stroke-dashoffset="${off.toFixed(2)}" transform="rotate(-90 105 105)"/>
  </svg>`
}

function onboarding(st) {
  const sc = (st && st.scan) || { state: 'none', phase: 'idle' }
  const running = sc.state === 'running'
  const paused = sc.state === 'paused' || sc.state === 'interrupted'
  const pctv = sc.units_total ? Math.min(100, (sc.units_done / sc.units_total) * 100) : 0
  const determinate = sc.phase === 'scan' && sc.units_total > 0
  const phaseLabel = {
    discovery: 'Découverte des volumes et des applications…',
    applications: 'Lecture des applications installées…',
    scan: 'Analyse des fichiers et dossiers (lecture seule)…',
    index: 'Indexation finale de la base locale…',
    enrich: 'Enrichissement : projets Git, applications, actions…',
    done: 'Terminé',
  }[sc.phase] || 'Analyse…'
  let title, text, mainBtn
  if (running) {
    title = sc.phase === 'enrich' || sc.phase === 'index' ? 'Finalisation de l’audit…' : 'Analyse de votre stockage en cours…'
    text = 'Lecture seule : aucun fichier n’est modifié, déplacé ou supprimé. Vous pouvez mettre l’analyse en pause à tout moment, elle reprendra là où elle s’est arrêtée.'
    mainBtn = `<button class="btn" id="ob-pause">${icon('pause', 15)} Mettre en pause</button>`
  } else if (paused) {
    title = 'Analyse en pause'
    text = `L’index local est conservé (${fmtNum(sc.entries || 0)} entrées déjà analysées). Reprenez l’analyse pour terminer l’inventaire.`
    mainBtn = `<button class="btn primary lg" id="ob-start">${icon('play', 15)} Reprendre l’analyse</button>`
  } else if (sc.state === 'error') {
    title = 'L’analyse a rencontré une erreur'
    text = 'L’index partiel est conservé. Vous pouvez reprendre l’analyse ou relancer une analyse complète.'
    mainBtn = `<button class="btn primary lg" id="ob-start">${icon('play', 15)} Reprendre l’analyse</button>`
  } else {
    title = 'Auditez votre stockage en toute sécurité'
    text = 'Inventaire complet des volumes, dossiers et fichiers cachés de cet ordinateur. Tout est lu en lecture seule et indexé localement — rien n’est envoyé à l’extérieur.'
    mainBtn = `<button class="btn primary lg" id="ob-start">${icon('sparkles', 15)} Démarrer l’analyse</button>`
  }
  return `
    <div class="onboarding fade-in">
      <div class="card onboard-card">
        <div class="o-ico">${icon('drive', 32)}</div>
        <h2>${esc(title)}</h2>
        <p>${esc(text)}</p>
        ${running ? `
          <div class="progress ${determinate ? '' : 'indeterminate'}"><span style="width:${pctv.toFixed(1)}%"></span></div>
          <div class="stat-inline">
            <span><b>${esc(phaseLabel)}</b></span>
          </div>
          <div class="stat-inline">
            <span><b>${fmtNum(sc.units_done || 0)}</b> / ${fmtNum(sc.units_total || 0)} unités</span>
            <span><b>${fmtNum(sc.entries || 0)}</b> entrées</span>
            <span><b>${fmtBytes(sc.bytes || 0)}</b> lus</span>
            <span><b>${fmtNum(sc.errors || 0)}</b> accès refusés</span>
          </div>
          ${sc.current ? `<div class="onboard-current">${esc(sc.current)}</div>` : ''}
        ` : ''}
        ${sc.state === 'error' && sc.error ? `<div class="err-box" style="margin-top:16px;text-align:left">${esc(sc.error)}</div>` : ''}
        <div class="row" style="justify-content:center;margin-top:22px;gap:8px">
          ${mainBtn}
          ${running ? `<button class="btn lg" id="ob-cancel">Arrêter</button>` : ''}
        </div>
        <div class="feature-row">
          <div class="f">${icon('shield', 17)}<div><b>Lecture seule</b><br>Analyse sans aucune modification des données.</div></div>
          <div class="f">${icon('sparkles', 17)}<div><b>Classement clair</b><br>Cinq niveaux de couleur, chacun avec une explication concrète.</div></div>
          <div class="f">${icon('restore', 17)}<div><b>Corbeille & journal</b><br>Confirmation explicite, corbeille, restauration possible.</div></div>
        </div>
      </div>
    </div>`
}

function wireOnboarding() {
  const start = root.querySelector('#ob-start')
  if (start) start.onclick = async () => {
    if (scanBusy) return
    scanBusy = true
    start.disabled = true
    try {
      await post('/api/scan/start', { mode: 'resume' })
      await store.refreshStatus()
      renderState()
    } catch (e) { toast(e.message, 'error') }
    scanBusy = false
  }
  const pause = root.querySelector('#ob-pause')
  if (pause) pause.onclick = async () => {
    try { await post('/api/scan/pause', {}); await store.refreshStatus(); renderState() } catch (e) { toast(e.message, 'error') }
  }
  const cancel = root.querySelector('#ob-cancel')
  if (cancel) cancel.onclick = async () => {
    try { await post('/api/scan/cancel', {}); await store.refreshStatus(); renderState() } catch (e) { toast(e.message, 'error') }
  }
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

function recRow(r) {
  return `<div class="rec-card">
    <div class="r-body">
      <div class="r-title">${levelBadge(r.rank, true)}<span>${esc(r.label || r.name)}</span>
        ${r.name && r.name !== r.label ? `<span class="muted" style="font-weight:500;font-size:12px">· ${esc(r.name)}</span>` : ''}</div>
      <div class="r-path" title="${esc(r.path || '')}">${esc(r.path || '')}</div>
      <div class="r-desc">${esc(r.summary || '')}</div>
      <div class="r-desc muted" style="margin-top:3px;display:flex;flex-wrap:wrap;gap:12px">
        ${r.mtime ? `<span>Modifié ${esc(timeAgo(r.mtime))}</span>` : ''}
        <span>Espace récupérable : ${esc(fmtBytes(r.psize))}</span>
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
  return `<div class="rec-card">
    <div class="r-body">
      <div class="r-title">${levelBadge(a.rank, true)}<span>${esc(a.title)}</span><span class="chip blue">Action contrôlée</span></div>
      <div class="r-path">${esc(a.path || '')}</div>
      <div class="r-desc">${esc(a.description || '')}</div>
      ${sample ? `<div class="r-desc muted" style="margin-top:3px;font-family:var(--mono);font-size:10.5px">${esc(sample)}</div>` : ''}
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
    onMount(modal) {
      modal.querySelector('[data-act="close"]').onclick = closeModal
      get('/api/errors').then((res) => {
        const box = modal.querySelector('#err-list')
        if (!box) return
        box.innerHTML = `<div style="max-height:320px;overflow:auto;border:1px solid var(--line);border-radius:10px">
          ${res.errors.map((e) => `<div style="padding:7px 10px;border-bottom:1px solid var(--line);font-size:11.5px">
            <div class="mono" style="word-break:break-all">${esc(e.path)}</div>
            <div class="muted" style="font-size:11px;margin-top:2px">${esc((e.err || '').replace(/^PermissionError: /, ''))}</div>
          </div>`).join('')}
          ${res.total > res.errors.length ? `<div class="loading-row">… et ${fmtNum(res.total - res.errors.length)} autres entrées</div>` : ''}
        </div>`
      }).catch((e) => { const box = modal.querySelector('#err-list'); if (box) box.innerHTML = `<div class="err-box">${esc(e.message)}</div>` })
    },
  })
}

function renderDashboard() {
  const d = dash
  const v = d.volumes || {}
  const total = v.total || 0, used = v.used || 0, free = v.free || 0
  const usedPct = total ? (used / total) * 100 : 0
  const rec = d.recoverable || {}
  const recs = showAllRecs ? d.recommendations : d.recommendations.slice(0, 8)
  const catTotal = d.categories.reduce((s, c) => s + c.psize, 0) || 1
  const levels = (d.levels && d.levels.length ? d.levels : LEVELS.map((l) => ({ ...l, psize: 0, files: 0, selectable: 0 })))
  const levelTotal = levels.reduce((s, l) => s + l.psize, 0) || 1
  const platform = (store.status && store.status.platform) || {}
  const osLabel = platform.os_label || 'Ordinateur'
  const vi = d.volumes_raw || {}
  const snapCount = (vi.snapshots || []).length
  const tm = vi.tm_destinations
  const imgCount = (vi.mounted_images || []).length
  const dup = d.duplicates || {}
  const errs = d.inaccessible || { count: 0, samples: [] }

  root.innerHTML = `
  <div class="stack fade-in">
    <div class="grid" style="grid-template-columns: 1.5fr 1fr">
      <div class="card hero">
        <div class="donut-wrap">
          ${donut(usedPct)}
          <div class="donut-center">
            <div class="p num">${Math.round(usedPct)} %</div>
            <div class="l">utilisé · ${fmtBytes(free)} libres</div>
          </div>
        </div>
        <div>
          <div class="row" style="margin-bottom:12px">
            <h2 style="font-size:17px">Stockage principal</h2>
            <span class="chip gray">${esc(osLabel)}${platform.machine ? ' · ' + esc(platform.machine) : ''}</span>
          </div>
          <div class="hero-stats">
            <div class="hstat"><div class="l">${icon('drive', 13)} Capacité totale</div><div class="v num">${fmtBytes(total)}</div><div class="s">Volume de démarrage</div></div>
            <div class="hstat"><div class="l">${icon('dashboard', 13)} Espace utilisé</div><div class="v num">${fmtBytes(used)}</div><div class="s">${Math.round(100 - usedPct)} % libre</div></div>
            <div class="hstat"><div class="l">${icon('sparkles', 13)} Espace disponible</div><div class="v num" style="color:${free / (total || 1) < 0.1 ? '#c9342b' : '#18794e'}">${fmtBytes(free)}</div><div class="s">Mis à jour à l’instant</div></div>
          </div>
          <div class="hero-note">${icon('info', 15)}<div>
            L’audit a indexé <b>${fmtBytes(d.scanned.psize)}</b> de données (${fmtNum(d.scanned.files)} fichiers, ${fmtNum(d.scanned.dirs)} dossiers).
            L’espace utilisé (${fmtBytes(used)}) comprend aussi le système, les instantanés et les zones non accessibles ci-dessous.
          </div></div>
        </div>
      </div>
      <div class="card card-pad">
        <div class="card-head"><h3>${icon('shield', 16)} Ce que vous pouvez récupérer</h3><span class="hint">${fmtNum(d.scanned.files)} fichiers analysés</span></div>
        <div class="kpi" style="padding:0;border:none;box-shadow:none">
          <div class="k-val num" style="margin-top:0">${fmtBytes(rec.green || 0)}</div>
          <div class="k-sub">nettoyage recommandé <b>· estimation</b></div>
        </div>
        <div class="divider"></div>
        ${levels.filter((l) => l.key !== 'gray').map((l) => `<div class="row" style="justify-content:space-between;padding:3px 0">
          <span class="row" style="gap:7px">${levelBadge((l.ranks || [])[0] || '?')} <span class="muted" style="font-size:11.5px">${esc(l.description || '')}</span></span>
          <b class="num" style="white-space:nowrap">${fmtBytes(l.key === 'green' ? (rec.green || 0) : (l.key === 'blue' ? (l.selectable || 0) : l.psize))}</b></div>`).join('')}
        ${rec.optional_locked ? `<div style="margin:2px 0 4px 0;font-size:11px;color:var(--ink-3);line-height:1.35">dont ${fmtBytes(rec.optional_locked)} verrouillés — déverrouillage explicite requis</div>` : ''}
        <div class="divider"></div>
        <div class="row wrap" style="gap:7px">
          <button class="btn sm tinted" id="go-rec">${icon('sparkles', 14)} Voir les recommandations</button>
          <button class="btn sm" id="go-dup">${icon('copy', 14)} Doublons${dup.wasted ? ' · ' + fmtBytes(dup.wasted) : ''}</button>
        </div>
      </div>
    </div>

    <div class="grid" style="grid-template-columns: 1.45fr 1fr">
      <div class="card card-pad">
        <div class="card-head"><h3>Répartition par catégorie</h3><span class="hint">taille physique réelle (blocs disque)</span></div>
        ${d.categories.slice(0, 12).map((c) => `
          <div class="cat-row" data-cat="${esc(c.key)}" style="cursor:pointer" title="Explorer la catégorie ${esc(c.label)}">
            <div class="nm">${catDot(c.key)}<span>${esc(c.label)}</span></div>
            <div class="track"><span style="width:${pct(c.psize, catTotal).toFixed(2)}%;background:${c.color || CATEGORY_COLORS[c.key] || '#8e8e93'}"></span></div>
            <div class="sz num">${fmtBytes(c.psize)}</div>
            <div class="pc num">${(pct(c.psize, catTotal)).toFixed(1)} %</div>
          </div>`).join('')}
        ${d.categories.length > 12 ? `<div class="hint muted" style="margin-top:8px">+ ${d.categories.length - 12} autres catégories plus petites</div>` : ''}
      </div>
      <div class="card card-pad">
        <div class="card-head"><h3>Répartition par niveau</h3><span class="hint">5 niveaux</span></div>
        <div class="rank-bar">
          ${levels.filter((l) => l.psize > 0).map((l) => `<span style="width:${pct(l.psize, levelTotal).toFixed(2)}%;background:${LEVEL_BY_KEY[l.key] ? LEVEL_BY_KEY[l.key].dot : '#8e8e93'}" title="${esc(l.label)} : ${fmtBytes(l.psize)}"></span>`).join('')}
        </div>
        <div class="rank-legend">
          ${levels.map((l) => `<div class="rank-leg" data-level="${esc(l.key)}" style="cursor:pointer" title="${esc(l.description || '')}">
            ${levelBadge((l.ranks || ['?'])[0])}<span class="nm">${esc(l.label)}</span><span class="v num">${fmtBytes(l.psize)}</span></div>`).join('')}
        </div>
        <div class="divider"></div>
        <div class="ins-text muted" style="font-size:11.5px">
          Chaque niveau est justifié par l’usage réel, les dépendances, l’ancienneté, la taille et le coût de régénération. Les éléments « à conserver » protégés ne peuvent jamais être ajoutés au panier.
        </div>
      </div>
    </div>

    <div class="section-title">${icon('sparkles', 15)} Recommandations de nettoyage <span class="line"></span><span class="hint" style="text-transform:none;letter-spacing:0;font-weight:500">${d.recommendations.length} pistes · rien n’est supprimé sans votre confirmation</span></div>
    <div class="rec-list">
      ${recs.map(recRow).join('') || '<div class="empty-state">Aucune recommandation disponible.</div>'}
      ${d.actions.map(actionRow).join('')}
    </div>
    ${d.recommendations.length > 8 ? `<div style="text-align:center"><button class="btn sm ghost" id="toggle-recs">${showAllRecs ? 'Réduire la liste' : `Afficher les ${d.recommendations.length} recommandations`}</button></div>` : ''}

    <div class="grid cols-2">
      <div class="card card-pad">
        <div class="card-head"><h3>Dossiers les plus volumineux</h3><span class="hint">hors système</span></div>
        ${d.top_folders.slice(0, 9).map((f) => `
          <div class="list-row" data-goto-node="${f.id}" style="cursor:pointer">
            <div class="ico-wrap">${icon(f.is_app ? 'app' : f.kind === 0 ? 'file' : f.kind === 3 ? 'volume' : 'folder', 17)}</div>
            <div class="l-main"><div class="l-name">${esc(f.name || f.path || '/')}</div><div class="l-sub">${esc(shortPath(f.path || '', 52))} · ${esc(f.label || f.rule)}</div></div>
            <div class="l-meta">${rankBadge(f.rank)}<span class="l-size num">${fmtBytes(f.psize)}</span></div>
          </div>`).join('')}
      </div>
      <div class="card card-pad">
        <div class="card-head"><h3>Applications les plus volumineuses</h3><span class="hint">${d.app_count} applications</span></div>
        ${d.top_apps.slice(0, 8).map((a, i) => `
          <div class="list-row" data-open-app="${esc(a.bundle_id)}" style="cursor:pointer">
            <div class="ico-wrap" style="background:linear-gradient(145deg,#eef4ff,#dbe8ff);color:#0a6fe8;font-weight:700">${esc((a.name || '?').slice(0, 1).toUpperCase())}</div>
            <div class="l-main"><div class="l-name">${esc(a.name)} ${a.running ? '<span class="chip green" style="margin-left:4px">En cours</span>' : ''}</div>
              <div class="l-sub">App ${fmtBytes(a.psize)}${a.related ? ' + données ' + fmtBytes(a.related) : ''} · ${a.last_used ? 'utilisée ' + timeAgo(a.last_used) : 'dernière utilisation inconnue'}</div></div>
            <span class="l-size num">${fmtBytes(a.total)}</span>
          </div>`).join('')}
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
        <div class="row" style="margin-top:12px">
          <button class="btn sm" id="rescan-btn">${icon('refresh', 14)} Relancer une analyse complète</button>
        </div>
      </div>
      <div class="card card-pad">
        <div class="card-head"><h3>Zones inaccessibles & limites</h3><span class="hint">${fmtNum(errs.count)} refus d’accès</span></div>
        ${errs.count ? `<div class="warn-box" style="margin-bottom:10px">${icon('lock', 16)}<div>Le système a refusé l’accès à <b>${fmtNum(errs.count)} emplacements</b> (permissions ou zones protégées). Leur contenu n’est pas indexé et aucune protection n’a été contournée.</div></div>
          <div style="display:flex;flex-direction:column;gap:3px">
            ${errs.samples.slice(0, 4).map((e) => `<div class="mono" style="color:var(--ink-3);white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(e.path)}</div>`).join('')}
          </div>
          <div style="margin-top:10px"><button class="btn sm" id="all-errors">Voir les ${fmtNum(errs.count)} zones inaccessibles</button></div>` : '<div class="ins-text">Aucun accès refusé pendant l’analyse.</div>'}
        <div class="divider"></div>
        <div class="ins-text" style="font-size:11.5px;color:var(--ink-3);line-height:1.55">
          <b>Tailles :</b> espace réellement alloué sur disque, unités décimales (1 Go = 1 000 Mo). Liens physiques comptés une fois, liens symboliques jamais suivis, fichiers creux et fichiers cloud signalés.<br>
          <b>Dates :</b> création, modification et dernier accès sont distincts ; « dernière utilisation réelle » n’est affichée que lorsqu’elle est fournie par le système, jamais déduite de l’accès.<br>
          <b>Limites :</b> clones de disque non détectés, contenu de la corbeille non indexé, date de dernier accès peu fiable.
        </div>
      </div>
    </div>
  </div>`

  // interactions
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
  root.querySelector('#go-rec')?.addEventListener('click', () => { root.querySelector('.section-title')?.scrollIntoView({ behavior: 'smooth', block: 'start' }) })
  root.querySelector('#go-dup')?.addEventListener('click', () => ctx.navigate('#/duplicates'))
  root.querySelector('#all-errors')?.addEventListener('click', () => showAllErrors(errs.count))
  root.querySelector('#rescan-btn')?.addEventListener('click', async () => {
    const ok = await confirmDialog({
      title: 'Relancer une analyse complète ?',
      html: 'L’index local actuel (tailles, classifications, empreintes de doublons) sera reconstruit. Le panier sera vidé. Le journal et l’historique de la corbeille sont conservés. L’analyse dure environ 2 minutes, en lecture seule.',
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
  })
  syncAddButtons()
}

function renderState() {
  const st = store.status
  const scanState = st && st.scan && st.scan.state
  if (!st || scanState !== 'done') {
    root.innerHTML = onboarding(st)
    wireOnboarding()
    return
  }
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
  dash = null
  showAllRecs = false
  unsubs = []
  unsubs.push(store.on('basket', () => { if (root.querySelector('[data-add-node]')) syncAddButtons() }))
  unsubs.push(store.on('dashboard', (d) => { if (d) { dash = d; if (store.status && store.status.scan && store.status.scan.state === 'done') renderDashboard() } }))
  const scanState = store.status && store.status.scan && store.status.scan.state
  if (scanState === 'done') load()
  else renderState()
  let lastState = scanState
  let lastPhase = store.status && store.status.scan && store.status.scan.phase
  return {
    onStatus(st) {
      const s = st && st.scan ? st.scan.state : 'none'
      const p = st && st.scan ? st.scan.phase : ''
      if (s !== 'done') {
        if (s !== lastState || p !== lastPhase || s === 'running') renderState()
      } else if (lastState !== 'done' || !dash) {
        load()
      }
      lastState = s
      lastPhase = p
    },
    destroy() { for (const u of unsubs) u() },
  }
}
