// Toasts, dialogs and hold-to-confirm button.
import { esc, icon } from './utils.js'

let toastBox = null
function ensureToasts() {
  if (!toastBox) {
    toastBox = document.createElement('div')
    toastBox.className = 'toasts'
    document.body.appendChild(toastBox)
  }
  return toastBox
}

export function toast(message, type = '', ms = 3400) {
  const box = ensureToasts()
  const t = document.createElement('div')
  t.className = 'toast ' + type
  const ic = type === 'error' ? 'warning' : type === 'success' ? 'check' : 'info'
  t.innerHTML = `${icon(ic, 16)}<span>${esc(message)}</span>`
  box.appendChild(t)
  setTimeout(() => {
    t.style.transition = 'opacity .25s, transform .25s'
    t.style.opacity = '0'
    t.style.transform = 'translateY(6px)'
    setTimeout(() => t.remove(), 260)
  }, ms)
}

export function closeModal() {
  const m = document.querySelector('.modal-backdrop')
  if (m) m.remove()
}

export function openModal(innerHtml, { onMount } = {}) {
  closeModal()
  const back = document.createElement('div')
  back.className = 'modal-backdrop'
  back.innerHTML = `<div class="modal" role="dialog" aria-modal="true">${innerHtml}</div>`
  back.addEventListener('mousedown', (e) => {
    if (e.target === back) closeModal()
  })
  const onKey = (e) => {
    if (e.key === 'Escape') {
      closeModal()
      document.removeEventListener('keydown', onKey)
    }
  }
  document.addEventListener('keydown', onKey)
  document.body.appendChild(back)
  if (onMount) onMount(back.querySelector('.modal'), () => {
    back.remove()
    document.removeEventListener('keydown', onKey)
  })
  return back
}

export function confirmDialog({ title, html, confirmLabel = 'Confirmer', danger = false, requireText = null }) {
  return new Promise((resolve) => {
    let done = false
    const finish = (v) => {
      if (done) return
      done = true
      closeModal()
      resolve(v)
    }
    const inputId = 'confirm-text-' + Math.random().toString(36).slice(2, 7)
    openModal(
      `<h3>${esc(title)}</h3>
       <p style="margin-top:6px">${html}</p>
       ${requireText ? `<div class="m-field"><input class="input" id="${inputId}" placeholder="${esc(requireText)}" autocomplete="off" spellcheck="false"></div>` : ''}
       <div class="m-actions">
         <button class="btn" data-act="cancel">Annuler</button>
         <button class="btn ${danger ? 'danger-solid' : 'primary'}" data-act="ok" ${requireText ? 'disabled' : ''}>${esc(confirmLabel)}</button>
       </div>`,
      {
        onMount(modal, close) {
          const okBtn = modal.querySelector('[data-act="ok"]')
          modal.querySelector('[data-act="cancel"]').onclick = () => finish(false)
          okBtn.onclick = () => finish(true)
          if (requireText) {
            const inp = modal.querySelector('#' + inputId)
            inp.oninput = () => { okBtn.disabled = inp.value.trim() !== requireText }
            inp.onkeydown = (e) => { if (e.key === 'Enter' && !okBtn.disabled) finish(true) }
            setTimeout(() => inp.focus(), 30)
          }
          modal._dismiss = () => finish(false)
        },
      }
    )
    const back = document.querySelector('.modal-backdrop')
    if (back) back.addEventListener('mousedown', (e) => { if (e.target === back) finish(false) })
  })
}

// Press-and-hold button. Fires onComplete() after `duration` ms of continuous hold.
export function attachHold(btn, { duration = 1800, onStart, onCancel, onComplete }) {
  let raf = null
  let start = 0
  let holding = false
  const fill = btn.querySelector('.hold-fill')
  const label = btn.querySelector('.hold-label')

  function restoreLabel() {
    if (label && label.dataset.orig) label.innerHTML = label.dataset.orig
  }

  function frame(ts) {
    if (!holding) return
    if (!start) start = ts
    const p = Math.min(1, (ts - start) / duration)
    if (fill) fill.style.width = (p * 100).toFixed(1) + '%'
    if (p >= 1) {
      // Maintien complet : on réarme le bouton avant onComplete (qui peut
      // décider de ne rien exécuter, par exemple si le jeton a expiré).
      holding = false
      btn.classList.remove('holding')
      btn.classList.add('release')
      if (fill) fill.style.width = '0%'
      restoreLabel()
      onComplete?.()
      return
    }
    raf = requestAnimationFrame(frame)
  }

  function begin(e) {
    if (btn.disabled || holding) return
    if (e && e.button !== undefined && e.button !== 0) return
    e?.preventDefault?.()
    holding = true
    start = 0
    btn.classList.add('holding')
    if (label) {
      if (!label.dataset.orig) label.dataset.orig = label.innerHTML
      // On garde la classe .hold-label : seul le contenu change pendant le maintien.
      label.innerHTML = `${label.dataset.orig}<span style="opacity:.75"> — maintenez…</span>`
    }
    onStart?.()
    try { btn.setPointerCapture?.(e.pointerId) } catch (err) { /* ignore */ }
    raf = requestAnimationFrame(frame)
  }

  function end(completed = false) {
    if (!holding && !completed) return
    holding = false
    cancelAnimationFrame(raf)
    btn.classList.remove('holding', 'release')
    if (fill) fill.style.width = '0%'
    restoreLabel()
    if (!completed) onCancel?.()
  }

  btn.addEventListener('pointerdown', begin)
  btn.addEventListener('pointerup', () => end(false))
  btn.addEventListener('pointercancel', () => end(false))
  btn.addEventListener('pointerleave', () => end(false))
  btn.addEventListener('contextmenu', (e) => e.preventDefault())
  btn.addEventListener('keydown', (e) => {
    if ((e.key === ' ' || e.key === 'Enter') && !e.repeat) begin(e)
  })
  btn.addEventListener('keyup', (e) => {
    if (e.key === ' ' || e.key === 'Enter') end(false)
  })
  return { reset: () => end(false) }
}

export function rankChip(rank) {
  const map = {
    S: ['Nettoyage recommandé', 'green'], A: ['Nettoyage recommandé', 'green'],
    B: ['Potentiellement inutile', 'blue'], C: ['À vérifier', 'orange'],
    D: ['À conserver', 'red'], F: ['À conserver', 'red'], '?': ['Indéterminé', 'gray'],
  }
  const m = map[rank] || map['?']
  return `<span class="chip ${m[1]}">Rang ${esc(rank)} · ${m[0]}</span>`
}
