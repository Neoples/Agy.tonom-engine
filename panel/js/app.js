/**
 * App — Tüm bileşenleri başlatır ve bağlar.
 */

// Bileşenler
let agentMap, sidebar, permBar, activityStream, metricsBar;
let sessionStart = Date.now();

// Başlatma
document.addEventListener('DOMContentLoaded', () => {
  agentMap = new AgentMap('agent-map-container');
  sidebar = new Sidebar('sidebar-container');
  permBar = new PermissionBar('permission-bar');
  activityStream = new ActivityStream('stream-list');
  metricsBar = new MetricsBar('metrics-bar');

  // State değişikliklerinde UI güncelle
  store.subscribe((state) => {
    agentMap.update(state.agents);
    sidebar.update(state.agents, state.selectedAgentId);
    permBar.update(state.pendingPermissions, state.agents);
    activityStream.update(state.activities);
    metricsBar.update(state.getMetrics());
  });

  // WebSocket event'lerini bağla
  wsClient.on('connected', () => {
    document.getElementById('connection-status').className = 'status-connected';
    document.getElementById('connection-status').textContent = '● Bağlandı';
  });

  wsClient.on('disconnected', () => {
    document.getElementById('connection-status').className = 'status-disconnected';
    document.getElementById('connection-status').textContent = '○ Bağlantı koptu';
  });

  wsClient.on('full_state', (data) => {
    store.setFullState(data);
    // Aktivite geçmişini de yükle
    if (data.activities && data.activities.length > 0) {
      data.activities.forEach(a => {
        const normalized = {
          tool_name: a.tool || '',
          tool_args: {},
          agent_id: a.agent_id || '',
          agent_name: 'agent',
          timestamp: a.timestamp || '',
          error: null
        };
        if (a.args_summary) normalized.tool_args = { summary: a.args_summary };
        store.activities.push(normalized);
      });
      activityStream.update(store.activities);
    }
  });

  wsClient.on('agent_created', (data) => {
    store.upsertAgent(data);
  });

  wsClient.on('agent_status_changed', (data) => {
    store.updateAgentStatus(data);
  });

  wsClient.on('permission_requested', (data) => {
    store.addPermission(data.perm_id, data.permission);
    // Ses bildirimi (optional)
    try { new Audio('data:audio/wav;base64,UklGRl9vT19XQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQ==').play(); } catch {}
  });

  wsClient.on('permission_resolved', (data) => {
    store.removePermission(data.id);
  });

  wsClient.on('activity', (data) => {
    // Yeni hook formatını eski panel formatına dönüştür
    const normalized = {
      tool_name: data.tool || '',
      tool_args: {},
      agent_id: data.agent_id || '',
      agent_name: 'agent',
      timestamp: data.timestamp || new Date().toISOString(),
      error: null
    };
    // args_summary varsa göster
    if (data.args_summary) {
      normalized.tool_args = { summary: data.args_summary };
    }
    // permission_resolved ise karar bilgisini göster
    if (data.type === 'permission_resolved') {
      normalized.tool_name = data.tool || 'permission';
      const emoji = data.decision === 'allow' ? '✅' : '❌';
      normalized.tool_args = { CommandLine: `${emoji} ${data.decision}: ${data.tool}` };
    }
    // invocation ise model çağrısı
    if (data.type === 'invocation') {
      normalized.tool_name = 'model_call';
      normalized.tool_args = { CommandLine: `Model çağrısı #${data.invocation_num}` };
    }
    store.addActivity(normalized);
    activityStream.addEntry(normalized);
  });

  wsClient.on('hierarchy_changed', (data) => {
    store.upsertAgent(data);
  });

  wsClient.on('agent_removed', (agentId) => {
    store.removeAgent(agentId);
  });

  wsClient.on('agent_message_sent', (data) => {
    if (agentMap && agentMap.animateMessage) {
      agentMap.animateMessage(data.sender_id, data.recipient_id, data.message);
    }
  });

  // WebSocket bağlantısı başlat
  wsClient.connect();

  // Session timer
  setInterval(() => {
    const elapsed = Math.floor((Date.now() - sessionStart) / 1000);
    const h = String(Math.floor(elapsed / 3600)).padStart(2, '0');
    const m = String(Math.floor((elapsed % 3600) / 60)).padStart(2, '0');
    const s = String(elapsed % 60).padStart(2, '0');
    document.getElementById('session-timer').textContent = `⏱ ${h}:${m}:${s}`;
  }, 1000);
});

