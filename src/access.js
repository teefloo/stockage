// macOS permissions: checklist, one-click request, settings buttons.
import { get, post } from './api.js'
import { esc, icon } from './utils.js'
import { toast, openModal, closeModal } from './ui.js'

let state = null

export async function loadAccess(force = false) {
  if (state && !force) return state
  state = await get('/api/access/status')
  return state
}

export function currentAccess() {
  return state
}

// Single owner of the cached access state: the onboarding poll, the modal and
// manual refreshes all write here so leaving and re-entering the view is safe.
export function setAccess(st) {
  state = st
  return state
}


const STATE_TEXT = {
  unknown: 'Pas encore demandé',
  pending: 'En attente',
  asking: 'Demande en cours…',
  granted: 'Autorisé',
  denied: 'Refusé',
  unavailable: 'Non nécessaire',
  needed: 'À activer',
}

function isGood(it) {
  if (it.id === 'full_disk') return it.state === 'granted'
  return it.state === 'granted' || it.state === 'unavailable'
}

export function accessStats(st) {
  const items = (st && st.items) || []
  const good = items.filter(isGood).length
  const denied = items.filter((it) => it.state === 'denied').length
  return { total: items.length, good, denied, allGood: items.length > 0 && good === items.length }
}

function itemIcon(it) {
  if (it.state === 'granted') return `<span class="ac-ico ok">${icon('check', 13)}</span>`
  if (it.state === 'denied') return `<span class="ac-ico ko">${icon('x', 13)}</span>`
  if (it.state === 'asking') return `<span class="ac-ico ask" aria-hidden="true"><span class="spinner"></span></span>`
  if (it.state === 'needed') return `<span class="ac-ico wait">${icon('key', 13)}</span>`
  if (it.state === 'unavailable') return `<span class="ac-ico skip">${icon('minus', 13)}</span>`
  return `<span class="ac-ico idle" aria-hidden="true"></span>`
}

export function accessListHtml(st) {
  if (!st || !st.supported) return ''
  const running = !!st.running
  return `<ul class="access-list">${(st.items || []).map((it) => {
    const isFda = it.id === 'full_disk'
    const label = isFda && it.state === 'granted' ? 'Activé' : (STATE_TEXT[it.state] || it.state)
    let action = ''
    if (!running && (it.state === 'denied' || (isFda && it.state !== 'granted'))) {
      action = `<button class="btn sm" data-access-pane="${esc(it.pane || 'full_disk')}">${isFda ? 'Ouvrir les Réglages' : 'Réglages'}</button>`
    }
    return `<li class="access-item ${esc(it.state)}${it.id === 'full_disk' ? ' fda' : ''}">
      ${itemIcon(it)}
      <div class="ac-main">
        <div class="ac-label"><span>${esc(it.label)}</span><span class="ac-state">${esc(label)}</span></div>
        <div class="ac-detail">${esc(it.detail)}</div>
      </div>
      ${action}
    </li>`
  }).join('')}</ul>`
}

// One summary line shared by the onboarding and the access modal.
export function accessSummaryHtml(st) {
  if (!st || !st.supported || !st.requested || st.running) return ''
  const stats = accessStats(st)
  return `<div class="access-summary ${stats.allGood ? 'ok' : 'warn'}">${icon(stats.allGood ? 'check' : 'info', 15)}<span>${stats.allGood
    ? 'Tous les accès utiles sont accordés.'
    : 'Certains accès restent à régler dans les Réglages Système (bouton à droite de la ligne).'}</span></div>`
}

// Extra buttons shown once the user has opened Full Disk Access settings.
export function accessFollowupHtml(st) {
  if (!st || !st.supported || !st.requested || st.running) return ''
  const fda = (st.items || []).find((it) => it.id === 'full_disk')
  if (!fda || fda.state === 'granted') return ''
  return `<div class="access-followup">
    <div>${icon('info', 15)}<span><b>Accès complet au disque :</b> ouvrez les Réglages, activez Stockage, puis vérifiez. Un redémarrage de Stockage peut être nécessaire.</span></div>
    <div class="row wrap" style="gap:7px">
      <button class="btn sm" data-access-refresh>${icon('refresh', 13)} Vérifier</button>
      ${st.relaunchable ? `<button class="btn sm" data-access-relaunch>${icon('restore', 13)} Redémarrer Stockage</button>` : ''}
    </div>
  </div>`
}

