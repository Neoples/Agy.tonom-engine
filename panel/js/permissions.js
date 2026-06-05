/**
 * Permissions — İzin kartlarını render eder.
 */
class PermissionBar {
  constructor(containerId) {
    this.container = document.getElementById(containerId);
  }

  update(permissions, agents) {
    const permEntries = Object.entries(permissions);

    if (permEntries.length === 0) {
      this.container.classList.remove('has-pending');
      this.container.innerHTML = '<div class="perm-empty">Bekleyen izin isteği yok</div>';
      return;
    }

    this.container.classList.add('has-pending');

    this.container.innerHTML = `
      <div class="perm-header">
        <span class="perm-icon">🛡️</span>
        <span class="perm-count">${permEntries.length} İZİN BEKLİYOR</span>
      </div>
      <div class="perm-list">
        ${permEntries.map(([id, perm]) => this._renderCard(id, perm, agents)).join('')}
      </div>
    `;
  }

  _renderCard(id, perm, agents) {
    const agent = agents[perm.agent_id] || {};
    const argsStr = this._formatArgs(perm.tool_args);
    const timeStr = perm.requested_at
      ? new Date(perm.requested_at).toLocaleTimeString('tr-TR', {hour:'2-digit',minute:'2-digit',second:'2-digit'})
      : '';

    return `
      <div class="perm-card">
        <div class="perm-card-info">
          <span class="perm-agent">${agent.template_name || '?'}:${(perm.agent_id || '').slice(0, 4)}</span>
          <span class="perm-tool">🔧 ${perm.tool_name}</span>
          <span class="perm-args" title="${this._escapeHtml(argsStr)}">${argsStr.slice(0, 60)}</span>
          <span class="perm-time">${timeStr}</span>
        </div>
        <div class="perm-card-actions">
          <button class="btn btn-success btn-sm" onclick="approvePermission('${id}')">✓ İzin Ver</button>
          <button class="btn btn-danger btn-sm" onclick="denyPermission('${id}')">✕ Reddet</button>
        </div>
      </div>
    `;
  }

  _formatArgs(args) {
    if (!args || typeof args !== 'object') return '';
    const entries = Object.entries(args);
    if (entries.length === 0) return '';
    return entries.map(([k, v]) => `${k}=${typeof v === 'string' ? v.slice(0, 40) : v}`).join(', ');
  }

  _escapeHtml(str) {
    return str.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }
}
