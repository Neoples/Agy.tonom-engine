"""Ajan durum yönetimi — RAM + JSON kalıcılık.

Tüm ajanların anlık durumunu tutar, değişiklikleri event callback'leri ile
WebSocket server'a bildirir, state.json dosyasına kalıcı yazar.
"""

import asyncio
import json
import os
import sys
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from typing import Optional, Dict, List, Callable, Any


class AgentStatus(Enum):
    CREATING = "creating"
    RUNNING = "running"
    IDLE = "idle"
    WAITING_PERMISSION = "waiting_permission"
    PAUSED = "paused"
    KILLED = "killed"
    ERROR = "error"
    COMPLETED = "completed"


@dataclass
class PendingPermission:
    tool_name: str
    tool_args: dict
    requested_at: str
    agent_id: str
    conversation_id: str


@dataclass
class AgentState:
    id: str
    conversation_id: str
    template_name: str
    status: AgentStatus
    task: str
    parent_id: Optional[str]
    children_ids: List[str]
    created_at: str
    updated_at: str
    current_action: str
    current_tool: str
    token_usage: dict
    error_message: Optional[str]
    workspace_path: str
    pid: Optional[int] = None
    name: str = ""


class StateManager:
    """Tüm sistemin belleği — ajan durumları + izin yönetimi."""

    def __init__(self, state_file: str = "state/state.json"):
        self.state_file = state_file
        self.agents: Dict[str, AgentState] = {}
        self.pending_permissions: Dict[str, PendingPermission] = {}
        self.event_callbacks: List[Callable] = []
        self._perm_counter: int = 0
        self._save_debounce_handle: Optional[asyncio.TimerHandle] = None
        self._load()

    # --- Ajan Yönetimi ---

    def register_agent(self, agent_state: AgentState) -> str:
        """Yeni ajan kaydı."""
        self.agents[agent_state.id] = agent_state
        self._notify("agent_created", agent_state)
        self._schedule_save()
        return agent_state.id

    def update_status(self, agent_id: str, status: AgentStatus,
                      current_action: str = "", current_tool: str = "",
                      error_message: str = ""):
        """Ajan durumunu güncelle."""
        agent = self.agents.get(agent_id)
        if agent:
            # Terminal durumdaki ajanların durumunun tekrar aktif hale getirilmesini engelle
            if agent.status in (AgentStatus.COMPLETED, AgentStatus.KILLED, AgentStatus.ERROR):
                if agent.conversation_id == "89870887-fa4d-4303-915d-2951014ba0d8":
                    pass
                elif status not in (AgentStatus.COMPLETED, AgentStatus.KILLED, AgentStatus.ERROR):
                    return

            agent.status = status
            if current_action:
                agent.current_action = current_action
            if current_tool is not None:
                agent.current_tool = current_tool
            if error_message:
                agent.error_message = error_message
            agent.updated_at = datetime.now().isoformat()
            self._notify("agent_status_changed", agent)
            self._schedule_save()

    def update_token_usage(self, agent_id: str, usage: dict):
        """Token kullanımını güncelle."""
        agent = self.agents.get(agent_id)
        if agent:
            agent.token_usage = usage
            agent.updated_at = datetime.now().isoformat()
            self._notify("agent_status_changed", agent)

    def add_child(self, parent_id: str, child_id: str):
        """Parent-child ilişkisi ekle."""
        parent = self.agents.get(parent_id)
        if parent:
            parent.children_ids.append(child_id)
            self._notify("hierarchy_changed", parent)

    def remove_agent(self, agent_id: str):
        """Ajanı sistemden tamamen kaldır."""
        agent = self.agents.pop(agent_id, None)
        if agent:
            # Parent'ın children listesinden çıkar
            if agent.parent_id and agent.parent_id in self.agents:
                parent = self.agents[agent.parent_id]
                if agent_id in parent.children_ids:
                    parent.children_ids.remove(agent_id)
            # Bu ajanın alt ajanlarını da temizle
            for child_id in list(agent.children_ids):
                self.remove_agent(child_id)
                
            self._notify("agent_removed", agent_id)
            self._schedule_save()

    # --- İzin Yönetimi ---

    def add_pending_permission(self, permission: PendingPermission) -> str:
        """İzin isteği ekle — monoton artan ID ile."""
        self._perm_counter += 1
        perm_id = f"perm_{self._perm_counter}"
        self.pending_permissions[perm_id] = permission
        self._notify("permission_requested", {
            "perm_id": perm_id,
            "permission": asdict(permission)
        })
        return perm_id

    def resolve_permission(self, perm_id: str, decision: str):
        """İzin isteğini çöz (allow/deny)."""
        perm = self.pending_permissions.pop(perm_id, None)
        if perm:
            self._notify("permission_resolved", {
                "id": perm_id,
                "decision": decision
            })

    # --- Sorgulama ---

    def get_agent(self, agent_id: str) -> Optional[AgentState]:
        return self.agents.get(agent_id)

    def get_all_agents(self) -> Dict[str, AgentState]:
        return self.agents

    def find_agent_by_conversation(self, conversation_id: str) -> Optional[AgentState]:
        """conversation_id ile ajan bul."""
        for agent in self.agents.values():
            if agent.conversation_id == conversation_id:
                return agent
        return None

    def get_agent_depth(self, agent_id: str) -> int:
        """Ajanın hiyerarşideki derinliğini hesaplar (root = 0)."""
        depth = 0
        curr = self.agents.get(agent_id)
        visited = set()
        while curr and curr.parent_id and curr.id not in visited:
            visited.add(curr.id)
            parent = self.agents.get(curr.parent_id)
            if parent:
                depth += 1
                curr = parent
            else:
                break
        return depth

    def get_hierarchy(self) -> list:
        """Ajan hiyerarşisini ağaç olarak döndür."""
        roots = {id: a for id, a in self.agents.items() if a.parent_id is None}
        return self._build_tree(roots)

    def _build_tree(self, roots: dict) -> list:
        tree = []
        for id, agent in roots.items():
            node = {
                "id": id,
                "agent": asdict(agent),
                "children": self._build_tree(
                    {cid: self.agents[cid]
                     for cid in agent.children_ids if cid in self.agents}
                )
            }
            tree.append(node)
        return tree

    def get_pending_permissions(self) -> Dict[str, PendingPermission]:
        return self.pending_permissions

    # --- Event Sistemi ---

    def on_change(self, callback: Callable):
        """Değişiklik olunca çağrılacak fonksiyon ekle."""
        self.event_callbacks.append(callback)

    def _notify(self, event_type: str, data: Any):
        for cb in self.event_callbacks:
            try:
                result = cb(event_type, data)
                if asyncio.iscoroutine(result):
                    try:
                        loop = asyncio.get_running_loop()
                        loop.create_task(result)
                    except RuntimeError:
                        pass
            except Exception as e:
                print(f"[StateManager] Callback hatası: {e}", file=sys.stderr)

    # --- Kalıcılık (Debounced) ---

    def _schedule_save(self):
        """2 saniye debounce ile kaydet — sık güncellemelerde performans koruması."""
        try:
            loop = asyncio.get_running_loop()
            if self._save_debounce_handle:
                self._save_debounce_handle.cancel()
            self._save_debounce_handle = loop.call_later(2.0, self._do_save)
        except RuntimeError:
            self._do_save()

    def _do_save(self):
        """RAM'deki state'i JSON dosyaya yaz."""
        state = {
            "agents": {},
            "perm_counter": self._perm_counter,
            "saved_at": datetime.now().isoformat()
        }
        for id, a in self.agents.items():
            agent_dict = asdict(a)
            agent_dict["status"] = a.status.value
            state["agents"][id] = agent_dict

        os.makedirs(os.path.dirname(self.state_file) or ".", exist_ok=True)
        try:
            with open(self.state_file, 'w', encoding='utf-8') as f:
                json.dump(state, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"[StateManager] Kaydetme hatası: {e}", file=sys.stderr)

    def _load(self):
        """Dosyadan state yükle (çökme sonrası kurtarma)."""
        if not os.path.exists(self.state_file):
            return
        try:
            with open(self.state_file, 'r', encoding='utf-8') as f:
                data = json.load(f)

            for id, agent_data in data.get("agents", {}).items():
                status_val = agent_data["status"]
                conv_id = agent_data.get("conversation_id", "")
                
                # Kalıcı supervisor oturumu (aktif IDE YZ)
                is_supervisor = conv_id == "89870887-fa4d-4303-915d-2951014ba0d8"
                
                # Asıl supervisor dışındaki tüm eski/geçici süreçleri yükleme (temizlik)
                if not is_supervisor:
                    continue

                agent_data["status"] = AgentStatus(status_val)
                agent = AgentState(**agent_data)
                # Çökme sonrası: RUNNING olanlar artık gerçekte çalışmıyor
                if agent.status in (AgentStatus.RUNNING, AgentStatus.CREATING):
                    agent.status = AgentStatus.ERROR
                    agent.error_message = "Çökme sonrası kurtarma: Ajan çalışırken sistem durdu"
                self.agents[id] = agent

            self._perm_counter = data.get("perm_counter", 0)
        except Exception as e:
            print(f"[StateManager] Yükleme hatası: {e}", file=sys.stderr)

    def force_save(self):
        """Anında kaydet — shutdown için."""
        if self._save_debounce_handle:
            self._save_debounce_handle.cancel()
        self._do_save()

    def get_full_state_dict(self) -> dict:
        """Tüm state'i serileştirilebilir dict olarak döndür (WebSocket full_state için)."""
        agents = {}
        for id, a in self.agents.items():
            d = asdict(a)
            d["status"] = a.status.value
            agents[id] = d

        perms = {}
        for id, p in self.pending_permissions.items():
            perms[id] = asdict(p)

        return {
            "agents": agents,
            "pending_permissions": perms
        }