// Wire buttons rendered by accessListHtml / accessFollowupHtml.
export function wireAccess(root, { onChange } = {}) {
  root.querySelectorAll('[data-access-pane]').forEach((b) => b.addEventListener('click', async (e) => {
    e.preventDefault()
    try {
      await post('/api/access/open-settings', { pane: b.dataset.accessPane })
      toast('Réglages Système ouverts. Activez Stockage dans la liste, puis revenez ici.')
    } catch (err) { toast(err.message, 'error') }
  }))
  root.querySelectorAll('[data-access-refresh]').forEach((b) => b.addEventListener('click', async (e) => {
    e.preventDefault()
    try {
      const next = await post('/api/access/refresh', {})
      state = next
      onChange?.(next)
    } catch (err) { toast(err.message, 'error') }
  }))
  root.querySelectorAll('[data-access-relaunch]').forEach((b) => b.addEventListener('click', async (e) => {
    e.preventDefault()
    try {
      await post('/api/access/relaunch', {})
      toast('Stockage redémarre…')
    } catch (err) { toast(err.message, 'error') }
  }))
}

// Reusable modal for the dashboard ("Gérer les accès").
export function openAccessModal() {
  let timer = null
  let st = state
  const stop = () => { if (timer) { clearInterval(timer); timer = null } }
  openModal(`<div id="access-modal-box"><div class="loading-row">Chargement des autorisations…</div></div>`, {
    label: 'Accès aux fichiers',
    onDismiss: stop,
    onMount(modal) {
      const box = modal.querySelector('#access-modal-box')
      const paint = (s) => {
        st = s
        state = s
        if (!box.isConnected) { stop(); return }
        if (!s.supported) {
          box.innerHTML = `<h3>Accès aux fichiers</h3><p>Sur Windows, aucune autorisation spéciale n'est nécessaire : Stockage lit simplement les dossiers de votre compte.</p>
            <div class="m-actions"><button class="btn primary" data-close-modal>Fermer</button></div>`
          box.querySelector('[data-close-modal]').onclick = closeModal
          return
        }
        const running = !!s.running
        box.innerHTML = `
          <div class="eyebrow">macOS · Confidentialité</div>
          <h3 style="margin-top:4px">Accès aux fichiers</h3>
          <p style="margin-top:6px">Demandez tout en une fois : macOS affiche les demandes l'une après l'autre. Vous pouvez aussi activer l'<b>accès complet au disque</b> pour lire les zones protégées (Mail, Messages, Safari, sauvegardes) et limiter les refus.</p>
          ${accessListHtml(s)}
          ${accessSummaryHtml(s)}
          ${accessFollowupHtml(s)}
          <div class="m-actions" style="justify-content:space-between;flex-wrap:wrap;gap:8px">
            <span class="muted" style="font-size:11.5px">Rien n'est envoyé à l'extérieur.</span>
            <span class="row" style="gap:7px">
              ${s.running ? `<span class="row" style="gap:6px;font-size:12px;font-weight:600"><span class="spinner"></span> Répondez aux fenêtres de macOS…</span>` : `<button class="btn tinted" data-access-request>${icon('key', 14)} ${s.requested ? 'Redemander' : 'Tout demander maintenant'}</button>`}
              <button class="btn" data-close-modal>Fermer</button>
            </span>
          </div>`
        box.querySelectorAll('[data-close-modal]').forEach((b) => { b.onclick = closeModal })
        box.querySelector('[data-access-request]')?.addEventListener('click', async () => {
          try {
            st = await post('/api/access/request', {})
            paint(st)
            startPoll()
          } catch (err) { toast(err.message, 'error') }
        })
        wireAccess(box, { onChange: paint })
      }
      const tick = async () => {
        if (!box.isConnected) { stop(); return }
        if (!st.running) { stop(); return }
        try {
          st = await get('/api/access/status')
          paint(st)
          if (!st.running) stop()
        } catch (e) { /* retry */ }
      }
      const startPoll = () => {
        stop()
        timer = setInterval(tick, 700)
      }
      get('/api/access/status').then((s) => {
        paint(s)
        if (s.running) startPoll()
      }).catch((e) => {
        if (box.isConnected) box.innerHTML = `<div class="err-box">${esc(e.message)}</div>`
      })
    },
  })
}
