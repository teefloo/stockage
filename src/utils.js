// Formatting, icons and small DOM helpers shared by all views.

export function esc(s) {
  return String(s == null ? '' : s)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

export function fmtBytes(n, digits = 1) {
  // Unités décimales (1 Ko = 1 000 o, 1 Go = 1 000 Mo), comme le Finder.
  n = Number(n) || 0
  const neg = n < 0
  n = Math.abs(n)
  const units = ['o', 'Ko', 'Mo', 'Go', 'To']
  let i = 0
  while (n >= 1000 && i < units.length - 1) {
    n /= 1000
    i++
  }
  let s
  if (i === 0) s = String(Math.round(n))
  else s = n.toFixed(n >= 100 ? 0 : digits)
  return (neg ? '-' : '') + s.replace('.', ',') + ' ' + units[i]
}

const NUM_FMT = new Intl.NumberFormat('fr-FR')
export function fmtNum(n) {
  return NUM_FMT.format(Number(n) || 0)
}

export function fmtDate(ts, withTime = true) {
  if (!ts) return 'Non disponible'
  const d = new Date(ts * 1000)
  if (isNaN(d.getTime())) return 'Non disponible'
  const opts = { day: '2-digit', month: 'short', year: 'numeric' }
  if (withTime) {
    opts.hour = '2-digit'
    opts.minute = '2-digit'
  }
  return d.toLocaleDateString('fr-FR', opts)
}

export function fmtDateShort(ts) {
  if (!ts) return '—'
  const d = new Date(ts * 1000)
  if (isNaN(d.getTime())) return '—'
  return d.toLocaleDateString('fr-FR', { day: '2-digit', month: 'short', year: '2-digit' })
}

export function timeAgo(ts) {
  if (!ts) return 'date inconnue'
  const diff = Date.now() / 1000 - ts
  if (diff < 0) return 'à venir'
  const d = diff / 86400
  if (d < 1) {
    const h = Math.max(1, Math.round(diff / 3600))
    return `il y a ${h} h`
  }
  if (d < 30) return `il y a ${Math.round(d)} j`
  if (d < 365) return `il y a ${Math.round(d / 30)} mois`
  return `il y a ${(d / 365).toFixed(1).replace('.', ',')} an${d >= 730 ? 's' : ''}`
}

export function ageDays(ts) {
  if (!ts) return null
  return Math.max(0, (Date.now() / 1000 - ts) / 86400)
}

// Five user-facing levels (colors). Technical ranks stay available as detail.
export const LEVELS = [
  { key: 'green', label: 'Nettoyage recommandé', short: 'Recommandé', description: 'Supprimable avec un risque faible.', color: '#18794e', bg: '#e8f5ee', dot: '#23935f', ranks: ['S', 'A'] },
  { key: 'blue', label: 'Potentiellement inutile', short: 'Potentiellement inutile', description: 'Probablement dispensable, régénérable ou réinstallable.', color: '#1d55c4', bg: '#eaf0ff', dot: '#2f6bf0', ranks: ['B'] },
  { key: 'orange', label: 'À vérifier', short: 'À vérifier', description: 'Demande votre décision.', color: '#a65f00', bg: '#fff1db', dot: '#e08a00', ranks: ['C'] },
  { key: 'red', label: 'À conserver', short: 'À conserver', description: 'Important ou risqué à supprimer.', color: '#b42318', bg: '#ffeae8', dot: '#e04338', ranks: ['D', 'F'] },
  { key: 'gray', label: 'Indéterminé', short: 'Indéterminé', description: 'Informations insuffisantes pour recommander.', color: '#5f6b7a', bg: '#f1f3f6', dot: '#98a2b3', ranks: ['?'] },
]
export const LEVEL_BY_KEY = Object.fromEntries(LEVELS.map((l) => [l.key, l]))

const LEVEL_COLORS = { green: ['#18794e', '#e8f5ee', '#23935f'], blue: ['#1d55c4', '#eaf0ff', '#1860d8'], orange: ['#a65f00', '#fff1db', '#e08a00'], red: ['#b42318', '#ffeae8', '#e04338'], gray: ['#5f6b7a', '#f1f3f6', '#98a2b3'] }

function rankColor(level, fallback) {
  const c = LEVEL_COLORS[level] || fallback
  return { color: c[0], bg: c[1], dot: c[2] }
}

export const RANKS = {
  S: { label: 'Sans risque', long: 'Nettoyage recommandé — sans risque identifié', level: 'green', ...rankColor('green') },
  A: { label: 'Recommandé', long: 'Nettoyage recommandé', level: 'green', ...rankColor('green') },
  B: { label: 'Facultatif', long: 'Potentiellement inutile', level: 'blue', ...rankColor('blue') },
  C: { label: 'À vérifier', long: 'À vérifier avant suppression', level: 'orange', ...rankColor('orange') },
  D: { label: 'Risque élevé', long: 'À conserver — risque élevé', level: 'red', ...rankColor('red') },
  F: { label: 'Protégé', long: 'À conserver — protégé', level: 'red', ...rankColor('red') },
  '?': { label: 'Indéterminé', long: 'Indéterminé', level: 'gray', ...rankColor('gray') },
}

export function levelOf(rank) {
  return (RANKS[rank] || RANKS['?']).level
}

export function levelBadge(rank, withDetail = false) {
  const r = RANKS[rank] || RANKS['?']
  const lv = LEVEL_BY_KEY[r.level] || LEVEL_BY_KEY.gray
  return `<span class="level-badge" style="--lv:${lv.color};--lvb:${lv.bg}" title="${esc(lv.description)}"><span class="level-dot" style="background:${lv.dot}"></span>${esc(lv.short)}${withDetail ? ` <span class="lv-rank">rang ${esc(rank)}</span>` : ''}</span>`
}

export const CATEGORY_COLORS = {
  systeme: '#8e8e93', applications: '#0a84ff', donnees_apps: '#5e5ce6', caches: '#30b0c7',
  logs: '#64d2ff', temporaires: '#40c8e0', documents: '#ff9f0a', telechargements: '#ffb340',
  medias: '#ff375f', dev: '#30d158', projets: '#248a3d', ia: '#bf5af2', agents_ia: '#da8fff',
  navigateurs: '#ffd60a', icloud: '#5ac8fa', sauvegardes: '#ff6482', corbeille: '#98989d',
  residus: '#ac8e68', identifiants: '#ff453a', autres: '#636366',
}

export const CATEGORY_LABELS = {
  systeme: 'Système', applications: 'Applications', donnees_apps: "Données d'applications", caches: 'Caches',
  logs: 'Logs', temporaires: 'Fichiers temporaires', documents: 'Documents', telechargements: 'Téléchargements',
  medias: 'Photos, vidéos & médias', dev: 'Développement', projets: 'Projets & Git', ia: 'Modèles IA',
  agents_ia: 'Agents IA', navigateurs: 'Navigateurs', icloud: 'iCloud', sauvegardes: 'Sauvegardes',
  corbeille: 'Corbeille', residus: 'Résidus', identifiants: 'Identifiants & clés', autres: 'Autres',
}

export function rankBadge(rank, extraClass = '') {
  const r = RANKS[rank] || RANKS['?']
  return `<span class="rank-badge ${extraClass}" style="--rc:${r.color};--rb:${r.bg}" title="${esc(r.long)}"><span class="rank-dot" style="background:${r.dot}"></span>${esc(rank)}</span>`
}

export function catDot(category) {
  return `<span class="cat-dot" style="background:${CATEGORY_COLORS[category] || '#8e8e93'}"></span>`
}

export function kindGlyph(kind, flags = 0, name = '') {
  if (kind === 3) return icon('volume', 16)
  if (kind === 2) return icon('link', 16)
  if (kind === 1) {
    if (flags & 256 || (name || '').endsWith('.app')) return icon('app', 16)
    return icon('folder', 16)
  }
  return icon('file', 16)
}

const ICONS = {
  dashboard: '<rect x="3" y="3" width="7.5" height="8.5" rx="2"/><rect x="13.5" y="3" width="7.5" height="5" rx="2"/><rect x="13.5" y="11" width="7.5" height="10" rx="2"/><rect x="3" y="14.5" width="7.5" height="6.5" rx="2"/>',
  folder: '<path d="M3 7.5A2.5 2.5 0 0 1 5.5 5h3.2c.7 0 1.3.3 1.8.8l.9 1c.3.3.7.5 1.2.5h5.9A2.5 2.5 0 0 1 21 9.8v7.7a2.5 2.5 0 0 1-2.5 2.5h-13A2.5 2.5 0 0 1 3 17.5z"/>',
  apps: '<rect x="3" y="3" width="7.5" height="7.5" rx="2"/><rect x="13.5" y="3" width="7.5" height="7.5" rx="2"/><rect x="3" y="13.5" width="7.5" height="7.5" rx="2"/><rect x="13.5" y="13.5" width="7.5" height="7.5" rx="2"/>',
  copy: '<rect x="8.5" y="8.5" width="11.5" height="11.5" rx="2.5"/><path d="M15.5 8.5V6.5A2.5 2.5 0 0 0 13 4H6.5A2.5 2.5 0 0 0 4 6.5V13a2.5 2.5 0 0 0 2.5 2.5h2"/>',
  basket: '<path d="M4 9.5h16l-1.6 8.2a2.5 2.5 0 0 1-2.5 2H8.1a2.5 2.5 0 0 1-2.5-2z"/><path d="M8 9.5 11 3.5M16 9.5 13 3.5M9.5 13.5v3M14.5 13.5v3"/>',
  journal: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
  search: '<circle cx="10.8" cy="10.8" r="6.8"/><path d="m16 16 4.5 4.5"/>',
  filter: '<path d="M4 6h16M7 12h10M10 18h4"/>',
  chevronRight: '<path d="m9 5 7 7-7 7"/>',
  chevronDown: '<path d="m5 9 7 7 7-7"/>',
  chevronLeft: '<path d="m15 5-7 7 7 7"/>',
  lock: '<rect x="5" y="10.5" width="14" height="10" rx="2.5"/><path d="M8 10.5V7.8a4 4 0 0 1 8 0v2.7"/>',
  unlock: '<rect x="5" y="10.5" width="14" height="10" rx="2.5"/><path d="M8 10.5V7.8a4 4 0 0 1 7.5-2"/>',
  trash: '<path d="M4.5 7h15M9.5 7V5a1.5 1.5 0 0 1 1.5-1.5h2A1.5 1.5 0 0 1 14.5 5v2M6.5 7l.8 11.2A2 2 0 0 0 9.3 20h5.4a2 2 0 0 0 2-1.8L17.5 7M10 11v5M14 11v5"/>',
  restore: '<path d="M4 12a8 8 0 1 0 2.6-5.9"/><path d="M4 4.5V9h4.5"/>',
  external: '<path d="M14 4h6v6M20 4l-9 9M18 14v4.5a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 4 18.5v-11A1.5 1.5 0 0 1 5.5 6H10"/>',
  play: '<path d="M7 4.8v14.4a.8.8 0 0 0 1.2.7l11.5-7.2a.8.8 0 0 0 0-1.4L8.2 4.1A.8.8 0 0 0 7 4.8z"/>',
  pause: '<rect x="6" y="4.5" width="4" height="15" rx="1.2"/><rect x="14" y="4.5" width="4" height="15" rx="1.2"/>',
  refresh: '<path d="M20 11a8 8 0 0 0-14.6-4.2L4 8.5M4 4v4.5h4.5M4 13a8 8 0 0 0 14.6 4.2L20 15.5M20 20v-4.5h-4.5"/>',
  warning: '<path d="M12 4 2.8 19.2a1 1 0 0 0 .9 1.5h16.6a1 1 0 0 0 .9-1.5z"/><path d="M12 10v4.5M12 17.5v.2"/>',
  check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
  x: '<path d="M6 6l12 12M18 6 6 18"/>',
  drive: '<rect x="3" y="7" width="18" height="10" rx="2.5"/><path d="M7 12h.01M11 12h6"/>',
  sparkles: '<path d="M12 3.5 13.8 9l5.5 1.8-5.5 1.8L12 18l-1.8-5.4L4.7 10.8 10.2 9z"/><path d="M19 16.5v3M17.5 18h3"/>',
  shield: '<path d="M12 3.5 5 6v5.5c0 4.2 2.9 7.6 7 9 4.1-1.4 7-4.8 7-9V6z"/><path d="m9 12 2.2 2.2L15.2 10"/>',
  info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5M12 8v.2"/>',
  arrowUp: '<path d="M12 19V5M6 11l6-6 6 6"/>',
  arrowDown: '<path d="M12 5v14M6 13l6 6 6-6"/>',
  file: '<path d="M6.5 3.5h7L18.5 8.5v10a2 2 0 0 1-2 2h-10a2 2 0 0 1-2-2v-13a2 2 0 0 1 2-2z"/><path d="M13.5 3.5v5h5"/>',
  link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
  app: '<rect x="4" y="4" width="16" height="16" rx="4"/><path d="M8.5 15.5 12 8l3.5 7.5M9.8 13h4.4"/>',
  volume: '<path d="M4 7.5 12 4l8 3.5v9L12 20l-8-3.5z"/><path d="M4 7.5 12 11l8-3.5M12 11v9"/>',
  tree: '<rect x="3.5" y="4" width="17" height="16" rx="2.5"/><path d="M3.5 10h17M10 10v10M14 13h3M14 16h3"/>',
  list: '<path d="M8 6.5h12M8 12h12M8 17.5h12M4 6.5h.01M4 12h.01M4 17.5h.01"/>',
  more: '<circle cx="5.5" cy="12" r="1.2"/><circle cx="12" cy="12" r="1.2"/><circle cx="18.5" cy="12" r="1.2"/>',
  eye: '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="3"/>',
  cpu: '<rect x="7" y="7" width="10" height="10" rx="2"/><path d="M9.5 3.5V7M14.5 3.5V7M9.5 17v3.5M14.5 17v3.5M3.5 9.5H7M3.5 14.5H7M17 9.5h3.5M17 14.5h3.5"/>',
  clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  minus: '<path d="M5 12h14"/>',
  broom: '<path d="m14 4 6 6M13 7l4 4-6.5 6.5a3 3 0 0 1-2.1.9H5l-1.5 1.5v-4.4c0-.8.3-1.5.9-2.1z"/>',
  hold: '<path d="M9 11V5.5a1.5 1.5 0 0 1 3 0V10m0-1.5a1.5 1.5 0 0 1 3 0V10m0-.5a1.5 1.5 0 0 1 3 0V15a5.5 5.5 0 0 1-5.5 5.5h-1.2a5 5 0 0 1-3.8-1.7L5 15.2a1.6 1.6 0 0 1 2.4-2.1L9 14.5V11z"/>',
  key: '<circle cx="8" cy="15" r="4"/><path d="m10.9 12.1 8.1-8.1M15.5 7.5l3 3M18.2 4.8l2.4 2.4"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M12 2.8v2.4M12 18.8v2.4M2.8 12h2.4M18.8 12h2.4M5.5 5.5l1.7 1.7M16.8 16.8l1.7 1.7M18.5 5.5l-1.7 1.7M7.2 16.8l-1.7 1.7"/>',
  download: '<path d="M12 4v11M7.5 10.5 12 15l4.5-4.5M5 19.5h14"/>',
  arrowRight: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  seed: '<path d="M12 21V9M12 9c0-3.5 2.5-6 7-6 0 4-2.5 6.5-7 6zM12 13c0-3-2-5-6-5 0 3.5 2 5.5 6 5z"/>',
}

export function icon(name, size = 18, cls = '') {
  const body = ICONS[name] || ICONS.info
  return `<svg class="ico ${cls}" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`
}

export function debounce(fn, ms = 200) {
  let t = null
  return (...args) => {
    clearTimeout(t)
    t = setTimeout(() => fn(...args), ms)
  }
}

export function el(html) {
  const t = document.createElement('template')
  t.innerHTML = html.trim()
  return t.content.firstElementChild
}

export function qs(sel, root = document) {
  return root.querySelector(sel)
}

export function qsa(sel, root = document) {
  return Array.from(root.querySelectorAll(sel))
}

export function pct(part, total) {
  if (!total) return 0
  return Math.max(0, Math.min(100, (part / total) * 100))
}

export function shortPath(path, max = 58) {
  if (!path) return ''
  if (path.length <= max) return path
  const parts = path.split('/')
  const tail = parts.slice(-2).join('/')
  const head = parts.slice(0, 2).join('/')
  return `${head}/…/${tail}`
}

export function parentPath(path) {
  if (!path || path === '/') return '/'
  const i = path.lastIndexOf('/')
  return i <= 0 ? '/' : path.slice(0, i)
}

export function baseName(path) {
  if (!path) return ''
  const p = path.replace(/\/+$/, '')
  const i = p.lastIndexOf('/')
  return i < 0 ? p : p.slice(i + 1)
}

export function highlight(text, q) {
  if (!q) return esc(text)
  const i = text.toLowerCase().indexOf(q.toLowerCase())
  if (i < 0) return esc(text)
  return esc(text.slice(0, i)) + '<mark>' + esc(text.slice(i, i + q.length)) + '</mark>' + esc(text.slice(i + q.length))
}
