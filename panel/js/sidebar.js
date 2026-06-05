/**
 * Sidebar — Seçili ajan detayları ve kontrol.
 */
class Sidebar {
  constructor(containerId) {
    this.container = document.getElementById(containerId);
  }

  update(agents, selectedId) {
    const injectTextarea = document.getElementById('inject-msg');
    const savedValue = injectTextarea ? injectTextarea.value : '';
    const isFocused = document.activeElement === injectTextarea;

    if (!selectedId || !agents[selectedId]) {
      this.container.innerHTML = `
        <div class="section-label">AJAN DETAY</div>
        <div class="sidebar-empty">
          <div class="empty-icon">◇</div>
          <p>Detay görmek için haritadan bir ajan seçin</p>
        </div>`;
      return;
    }

    const a = agents[selectedId];
    const statusLabels = {
      creating: '🔵 Oluşturuluyor', running: '🟢 Çalışıyor',
      idle: '⚪ Boşta', waiting_permission: '🟣 İzin bekliyor',
      paused: '⏸️ Duraklatıldı', killed: '💀 Öldürüldü',
      error: '🔴 Hata', completed: '✅ Tamamlandı'
    };

    const isActive = ['running', 'waiting_permission', 'paused', 'idle'].includes(a.status);

    this.container.innerHTML = `
      <div class="section-label">AJAN DETAY</div>
      <div class="sidebar-header">
        <div class="sidebar-title">
          <span class="status-dot" style="background:${this._getColor(a.status)}"></span>
          <h3>${a.name ? a.name : `${a.template_name}:${a.id.slice(0, 6)}`}</h3>
        </div>
        <span class="status-badge ${a.status}">${statusLabels[a.status] || a.status}</span>
      </div>

      <div class="sidebar-info">
        <div class="info-row"><label>ID</label><span class="mono">${a.id}</span></div>
        <div class="info-row"><label>Şablon</label><span>${a.template_name}</span></div>
        <div class="info-row"><label>Görev</label><span>${(a.task || '').slice(0, 120)}</span></div>
        <div class="info-row"><label>Durum</label><span>${a.current_action || '-'}</span></div>
        ${a.current_tool ? `<div class="info-row"><label>Aktif Tool</label><span class="mono">${a.current_tool}</span></div>` : ''}
        <div class="info-row"><label>Oluşturma</label><span class="mono">${this._formatTime(a.created_at)}</span></div>
        <div class="info-row"><label>Güncelleme</label><span class="mono">${this._formatTime(a.updated_at)}</span></div>
        ${a.parent_id ? `<div class="info-row"><label>Parent</label><span class="mono">${a.parent_id.slice(0, 6)}</span></div>` : ''}
        ${a.children_ids?.length ? `<div class="info-row"><label>Alt Ajanlar</label><span>${a.children_ids.length} ajan</span></div>` : ''}
        <div class="info-row"><label>Token</label><span class="mono">${(a.token_usage?.total || 0).toLocaleString()}</span></div>
        ${a.error_message ? `<div class="info-row error"><label>Hata</label><span>${a.error_message}</span></div>` : ''}
      </div>

      <div class="sidebar-actions">
        ${isActive ? `
          <button class="btn btn-warn btn-sm" onclick="pauseAgent('${a.id}')">⏸ Duraklat</button>
          <button class="btn btn-danger btn-sm" onclick="killAgent('${a.id}')">⛔ Öldür</button>
        ` : ''}
        ${a.status === 'paused' ? `
          <button class="btn btn-success btn-sm" onclick="resumeAgent('${a.id}')">▶ Devam</button>
          <button class="btn btn-danger btn-sm" onclick="killAgent('${a.id}')">⛔ Öldür</button>
        ` : ''}
      </div>

      ${isActive ? `
      <div class="sidebar-message">
        <textarea id="inject-msg" rows="2" placeholder="Ajana mesaj enjekte et..."></textarea>
        <button class="btn btn-sm" onclick="injectMessage('${a.id}')">📨 Enjekte Et</button>
      </div>` : ''}
    `;

    const newInjectTextarea = document.getElementById('inject-msg');
    if (newInjectTextarea) {
      newInjectTextarea.value = savedValue;
      if (isFocused) {
        newInjectTextarea.focus();
      }
    }
  }

  _getColor(status) {
    const colors = {
      running: '#34d399', waiting_permission: '#a78bfa',
      paused: '#fbbf24', killed: '#f87171', error: '#f87171',
      completed: '#4f8ff7', creating: '#525d72', idle: '#8b95a8'
    };
    return colors[status] || '#525d72';
  }

  _formatTime(iso) {
    if (!iso) return '-';
    try {
      return new Date(iso).toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
    } catch { return iso; }
  }
}
