// Toasts, dialogs and hold-to-confirm button.
import { esc, icon } from './utils.js'

let toastBox = null
function ensureToasts() {
  if (!toastBox) {
    toastBox = document.createElement('div')
    toastBox.className = 'toasts'
    toastBox.setAttribute('role', 'status')
    toastBox.setAttribute('aria-live', 'polite')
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

let lastFocus = null
let keyHandler = null

export function closeModal() {
  const m = document.querySelector('.modal-backdrop')
  if (m) {
    const dismiss = m._dismiss
    m.remove()
    if (keyHandler) {
      document.removeEventListener('keydown', keyHandler)
      keyHandler = null
    }
    document.body.classList.remove('modal-open')
    if (lastFocus && typeof lastFocus.focus === 'function' && document.contains(lastFocus)) {
      try { lastFocus.focus() } catch (e) { /* ignore */ }
    }
    lastFocus = null
    if (typeof dismiss === 'function') {
      try { dismiss() } catch (e) { /* ignore */ }
    }
  }
}

// Trap Tab inside the modal so keyboard users stay in the dialog.
function trapFocus(modal, e) {
  if (e.key !== 'Tab') return
  const f = [...modal.querySelectorAll('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])')]
    .filter((el) => !el.disabled && el.offsetParent !== null)
  if (!f.length) return
  const first = f[0]
  const last = f[f.length - 1]
  if (e.shiftKey && document.activeElement === first) {
    e.preventDefault()
    last.focus()
  } else if (!e.shiftKey && document.activeElement === last) {
    e.preventDefault()
    first.focus()
  }
}

export function openModal(innerHtml, { onMount, onDismiss, label = 'Boîte de dialogue' } = {}) {
  closeModal()
  lastFocus = document.activeElement
  const back = document.createElement('div')
  back.className = 'modal-backdrop'
  back.innerHTML = `<div class="modal" role="dialog" aria-modal="true" aria-label="${esc(label)}" tabindex="-1">${innerHtml}</div>`
  const modal = back.querySelector('.modal')
  let closed = false
  const finish = () => {
    if (closed) return
    closed = true
    back.remove()
    if (keyHandler) {
      document.removeEventListener('keydown', keyHandler)
      keyHandler = null
    }
    document.body.classList.remove('modal-open')
    if (lastFocus && typeof lastFocus.focus === 'function' && document.contains(lastFocus)) {
      try { lastFocus.focus() } catch (e) { /* ignore */ }
    }
    lastFocus = null
    if (onDismiss) {
      try { onDismiss() } catch (e) { /* ignore */ }
    }
  }
  back._dismiss = finish
  keyHandler = (e) => {
    if (e.key === 'Escape') {
      e.preventDefault()
      finish()
    } else {
      trapFocus(modal, e)
    }
  }
  document.addEventListener('keydown', keyHandler)
  back.addEventListener('mousedown', (e) => {
    if (e.target === back) finish()
  })
  document.body.appendChild(back)
  document.body.classList.add('modal-open')
  if (onMount) onMount(modal, finish)
  setTimeout(() => {
    if (modal.contains(document.activeElement)) return
    const auto = modal.querySelector('[data-autofocus]')
    const target = auto || modal.querySelector('button, [href], input, select, textarea') || modal
    try { target.focus() } catch (e) { /* ignore */ }
  }, 30)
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
       ${requireText ? `<div class="m-field"><label class="sr-only" for="${inputId}">Saisissez ${esc(requireText)}</label><input class="input" id="${inputId}" placeholder="${esc(requireText)}" autocomplete="off" spellcheck="false" data-autofocus></div>` : ''}
       <div class="m-actions">
         <button class="btn" data-act="cancel">Annuler</button>
         <button class="btn ${danger ? 'danger-solid' : 'primary'}" data-act="ok" ${requireText ? 'disabled' : ''} data-autofocus>${esc(confirmLabel)}</button>
       </div>`,
      {
        label: title,
        onDismiss() { if (!done) { done = true; resolve(false) } },
        onMount(modal) {
          const okBtn = modal.querySelector('[data-act="ok"]')
          modal.querySelector('[data-act="cancel"]').onclick = () => finish(false)
          okBtn.onclick = () => finish(true)
          if (requireText) {
            const inp = modal.querySelector('#' + inputId)
            inp.oninput = () => { okBtn.disabled = inp.value.trim() !== requireText }
            inp.onkeydown = (e) => { if (e.key === 'Enter' && !okBtn.disabled) finish(true) }
          }
        },
      }
    )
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
      label?.setAttribute('aria-hidden', 'true')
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
      label.innerHTML = `${label.dataset.orig}<span class="hold-more"> — maintenez…</span>`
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
