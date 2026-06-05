/**
 * State Store — Panel'in yerel durumunu tutar.
 */
class StateStore {
  constructor() {
    this.agents = {};
    this.pendingPermissions = {};
    this.activities = [];
    this.selectedAgentId = null;
    this.listeners = [];
    this.maxActivities = 200;
  }

  /** WebSocket'ten gelen full state'i set et */
  setFullState(data) {
    this.agents = data.agents || {};
    this.pendingPermissions = data.pending_permissions || {};
    this._notify();
  }

  /** Tek ajan güncelle veya ekle */
  upsertAgent(agent) {
    const id = agent.id;
    this.agents[id] = { ...this.agents[id], ...agent };
    this._notify();
  }

  /** Ajan statusu güncelle */
  updateAgentStatus(agentData) {
    const id = agentData.id;
    if (this.agents[id]) {
      Object.assign(this.agents[id], agentData);
    } else {
      this.agents[id] = agentData;
    }
    this._notify();
  }

  /** Ajan sil */
  removeAgent(agentId) {
    delete this.agents[agentId];
    if (this.selectedAgentId === agentId) this.selectedAgentId = null;
    this._notify();
  }

  /** İzin isteği ekle */
  addPermission(permId, permData) {
    this.pendingPermissions[permId] = permData;
    this._notify();
  }

  /** İzin isteğini kaldır */
  removePermission(permId) {
    delete this.pendingPermissions[permId];
    this._notify();
  }

  /** Aktivite ekle */
  addActivity(activity) {
    this.activities.unshift(activity);
    if (this.activities.length > this.maxActivities) {
      this.activities = this.activities.slice(0, this.maxActivities);
    }
    this._notify();
  }

  /** Seçili ajanı değiştir */
  selectAgent(agentId) {
    this.selectedAgentId = agentId;
    this._notify();
  }

  /** Listener ekle */
  subscribe(fn) {
    this.listeners.push(fn);
    return () => { this.listeners = this.listeners.filter(l => l !== fn); };
  }

  /** Metrics hesapla */
  getMetrics() {
    const agents = Object.values(this.agents);
    const total = agents.length;
    const active = agents.filter(a => a.status === 'running' || a.status === 'creating' || a.status === 'idle').length;
    const waiting = agents.filter(a => a.status === 'waiting_permission').length;
    const completed = agents.filter(a => a.status === 'completed').length;
    const failed = agents.filter(a => a.status === 'error' || a.status === 'killed' || a.status === 'paused').length;
    const totalTokens = agents.reduce((sum, a) =>
      sum + (a.token_usage?.total || 0), 0);
    return { total, active, waiting, completed, failed, totalTokens };
  }

  /** Tüm listener'ları çağır */
  _notify() {
    this.listeners.forEach(fn => fn(this));
  }
}

const store = new StateStore();
