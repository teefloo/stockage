// Shared client state: basket cache, status, event bus.
import { get, post } from './api.js'
import { toast } from './ui.js'

export const store = {
  status: null,
  dashboard: null,
  basket: null,
  listeners: new Map(),

  on(evt, fn) {
    if (!this.listeners.has(evt)) this.listeners.set(evt, new Set())
    this.listeners.get(evt).add(fn)
    return () => this.listeners.get(evt)?.delete(fn)
  },
  emit(evt, data) {
    const set = this.listeners.get(evt)
    if (set) for (const fn of [...set]) {
      try { fn(data) } catch (e) { console.error(e) }
    }
  },

  async refreshStatus() {
    try {
      this.status = await get('/api/status')
    } catch (e) { /* keep previous */ }
    this.emit('status', this.status)
    return this.status
  },

  async refreshDashboard(force = false) {
    this.dashboard = await get('/api/dashboard' + (force ? '?refresh=1' : ''))
    this.emit('dashboard', this.dashboard)
    return this.dashboard
  },

  async refreshBasket() {
    try {
      this.basket = await get('/api/basket')
    } catch (e) {
      this.basket = { items: [], summary: { selected: 0, effective: 0, recoverable: 0, risk: 'aucun', by_rank: {}, consequences: [], warnings: [], blocked: 0, covered: 0 }, token: null }
    }
    this.emit('basket', this.basket)
    return this.basket
  },

  basketItems() {
    return (this.basket && this.basket.items) || []
  },
  basketNodeIds() {
    const s = new Set()
    for (const it of this.basketItems()) if (it.type === 'node' && it.node_id != null && it.status !== 'stale') s.add(it.node_id)
    return s
  },
  basketPaths() {
    return this.basketItems().filter((it) => it.type === 'node' && it.node_id != null && it.status !== 'stale').map((it) => it.path)
  },
  isInBasket(nodeId) {
    return this.basketNodeIds().has(nodeId)
  },
  // True when at least one basket item is strictly inside `path`.
  hasSelectedDescendant(path) {
    if (!path) return false
    const prefix = path.endsWith('/') ? path : path + '/'
    return this.basketItems().some((it) => it.type === 'node' && it.node_id != null && it.status !== 'stale' && it.path !== path && it.path.startsWith(prefix))
  },
  count() {
    return this.status ? this.status.basket_count : this.basketItems().length
  },

  async addNodes(ids, { unlock = false, quiet = false } = {}) {
    if (!ids || !ids.length) return null
    const res = await post('/api/basket/add', { node_ids: ids, unlock })
    await this.refreshBasket()
    this.refreshStatus()
    if (!quiet) {
      const added = (res.added || []).length
      const skipped = res.skipped || []
      if (added > 0) toast(`${added} élément${added > 1 ? 's' : ''} ajouté${added > 1 ? 's' : ''} au panier.`, 'success')
      if (skipped.length === 1) toast(skipped[0].reason, '')
      else if (skipped.length > 1) toast(`${skipped.length} éléments non ajoutés : ${skipped[0].reason}`, '')
    }
    return res
  },
  async addActions(ids) {
    if (!ids || !ids.length) return null
    const res = await post('/api/basket/add', { action_ids: ids })
    await this.refreshBasket()
    this.refreshStatus()
    const added = (res.added || []).length
    if (added > 0) toast('Action ajoutée au panier. Vérifiez la simulation avant de confirmer.', 'success')
    for (const s of res.skipped || []) toast(s.reason, 'error')
    return res
  },
  async removeBasket({ basket_ids = [], node_ids = [] }) {
    await post('/api/basket/remove', { basket_ids, node_ids })
    await this.refreshBasket()
    this.refreshStatus()
  },
  async clearBasket() {
    await post('/api/basket/clear', {})
    await this.refreshBasket()
    this.refreshStatus()
  },
}