// --- Global Fonksiyonlar (butonlardan çağrılır) ---

function showCreateModal() {
  document.getElementById('create-modal').style.display = 'flex';
  // Şablonları backend'den yükle
  loadTemplates();
}

async function loadTemplates() {
  try {
    const res = await fetch('http://localhost:8765/api/templates');
    const data = await res.json();
    const select = document.getElementById('modal-template');
    select.innerHTML = '';
    (data.templates || []).forEach(t => {
      const opt = document.createElement('option');
      opt.value = t.name;
      opt.textContent = `${t.display_name} — ${t.description.slice(0, 50)}`;
      select.appendChild(opt);
    });
  } catch {
    // Backend kapalıysa varsayılan şablonları göster
  }
}

function closeModal() {
  document.getElementById('create-modal').style.display = 'none';
}

async function createAgentFromModal() {
  const template = document.getElementById('modal-template').value;
  const task = document.getElementById('modal-task').value;
  const workspace = document.getElementById('modal-workspace').value;
  const name = document.getElementById('modal-name')?.value || '';

  if (!task.trim()) {
    alert('Lütfen bir görev girin!');
    return;
  }

  try {
    const res = await fetch('http://localhost:8765/api/agent/launch', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ template, task, workspace, name })
    });
    const data = await res.json();
    if (data.ok) {
      closeModal();
      if (document.getElementById('modal-name')) {
        document.getElementById('modal-name').value = '';
      }
    } else {
      alert('Hata: ' + (data.error || 'Bilinmeyen hata'));
    }
  } catch (e) {
    alert('Backend bağlantı hatası: ' + e.message);
  }
}

async function approvePermission(permId) {
  wsClient.send('approve_permission', { perm_id: permId });
  try {
    await fetch('http://localhost:8765/api/permission/decide', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ perm_id: permId, decision: 'allow' })
    });
  } catch (e) { console.error('HTTP POST Hatası:', e); }
}

async function denyPermission(permId) {
  wsClient.send('deny_permission', { perm_id: permId });
  try {
    await fetch('http://localhost:8765/api/permission/decide', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ perm_id: permId, decision: 'deny', reason: 'Panel\'den reddedildi' })
    });
  } catch (e) { console.error('HTTP POST Hatası:', e); }
}

async function killAgent(agentId) {
  if (confirm('Bu ajanı öldürmek istediğinize emin misiniz?')) {
    wsClient.send('kill_agent', { agent_id: agentId, kill_children: true });
    try {
      await fetch('http://localhost:8765/api/agent/kill', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ agent_id: agentId, kill_children: true })
      });
    } catch (e) { console.error('HTTP POST Hatası:', e); }
  }
}

async function pauseAgent(agentId) {
  wsClient.send('pause_agent', { agent_id: agentId });
  try {
    await fetch('http://localhost:8765/api/agent/pause', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ agent_id: agentId })
    });
  } catch (e) { console.error('HTTP POST Hatası:', e); }
}

async function resumeAgent(agentId) {
  wsClient.send('resume_agent', { agent_id: agentId });
  try {
    await fetch('http://localhost:8765/api/agent/resume', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ agent_id: agentId })
    });
  } catch (e) { console.error('HTTP POST Hatası:', e); }
}

async function injectMessage(agentId) {
  const msg = document.getElementById('inject-msg')?.value;
  if (msg?.trim()) {
    wsClient.send('inject_message', { agent_id: agentId, message: msg });
    try {
      await fetch('http://localhost:8765/api/agent/inject', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ agent_id: agentId, message: msg })
      });
    } catch (e) { console.error('HTTP POST Hatası:', e); }
    document.getElementById('inject-msg').value = '';
  }
}
