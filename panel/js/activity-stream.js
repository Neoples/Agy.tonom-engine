/**
 * Activity Stream — Tool çağrıları, dosya düzenlemeleri, hatalar.
 */
class ActivityStream {
  constructor(containerId) {
    this.list = document.getElementById(containerId);
    this.activeFilter = 'all';
    this._bindFilters();
    this._bindExpand();
  }

  _bindExpand() {
    this.list.addEventListener('click', (e) => {
      const entry = e.target.closest('.stream-entry');
      if (entry) {
        entry.classList.toggle('expanded');
      }
    });
  }

  _bindFilters() {
    document.querySelectorAll('.filter-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        document.querySelectorAll('.filter-btn').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        this.activeFilter = btn.dataset.filter;
        this.update(store.activities);
      });
    });
  }

  update(activities) {
    const filtered = this._filter(activities);
    const html = filtered.slice(0, 50).map(a => this._renderEntry(a)).join('');
    this.list.innerHTML = html || '<div class="perm-empty" style="padding:20px">Henüz aktivite yok</div>';
  }

  addEntry(activity) {
    const entry = document.createElement('div');
    entry.innerHTML = this._renderEntry(activity);
    const child = entry.firstElementChild;
    child.style.opacity = '0';
    child.style.transform = 'translateY(-10px)';
    this.list.prepend(child);
    requestAnimationFrame(() => {
      child.style.transition = 'all 0.3s ease';
      child.style.opacity = '1';
      child.style.transform = 'translateY(0)';
    });
  }

  _filter(activities) {
    if (this.activeFilter === 'all') return activities;
    const tool = a => a.tool || a.tool_name || '';
    return activities.filter(a => {
      if (this.activeFilter === 'edits') return ['write_to_file', 'replace_file_content', 'multi_replace_file_content'].includes(tool(a));
      if (this.activeFilter === 'tools') return a.type === 'tool_call' || a.type === 'tool_done';
      if (this.activeFilter === 'errors') return !!a.error || a.type === 'error';
      return true;
    });
  }

  _renderEntry(a) {
    const time = a.timestamp
      ? new Date(a.timestamp).toLocaleTimeString('tr-TR', {hour:'2-digit',minute:'2-digit'})
      : '';
    const toolName = a.tool || a.tool_name || '';
    const agentId = a.agent_id || 'unknown';
    const agentObj = store.agents[agentId];
    const templateName = agentObj ? agentObj.template_name : 'agent';
    const shortId = agentId.includes('_') ? agentId.split('_')[1].slice(0, 4) : agentId.slice(0, 4);
    const agentLabel = `${templateName}:${shortId}`;
    const type = a.type || 'tool_call';
    const isError = !!a.error || type === 'error';
    const isEdit = ['write_to_file', 'replace_file_content', 'multi_replace_file_content'].includes(toolName);
    const isCmd = toolName === 'run_command';
    const isPerm = type === 'permission_resolved';
    const isInvocation = type === 'invocation';
    const isStop = type === 'stop_request';
    const isKill = type === 'agent_killed' || type === 'agent_paused' || type === 'agent_resumed';

    let entryClass = 'tool_call';
    let dotColor = '#4f8ff7';
    let body = '';

    if (isError) {
      entryClass = 'error'; dotColor = '#f87171';
      body = `<span class="entry-icon">⛔</span><span class="entry-error">${(a.error || '').slice(0, 100)}</span>`;
    } else if (isPerm) {
      const dec = a.decision || 'allow';
      entryClass = dec === 'allow' ? 'file_edit' : 'error';
      dotColor = dec === 'allow' ? '#34d399' : '#f87171';
      const emoji = dec === 'allow' ? '✅' : '❌';
      body = `<span class="entry-icon">⚡</span><span>${emoji} ${dec}: ${toolName}</span>`;
    } else if (isInvocation) {
      dotColor = '#a78bfa';
      body = `<span class="entry-icon">🤖</span><span>Model çağrısı #${a.invocation_num || 0}</span>`;
    } else if (isStop) {
      dotColor = '#fbbf24';
      body = `<span class="entry-icon">🛑</span><span>Durdurma: ${a.reason || 'bilinmeyen'}</span>`;
    } else if (isKill) {
      dotColor = type === 'agent_resumed' ? '#34d399' : '#f87171';
      const emoji = type === 'agent_killed' ? '💀' : type === 'agent_paused' ? '⏸️' : '▶️';
      body = `<span class="entry-icon">${emoji}</span><span>${type.replace('agent_', '')}</span>`;
    } else if (isEdit) {
      entryClass = 'file_edit'; dotColor = '#34d399';
      const args = a.args_summary || '';
      const file = args.match(/TargetFile=([^;]*)/)?.[1]?.split(/[\/\\]/).pop() || '';
      body = `<span class="entry-icon">📝</span><span class="entry-file">${file || toolName}</span>`;
    } else if (isCmd) {
      const args = a.args_summary || '';
      const cmd = args.match(/CommandLine=([^;]*)/)?.[1]?.slice(0, 60) || '';
      body = `<span class="entry-icon">⚡</span><span class="entry-cmd">${cmd || 'run_command'}</span>`;
    } else if (type === 'tool_done') {
      dotColor = '#34d399';
      body = `<span class="entry-icon">✅</span><span>${toolName || 'done'}</span>`;
    } else {
      body = `<span class="entry-icon">🔧</span><span>${toolName || a.args_summary || type}</span>`;
    }

    return `
      <div class="stream-entry ${entryClass}">
        <div class="entry-header">
          <span class="entry-dot" style="background:${dotColor}"></span>
          <span class="entry-agent">${agentLabel}</span>
          <span class="entry-time">${time} <span class="entry-expand-icon">▶</span></span>
        </div>
        <div class="entry-body">${body}</div>
      </div>
    `;
  }
}
