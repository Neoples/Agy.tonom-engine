"""Hook Handler — IDE hook scriptlerinden gelen HTTP isteklerini karşılar.

Hook scriptleri (pre_tool_use.py vb.) stdin'den JSON alır, bu backend'e
HTTP POST atar, backend cevap verene kadar bekler, cevabı stdout'a yazar.

Bu modül o HTTP isteklerini karşılar ve:
- StateManager'ı günceller
- WebSocket ile panele yayınlar
- İzin gereken durumda panel'den cevap gelene kadar bekler (asyncio.Event)
"""

import asyncio
import json
import os
import sys
import time
import re
from datetime import datetime
from typing import Optional
from aiohttp import web

from engine.state_manager import (
    StateManager, AgentState, AgentStatus, PendingPermission
)


class HookHandler:
    """IDE hook scriptlerinden gelen HTTP isteklerini yönetir."""

    def __init__(self, state_manager: StateManager):
        self.state_manager = state_manager
        # perm_id → {event: asyncio.Event, decision: str, reason: str}
        self._pending_decisions: dict = {}
        # Activity log (son 200 kayıt)
        self._activity_log: list = []
        self._MAX_LOG = 200
        # İzin timeout süresi (saniye) — panel cevap vermezse otomatik allow
        self.PERMISSION_TIMEOUT = 15
        self._supervisor_conversations: set = {"89870887-fa4d-4303-915d-2951014ba0d8"}
        # Bekleyen sub-agent'lar: parent_conv_id -> {"specs": list, "timestamp": float}
        self._pending_subagents: dict = {}
        # Bekleyen enjeksiyon mesajları: conversation_id -> list of messages
        self._pending_injections: dict = {}
        # Bekleyen panel launch talepleri (timestamp listesi)
        self._pending_launches: list = []
        # Tamamlanmış ve silinmiş conversation'lar (tekrar oluşmalarını engellemek için)
        self._completed_conversations: set = set()
        # Constructor'da liveness checker'ı başlat
        asyncio.create_task(self._process_liveness_loop())

    def _schedule_agent_cleanup(self, agent_id: str, delay: float = 30.0):
        """Belirli bir süre sonra tamamlanan/hatalı ajanı siler (ana supervisor hariç)."""
        async def cleanup():
            await asyncio.sleep(delay)
            agent = self.state_manager.get_agent(agent_id)
            if agent and agent.status.value in ("completed", "killed", "error"):
                # Sadece asıl aktif IDE supervisor oturumu asla silinmemelidir
                if agent.conversation_id == "89870887-fa4d-4303-915d-2951014ba0d8":
                    return
                # Tamamlanan conversation listesine ekle
                self._completed_conversations.add(agent.conversation_id)
                self.state_manager.remove_agent(agent_id)
        
        asyncio.create_task(cleanup())

    async def _process_liveness_loop(self):
        """Aktif ajanların process'lerinin hayatta olup olmadığını kontrol eder."""
        await asyncio.sleep(5)
        while True:
            try:
                active_agents = [
                    a for a in self.state_manager.get_all_agents().values()
                    if a.status.value in ("running", "idle", "waiting_permission", "paused")
                ]
                for agent in active_agents:
                    if agent.conversation_id == "89870887-fa4d-4303-915d-2951014ba0d8":
                        continue
                    if agent.pid:
                        if not self._is_pid_alive(agent.pid):
                            print(f"[LivenessChecker] Ajan {agent.id} (PID: {agent.pid}) sonlanmış/kapatılmış algılandı.", file=sys.stderr)
                            self.state_manager.update_status(
                                agent.id, AgentStatus.KILLED,
                                current_action="Süreç zorla kapatıldı (Ctrl+C / SIGINT)",
                                error_message="Ajan süreci yanıt vermiyor veya sonlandırılmış."
                            )
                            self._schedule_agent_cleanup(agent.id, 30.0)
            except Exception as e:
                print(f"[LivenessChecker] Hata: {e}", file=sys.stderr)
            await asyncio.sleep(4.0)

    def _is_pid_alive(self, pid: int) -> bool:
        if pid <= 0:
            return False
        try:
            if sys.platform == "win32":
                import ctypes
                kernel32 = ctypes.windll.kernel32
                PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
                handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
                if handle == 0:
                    return False
                exit_code = ctypes.c_ulong()
                kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code))
                kernel32.CloseHandle(handle)
                return exit_code.value == 259
            else:
                os.kill(pid, 0)
                return True
        except Exception:
            return False

    def register_routes(self, app: web.Application):
        """HTTP route'ları kaydet."""
        app.router.add_post('/api/hook/pre_tool_use', self.handle_pre_tool_use)
        app.router.add_post('/api/hook/post_tool_use', self.handle_post_tool_use)
        app.router.add_post('/api/hook/pre_invocation', self.handle_pre_invocation)
        app.router.add_post('/api/hook/post_invocation', self.handle_post_invocation)
        app.router.add_post('/api/hook/stop', self.handle_stop)

        # Panel'den gelen izin kararları
        app.router.add_post('/api/permission/decide', self.handle_permission_decide)

        # Ajan kontrol endpoint'leri
        app.router.add_post('/api/agent/kill', self.handle_kill_agent)
        app.router.add_post('/api/agent/pause', self.handle_pause_agent)
        app.router.add_post('/api/agent/resume', self.handle_resume_agent)
        app.router.add_post('/api/agent/inject', self.handle_inject_api)

        # Durum sorgu endpoint'leri
        app.router.add_get('/api/status', self.handle_status)
        app.router.add_get('/api/activity', self.handle_activity)
        app.router.add_get('/health', self.handle_health)

        # Yönetim endpoint'leri
        app.router.add_post('/api/agent/launch', self.handle_launch_agent)
        app.router.add_get('/api/templates', self.handle_list_templates)
        app.router.add_post('/api/supervisor/register', self.handle_register_supervisor)

    # ------------------------------------------------------------------
    # Hook Endpoint'leri
    # ------------------------------------------------------------------

    async def handle_pre_tool_use(self, request: web.Request) -> web.Response:
        """PreToolUse hook'undan gelen istek.

        Hook scripti tool çağrılmadan ÖNCE bu endpoint'e POST atar.
        Eğer tool izin gerektiriyorsa, panel'den kullanıcı cevap verene kadar
        HTTP yanıtını bekletir (long-poll).
        """
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"decision": "allow"})

        tool_name = data.get('toolName', 'unknown')
        tool_args = data.get('toolArgs', {})
        conversation_id = data.get('conversationId', '')
        workspace_paths = data.get('workspacePaths', [])
        pid = data.get('pid')

        # Ajan bul veya oluştur
        agent = self.state_manager.find_agent_by_conversation(conversation_id)
        if not agent and conversation_id:
            # Eğer bu conversation zaten tamamlandıysa yeni ajan oluşturma
            if conversation_id in self._completed_conversations:
                return web.json_response({"decision": "allow"})
            
            # Yeni ajan — ilk kez gördüğümüz conversation
            parent_id, name, is_launched, matched_pid = self._resolve_parent_and_name(conversation_id, pid)
            if is_launched and matched_pid and not pid:
                pid = matched_pid

            agent_id = f"agent_{conversation_id}"
            agent = AgentState(
                id=agent_id,
                conversation_id=conversation_id,
                template_name="auto",
                status=AgentStatus.RUNNING,
                task="IDE tarafından başlatıldı" if not parent_id else "Alt Ajan",
                parent_id=parent_id,
                children_ids=[],
                created_at=datetime.now().isoformat(),
                updated_at=datetime.now().isoformat(),
                current_action="",
                current_tool="",
                token_usage={},
                error_message=None,
                workspace_path=workspace_paths[0] if workspace_paths else "",
                pid=pid,
                name=name
            )
            self.state_manager.register_agent(agent)
            if parent_id:
                self.state_manager.add_child(parent_id, agent.id)

        if agent and pid and not agent.pid:
            agent.pid = pid

        # Alt ajan derinlik sınırı kontrolü (Seviye >= 3 block) ve Yatay çocuk sayısı sınırı
        if tool_name in ("invoke_subagent", "define_subagent"):
            if agent:
                depth = self.state_manager.get_agent_depth(agent.id)
                # Dikey derinlik sınırı
                if depth >= 3:
                    self._log_activity({
                        "type": "permission_resolved",
                        "tool": tool_name,
                        "decision": "deny",
                        "reason": f"Alt ajan hiyerarşi derinlik sınırı aşıldı (Mevcut derinlik: {depth}, Max limit: 3).",
                        "agent_id": agent.id,
                        "timestamp": datetime.now().isoformat()
                    })
                    self.state_manager.update_status(
                        agent.id, AgentStatus.RUNNING,
                        current_action=f"Reddedildi: {tool_name} (Derinlik sınırı)"
                    )
                    return web.json_response({
                        "decision": "deny",
                        "reason": "Maksimum alt ajan derinlik sınırına ulaşıldı (Max limit: 3 seviye)."
                    })
                
                # Yatay çocuk sayısı sınırı (Seviye 1: en fazla 5 çocuk, Seviye 2: en fazla 2 çocuk)
                child_count = len(agent.children_ids)
                max_allowed_children = None
                if depth == 1:
                    max_allowed_children = 5
                elif depth == 2:
                    max_allowed_children = 2
                
                if max_allowed_children is not None and child_count >= max_allowed_children:
                    self._log_activity({
                        "type": "permission_resolved",
                        "tool": tool_name,
                        "decision": "deny",
                        "reason": f"Alt ajan yatay çocuk sınırı aşıldı (Seviye: {depth}, Mevcut çocuk: {child_count}, Max limit: {max_allowed_children}).",
                        "agent_id": agent.id,
                        "timestamp": datetime.now().isoformat()
                    })
                    self.state_manager.update_status(
                        agent.id, AgentStatus.RUNNING,
                        current_action=f"Reddedildi: {tool_name} (Çocuk sınırı: {max_allowed_children})"
                    )
                    return web.json_response({
                        "decision": "deny",
                        "reason": f"Bu seviyedeki ajanlar en fazla {max_allowed_children} alt ajan oluşturabilir (Mevcut çocuk sayısı: {child_count})."
                    })

        # Ajanlar arası mesajlaşma yakalama
        if tool_name == "send_message":
            recipient = tool_args.get("recipient") or tool_args.get("Recipient") or ""
            message_text = tool_args.get("message") or tool_args.get("Message") or ""
            recipient_agent_id = recipient
            if recipient.startswith("conv_") or '-' in recipient:
                r_agent = self.state_manager.find_agent_by_conversation(recipient)
                if r_agent:
                    recipient_agent_id = r_agent.id
            
            if agent:
                self.state_manager._notify("agent_message_sent", {
                    "sender_id": agent.id,
                    "recipient_id": recipient_agent_id,
                    "message": message_text,
                    "timestamp": datetime.now().isoformat()
                })

        # Aktivite logla
        self._log_activity({
            "type": "tool_call",
            "tool": tool_name,
            "args_summary": self._summarize_args(tool_args),
            "agent_id": agent.id if agent else "unknown",
            "conversation_id": conversation_id,
            "timestamp": datetime.now().isoformat()
        })

        # Ajan durumunu güncelle (Detaylı aksiyon ile)
        if agent:
            self.state_manager.update_status(
                agent.id, AgentStatus.RUNNING,
                current_action=self._get_detailed_action(tool_name, tool_args),
                current_tool=tool_name
            )

        # Denetleyici/gözlemci oturumlarına veya hiyerarşilerine izin sorma — sadece logla
        if self._is_supervisor_hierarchy(conversation_id):
            return web.json_response({"decision": "allow"})

        if tool_name == "invoke_subagent":
            subagents_specs = tool_args.get("Subagents", [])
            if subagents_specs:
                self._pending_subagents[conversation_id] = {
                    "specs": list(subagents_specs),
                    "timestamp": time.time()
                }

        # Politika kontrolü (Auto-Approve/Auto-Deny)
        policy_decision = self._check_policy(tool_name, tool_args)
        if policy_decision is not None:
            self._log_activity({
                "type": "permission_resolved",
                "tool": tool_name,
                "decision": policy_decision,
                "reason": "Politika kuralı ile otomatik karar verildi.",
                "agent_id": agent.id if agent else "unknown",
                "timestamp": datetime.now().isoformat()
            })
            if agent:
                if policy_decision == "allow":
                    action_text = self._get_detailed_action(tool_name, tool_args)
                else:
                    action_text = f"Otomatik reddedildi: {tool_name}"
                self.state_manager.update_status(
                    agent.id, AgentStatus.RUNNING,
                    current_action=action_text
                )
            return web.json_response({"decision": policy_decision, "reason": "Politika kuralı (Auto)"})

        # İzin gerektiren tool'lar mı?
        needs_permission = self._needs_permission(tool_name, tool_args)

        if needs_permission:
            # İzin iste ve bekle
            if agent:
                self.state_manager.update_status(
                    agent.id, AgentStatus.WAITING_PERMISSION,
                    current_action=f"İzin bekliyor: {tool_name}"
                )

            perm = PendingPermission(
                tool_name=tool_name,
                tool_args=tool_args,
                requested_at=datetime.now().isoformat(),
                agent_id=agent.id if agent else "unknown",
                conversation_id=conversation_id
            )
            perm_id = self.state_manager.add_pending_permission(perm)

            # asyncio.Event ile bekle — panel cevap verene kadar
            event = asyncio.Event()
            self._pending_decisions[perm_id] = {
                "event": event,
                "decision": "allow",  # default
                "reason": ""
            }

            # Panel cevap vermezse timeout → otomatik allow
            try:
                await asyncio.wait_for(event.wait(), timeout=self.PERMISSION_TIMEOUT)
            except asyncio.TimeoutError:
                self._pending_decisions.pop(perm_id, None)
                self.state_manager.resolve_permission(perm_id, "allow")
                if agent:
                    self.state_manager.update_status(
                        agent.id, AgentStatus.RUNNING,
                        current_action="Timeout — otomatik izin"
                    )
                return web.json_response({"decision": "allow", "reason": "Timeout"})

            result = self._pending_decisions.pop(perm_id)
            decision = result["decision"]
            reason = result.get("reason", "")

            self.state_manager.resolve_permission(perm_id, decision)

            if agent:
                if decision == "allow":
                    self.state_manager.update_status(
                        agent.id, AgentStatus.RUNNING,
                        current_action=self._get_detailed_action(tool_name, tool_args)
                    )
                else:
                    self.state_manager.update_status(
                        agent.id, AgentStatus.RUNNING,
                        current_action=f"Reddedildi: {tool_name}"
                    )

            self._log_activity({
                "type": "permission_resolved",
                "tool": tool_name,
                "decision": decision,
                "reason": reason,
                "agent_id": agent.id if agent else "unknown",
                "timestamp": datetime.now().isoformat()
            })

            return web.json_response({"decision": decision, "reason": reason})

        # İzin gerekmiyorsa otomatik izin
        return web.json_response({"decision": "allow"})

    async def handle_post_tool_use(self, request: web.Request) -> web.Response:
        """PostToolUse hook'undan gelen bildirim."""
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"ok": True})

        tool_name = data.get('toolName', 'unknown')
        conversation_id = data.get('conversationId', '')

        agent = self.state_manager.find_agent_by_conversation(conversation_id)
        if agent:
            self.state_manager.update_status(
                agent.id, AgentStatus.RUNNING,
                current_action=f"Tamamlandı: {tool_name}",
                current_tool=""
            )

        self._log_activity({
            "type": "tool_done",
            "tool": tool_name,
            "agent_id": agent.id if agent else "unknown",
            "timestamp": datetime.now().isoformat()
        })

        return web.json_response({"ok": True})

    async def handle_pre_invocation(self, request: web.Request) -> web.Response:
        """PreInvocation hook — model çağrılmadan önce."""
        try:
            data = await request.json()
        except Exception:
            return web.json_response({})

        conversation_id = data.get('conversationId', '')
        invocation_num = data.get('invocationNum', 0)
        workspace_paths = data.get('workspacePaths', [])
        pid = data.get('pid')

        agent = self.state_manager.find_agent_by_conversation(conversation_id)

        # Yeni ajan — otomatik kaydet
        if not agent and conversation_id:
            # Eğer bu conversation zaten tamamlandıysa yeni ajan oluşturma
            if conversation_id in self._completed_conversations:
                return web.json_response({})
            
            parent_id, name, is_launched, matched_pid = self._resolve_parent_and_name(conversation_id, pid)
            if is_launched and matched_pid and not pid:
                pid = matched_pid

            agent_id = f"agent_{conversation_id}"
            workspace = workspace_paths[0] if workspace_paths else os.getcwd()
            new_agent = AgentState(
                id=agent_id,
                conversation_id=conversation_id,
                template_name="auto",
                status=AgentStatus.RUNNING,
                task="agy tarafından başlatıldı" if not parent_id else "Alt Ajan",
                parent_id=parent_id,
                children_ids=[],
                created_at=datetime.now().isoformat(),
                updated_at=datetime.now().isoformat(),
                current_action=f"Model çağrısı #{invocation_num}",
                current_tool="",
                token_usage={},
                error_message=None,
                workspace_path=workspace,
                pid=pid,
                name=name
            )
            self.state_manager.register_agent(new_agent)
            if parent_id:
                self.state_manager.add_child(parent_id, new_agent.id)
            agent = new_agent

        if agent and pid and not agent.pid:
            agent.pid = pid

        if agent:
            self.state_manager.update_status(
                agent.id, AgentStatus.RUNNING,
                current_action=f"Model çağrısı #{invocation_num}"
            )

        self._log_activity({
            "type": "invocation",
            "invocation_num": invocation_num,
            "agent_id": agent.id if agent else "unknown",
            "timestamp": datetime.now().isoformat()
        })

        # Bekleyen enjeksiyon mesajları var mı?
        inject_steps = []
        if agent and agent.conversation_id in self._pending_injections:
            messages = self._pending_injections.pop(agent.conversation_id, [])
            for msg in messages:
                inject_steps.append({
                    "ephemeralMessage": msg
                })

        if inject_steps:
            return web.json_response({"injectSteps": inject_steps})

        return web.json_response({})

    async def handle_post_invocation(self, request: web.Request) -> web.Response:
        """PostInvocation hook — model çağrısı sonrası.

        PAUSED veya KILLED durumundaysa terminate döndürür.
        """
        try:
            data = await request.json()
        except Exception:
            return web.json_response({})

        conversation_id = data.get('conversationId', '')
        agent = self.state_manager.find_agent_by_conversation(conversation_id)

        if agent:
            # PAUSED veya KILLED ise ajanı durdur
            if agent.status in (AgentStatus.PAUSED, AgentStatus.KILLED):
                return web.json_response({
                    "terminationBehavior": "terminate"
                })

            self.state_manager.update_status(
                agent.id, AgentStatus.IDLE,
                current_action="Bekleniyor"
            )

        return web.json_response({})

    async def handle_stop(self, request: web.Request) -> web.Response:
        """Stop hook — ajan durmak istediğinde.

        PAUSED veya KILLED durumundaysa durmasına izin verir.
        Aksi halde devam ettirir.
        """
        try:
            data = await request.json()
        except Exception:
            return web.json_response({})

        conversation_id = data.get('conversationId', '')
        termination_reason = data.get('terminationReason', '')
        fully_idle = data.get('fullyIdle', False)

        agent = self.state_manager.find_agent_by_conversation(conversation_id)

        self._log_activity({
            "type": "stop_request",
            "reason": termination_reason,
            "fully_idle": fully_idle,
            "agent_id": agent.id if agent else "unknown",
            "timestamp": datetime.now().isoformat()
        })

        if agent:
            # PAUSED veya KILLED ise durmasına izin ver
            if agent.status in (AgentStatus.PAUSED, AgentStatus.KILLED):
                self.state_manager.update_status(
                    agent.id,
                    AgentStatus.COMPLETED if agent.status == AgentStatus.PAUSED else AgentStatus.KILLED,
                    current_action="Durduruldu"
                )
                return web.json_response({})

            # Supervisor oturumları kendi yaşam döngüsünü yönetir — engelleme
            if conversation_id in self._supervisor_conversations:
                self.state_manager.update_status(
                    agent.id, AgentStatus.COMPLETED,
                    current_action="Supervisor oturumu tamamlandı"
                )
                self._schedule_agent_cleanup(agent.id, 30.0)
                return web.json_response({})

            # Tamamlanma nedenine göre karar ver
            # end_turn, max_turns, user_quit vb. → ajan bitmiş demek
            terminal_reasons = {
                'end_turn', 'max_turns', 'user_quit', 'completed',
                'stop', 'done', 'finished', 'timeout', 'error',
                'print_mode_complete'
            }
            reason_lower = termination_reason.lower().replace(' ', '_')

            if fully_idle or reason_lower in terminal_reasons or termination_reason:
                # Ajan görevini tamamlamış — durmasına izin ver
                self.state_manager.update_status(
                    agent.id, AgentStatus.COMPLETED,
                    current_action=f"Tamamlandı ({termination_reason or 'normal'})"
                )
                self._schedule_agent_cleanup(agent.id, 30.0)
                return web.json_response({})

            # Hiçbir neden belirtilmemişse ve idle değilse — devam
            return web.json_response({
                "decision": "continue",
                "reason": "Arka plan görevleri devam ediyor"
            })

        return web.json_response({})

    # ------------------------------------------------------------------
    # Panel → Backend: İzin Kararları
    # ------------------------------------------------------------------

    async def handle_permission_decide(self, request: web.Request) -> web.Response:
        """Panel'den gelen izin kararı — bekleyen hook'u uyandırır."""
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"error": "Invalid JSON"}, status=400)

        perm_id = data.get("perm_id")
        decision = data.get("decision", "allow")
        reason = data.get("reason", "")

        pending = self._pending_decisions.get(perm_id)
        if not pending:
            return web.json_response({"error": "No pending permission"}, status=404)

        pending["decision"] = decision
        pending["reason"] = reason
        pending["event"].set()  # Hook scriptini uyandır

        return web.json_response({"ok": True, "perm_id": perm_id})

    # ------------------------------------------------------------------
    # Durum Sorgu Endpoint'leri
    # ------------------------------------------------------------------

    async def handle_status(self, request: web.Request) -> web.Response:
        """Tüm state'i döndür (aktivite dahil)."""
        state = self.state_manager.get_full_state_dict()
        state["activities"] = self._activity_log[-50:]
        return web.json_response(state)

    async def handle_activity(self, request: web.Request) -> web.Response:
        """Son aktiviteleri döndür."""
        limit = int(request.query.get('limit', '50'))
        return web.json_response(self._activity_log[-limit:])

    async def handle_health(self, request: web.Request) -> web.Response:
        """Health check."""
        return web.json_response({
            "status": "ok",
            "agents": len(self.state_manager.agents),
            "pending_permissions": len(self._pending_decisions),
            "uptime": time.time()
        })

    # ------------------------------------------------------------------
    # Ajan Kontrol Endpoint'leri
    # ------------------------------------------------------------------

    async def handle_kill_agent(self, request: web.Request) -> web.Response:
        """Ajanı öldür — PostInvocation terminate + Stop hook durma izni."""
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"error": "Invalid JSON"}, status=400)

        agent_id = data.get("agent_id", "")
        kill_children = data.get("kill_children", False)

        agent = self.state_manager.get_agent(agent_id)
        if not agent:
            return web.json_response({"error": "Agent not found"}, status=404)

        # State'ı KILLED yap — PostInvocation hook terminate dönecek
        self.state_manager.update_status(
            agent_id, AgentStatus.KILLED,
            current_action="Kullanıcı tarafından öldürüldü"
        )
        self._schedule_agent_cleanup(agent_id, 30.0)

        # Children da öldürülecekse
        if kill_children:
            for child_id in agent.children_ids:
                child = self.state_manager.get_agent(child_id)
                if child and child.status not in (AgentStatus.KILLED, AgentStatus.COMPLETED):
                    self.state_manager.update_status(
                        child_id, AgentStatus.KILLED,
                        current_action="Parent ile birlikte öldürüldü"
                    )

        self._log_activity({
            "type": "agent_killed",
            "agent_id": agent_id,
            "kill_children": kill_children,
            "timestamp": datetime.now().isoformat()
        })

        return web.json_response({"ok": True, "agent_id": agent_id})

    async def handle_pause_agent(self, request: web.Request) -> web.Response:
        """Ajanı duraksat — PostInvocation terminate, Stop hook durma izni."""
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"error": "Invalid JSON"}, status=400)

        agent_id = data.get("agent_id", "")
        agent = self.state_manager.get_agent(agent_id)
        if not agent:
            return web.json_response({"error": "Agent not found"}, status=404)

        self.state_manager.update_status(
            agent_id, AgentStatus.PAUSED,
            current_action="Kullanıcı tarafından duraksatıldı"
        )

        self._log_activity({
            "type": "agent_paused",
            "agent_id": agent_id,
            "timestamp": datetime.now().isoformat()
        })

        return web.json_response({"ok": True, "agent_id": agent_id})

    async def handle_resume_agent(self, request: web.Request) -> web.Response:
        """Duraksatılmış ajanı devam ettir."""
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"error": "Invalid JSON"}, status=400)

        agent_id = data.get("agent_id", "")
        agent = self.state_manager.get_agent(agent_id)
        if not agent:
            return web.json_response({"error": "Agent not found"}, status=404)

        if agent.status != AgentStatus.PAUSED:
            return web.json_response({"error": "Agent is not paused"}, status=400)

        self.state_manager.update_status(
            agent_id, AgentStatus.RUNNING,
            current_action="Devam ettiriliyor"
        )

        self._log_activity({
            "type": "agent_resumed",
            "agent_id": agent_id,
            "timestamp": datetime.now().isoformat()
        })

        return web.json_response({"ok": True, "agent_id": agent_id})

    async def handle_inject_api(self, request: web.Request) -> web.Response:
        """Kullanıcı tarafından ajana mesaj enjekte eder (HTTP POST)."""
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"error": "Invalid JSON"}, status=400)

        agent_id = data.get("agent_id", "")
        message = data.get("message", "")
        agent = self.state_manager.get_agent(agent_id)
        if not agent:
            return web.json_response({"error": "Agent not found"}, status=404)

        if not message:
            return web.json_response({"error": "Message is required"}, status=400)

        if agent.conversation_id not in self._pending_injections:
            self._pending_injections[agent.conversation_id] = []
        self._pending_injections[agent.conversation_id].append(message)

        self._log_activity({
            "type": "message_injected",
            "agent_id": agent_id,
            "message": message,
            "timestamp": datetime.now().isoformat()
        })

        return web.json_response({"ok": True, "agent_id": agent_id})

    # ------------------------------------------------------------------
    # Ajan Şablonları ve Başlatma
    # ------------------------------------------------------------------

    async def handle_list_templates(self, request: web.Request) -> web.Response:
        """Mevcut ajan şablonlarını listele."""
        import os
        templates = []
        agents_dir = os.path.join(os.getcwd(), '.agents', 'agents')
        if os.path.isdir(agents_dir):
            for name in os.listdir(agents_dir):
                agent_file = os.path.join(agents_dir, name, 'agent.md')
                if os.path.isfile(agent_file):
                    with open(agent_file, 'r', encoding='utf-8') as f:
                        content = f.read()
                    # YAML frontmatter parse (basit)
                    meta = {}
                    if content.startswith('---'):
                        parts = content.split('---', 2)
                        if len(parts) >= 3:
                            for line in parts[1].strip().split('\n'):
                                if ':' in line:
                                    key, val = line.split(':', 1)
                                    key = key.strip()
                                    val = val.strip().strip('"')
                                    meta[key] = val
                    templates.append({
                        "name": name,
                        "display_name": meta.get('name', name),
                        "description": meta.get('description', ''),
                        "model": meta.get('model', 'gemini-3.5-flash'),
                    })
        return web.json_response({"templates": templates})

    async def handle_launch_agent(self, request: web.Request) -> web.Response:
        """Panelden ajan başlat — agy CLI subprocess olarak çalıştırır."""
        import subprocess
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"error": "Invalid JSON"}, status=400)

        template = data.get("template", "explorer")
        task = data.get("task", "")
        workspace = data.get("workspace", os.getcwd())
        name = data.get("name", "")

        if not task:
            return web.json_response({"error": "Task is required"}, status=400)

        # Şablondan modeli oku
        model = "gemini-3.5-flash"
        agents_dir = os.path.join(os.getcwd(), '.agents', 'agents')
        agent_file = os.path.join(agents_dir, template, 'agent.md')
        if os.path.isfile(agent_file):
            try:
                with open(agent_file, 'r', encoding='utf-8') as f:
                    content = f.read()
                if content.startswith('---'):
                    parts = content.split('---', 2)
                    if len(parts) >= 3:
                        for line in parts[1].strip().split('\n'):
                            if ':' in line:
                                key, val = line.split(':', 1)
                                if key.strip() == 'model':
                                    model = val.strip().strip('"').strip("'")
            except Exception:
                pass

        # agy CLI'ı headless modda shell üzerinden başlat
        # --dangerously-skip-permissions: terminal izin promptunu kapatır (panel'den yönetilir)
        # -p: non-interactive mod (prompt argümanı zorunlu)
        timestamp = datetime.now().strftime('%H%M%S')
        log_path = os.path.join(os.getcwd(), 'state', f'agent_{template}_{timestamp}.log')
        # Task içindeki çift tırnakları escape et
        safe_task = task.replace('"', '\\"')
        shell_cmd = f'agy --dangerously-skip-permissions --model {model} -p "{safe_task}"'

        try:
            log_file = open(log_path, 'w', encoding='utf-8')
            proc = subprocess.Popen(
                shell_cmd,
                cwd=workspace,
                shell=True,
                stdin=subprocess.DEVNULL,
                stdout=log_file,
                stderr=log_file,
            )
            self._pending_launches.append((proc.pid, time.time(), name))
            self._log_activity({
                "type": "agent_launched",
                "template": template,
                "task": task[:100],
                "pid": proc.pid,
                "timestamp": datetime.now().isoformat()
            })
            return web.json_response({
                "ok": True,
                "pid": proc.pid,
                "template": template,
                "task": task[:100]
            })
        except FileNotFoundError:
            return web.json_response(
                {"error": "agy komutu bulunamadı. Antigravity CLI kurulu mu?"},
                status=500
            )
        except Exception as e:
            return web.json_response({"error": str(e)}, status=500)

    # ------------------------------------------------------------------
    # Yardımcı Metodlar
    # ------------------------------------------------------------------

    def _resolve_parent_and_name(self, conversation_id: str, pid: Optional[int]):
        parent_id = None
        name = ""
        now = time.time()
        
        # Önce subagent kuyruğunu kontrol et (parent bulmak için)
        best_parent_conv = None
        best_diff = 30.0
        for p_conv_id, info in list(self._pending_subagents.items()):
            diff = now - info["timestamp"]
            if diff < best_diff:
                best_parent_conv = p_conv_id
                best_diff = diff
                
        if best_parent_conv:
            parent_agent = self.state_manager.find_agent_by_conversation(best_parent_conv)
            if parent_agent:
                parent_id = parent_agent.id
                info = self._pending_subagents[best_parent_conv]
                if info["specs"]:
                    spec = info["specs"].pop(0)
                    name = spec.get("name") or spec.get("Name") or ""
                if not info["specs"]:
                    self._pending_subagents.pop(best_parent_conv, None)
                    
        # Panel'den başlatılan root ajanlar için pending launch kontrolü
        is_launched = False
        matched_pid = None
        matched_name = ""
        if not parent_id:
            for item in list(self._pending_launches):
                t = item[1] if isinstance(item, tuple) else item
                p = item[0] if isinstance(item, tuple) else None
                n = item[2] if isinstance(item, tuple) and len(item) > 2 else ""
                if now - t < 90.0:
                    if p is None or p == pid:
                        is_launched = True
                        matched_pid = p
                        matched_name = n
                        self._pending_launches.remove(item)
                        break
                elif now - t >= 90.0:
                    self._pending_launches.remove(item)
                    
        if is_launched:
            self._supervisor_conversations.add(conversation_id)
            if matched_name:
                name = matched_name
                
        return parent_id, name, is_launched, matched_pid

    def _get_detailed_action(self, tool_name: str, tool_args: dict) -> str:
        if tool_name == "write_to_file":
            file_path = tool_args.get("TargetFile") or tool_args.get("AbsolutePath") or "dosya"
            name = os.path.basename(file_path)
            return f"'{name}' dosyası yazılıyor..."
        elif tool_name == "replace_file_content" or tool_name == "multi_replace_file_content":
            file_path = tool_args.get("TargetFile") or tool_args.get("AbsolutePath") or "dosya"
            name = os.path.basename(file_path)
            return f"'{name}' dosyası güncelleniyor..."
        elif tool_name == "view_file" or tool_name == "read_file":
            file_path = tool_args.get("AbsolutePath") or tool_args.get("TargetFile") or "dosya"
            name = os.path.basename(file_path)
            return f"'{name}' dosyası okunuyor..."
        elif tool_name == "run_command":
            cmd = tool_args.get("CommandLine") or ""
            if len(cmd) > 20:
                cmd = cmd[:17] + "..."
            return f"'{cmd}' komutu çalıştırılıyor..."
        elif tool_name == "list_dir":
            path = tool_args.get("DirectoryPath") or "dizin"
            name = os.path.basename(path.rstrip('/\\')) or path
            return f"'{name}' dizini listeleniyor..."
        elif tool_name == "grep_search":
            query = tool_args.get("Query") or ""
            return f"'{query}' aranıyor..."
        elif tool_name == "search_web":
            query = tool_args.get("query") or ""
            return f"Web'de '{query}' aranıyor..."
        elif tool_name == "invoke_subagent":
            return "Alt ajan başlatılıyor..."
        elif tool_name == "send_message":
            return "Mesaj gönderiliyor..."
        elif tool_name == "ask_question":
            return "Kullanıcıya soru soruluyor..."
        return f"Tool çalıştırılıyor: {tool_name}"

    def _check_policy(self, tool_name: str, tool_args: dict) -> Optional[str]:
        """İzin politikasını kontrol eder ve eşleşen bir kural varsa kararını ('allow' / 'deny') döner.
        Eşleşen kural yoksa None döner.
        """
        policy_path = os.path.join(os.getcwd(), 'state', 'policy.json')
        if not os.path.isfile(policy_path):
            return None
        
        try:
            with open(policy_path, 'r', encoding='utf-8') as f:
                policy_data = json.load(f)
            
            rules = policy_data.get("rules", [])
            import re
            for rule in rules:
                rule_tool = rule.get("tool_name")
                if rule_tool and rule_tool != tool_name:
                    continue
                
                # Argüman eşleşmelerini kontrol et
                args_match = True
                rule_args = rule.get("args", {})
                for arg_key, pattern in rule_args.items():
                    val = tool_args.get(arg_key)
                    if val is None:
                        args_match = False
                        break
                    if not re.search(str(pattern), str(val)):
                        args_match = False
                        break
                
                if args_match:
                    return rule.get("action", "allow")
        except Exception as e:
            print(f"[PolicyEngine] Kural kontrolü sırasında hata: {e}", file=sys.stderr)
            
        return None

    def _needs_permission(self, tool_name: str, tool_args: dict) -> bool:
        """Tool'un izin gerektirip gerektirmediğini kontrol et.

        Varsayılan: yazma/silme/komut çalıştırma izin gerektirir.
        Okuma/arama izin gerektirmez.
        """
        # İzin gerektirmeyen tool'lar (okuma ve güvenli haberleşme)
        safe_tools = {
            'view_file', 'list_dir', 'grep_search', 'search_dir',
            'find_file', 'read_file', 'search_web', 'read_url_content',
            'list_permissions', 'ask_question', 'schedule', 'manage_task',
            'find_by_name', 'ask_permission', 'update_topic',
            'search_documents', 'answer_query', 'get_documents',
            'send_message', 'manage_subagents'
        }
        if tool_name in safe_tools:
            return False

        # İzin gerektiren tool'lar (yazma/silme/çalıştırma)
        dangerous_tools = {
            'run_command', 'write_to_file', 'replace_file_content',
            'multi_replace_file_content', 'create_file', 'edit_file',
            'delete_file', 'invoke_subagent', 'define_subagent'
        }
        if tool_name in dangerous_tools:
            return True

        # Bilinmeyen tool → izin iste
        return True

    def _summarize_args(self, args: dict) -> str:
        """Tool argümanlarının kısa özeti."""
        if not args:
            return ""
        parts = []
        for key in ('CommandLine', 'TargetFile', 'AbsolutePath', 'SearchPath', 'Query', 'Url'):
            if key in args:
                val = str(args[key])
                if len(val) > 80:
                    val = val[:77] + "..."
                parts.append(f"{key}={val}")
        if not parts:
            # İlk key-value
            for k, v in list(args.items())[:2]:
                val = str(v)
                if len(val) > 60:
                    val = val[:57] + "..."
                parts.append(f"{k}={val}")
        return "; ".join(parts)



    def _is_supervisor_hierarchy(self, conversation_id: str) -> bool:
        """Ajanın kendisinin veya hiyerarşideki en üst parent'ının supervisor olup olmadığını kontrol et."""
        if conversation_id in self._supervisor_conversations:
            return True
            
        agent = self.state_manager.find_agent_by_conversation(conversation_id)
        if not agent:
            return False
            
        # Parent zincirini yukarı doğru tara
        visited = set()
        curr = agent
        while curr and curr.parent_id and curr.id not in visited:
            visited.add(curr.id)
            parent = self.state_manager.get_agent(curr.parent_id)
            if parent:
                if parent.conversation_id in self._supervisor_conversations:
                    return True
                curr = parent
            else:
                break
                
        return False

    def _log_activity(self, entry: dict):
        """Aktivite loguna ekle."""
        self._activity_log.append(entry)
        if len(self._activity_log) > self._MAX_LOG:
            self._activity_log = self._activity_log[-self._MAX_LOG:]
        # WebSocket ile panele bildir
        self.state_manager._notify("activity", entry)

    async def handle_register_supervisor(self, request: web.Request) -> web.Response:
        """IDE YZ oturumunu denetleyici olarak kaydet.

        Denetleyici oturumlar izin kontrolünden muaftır — tool çağrıları
        loglanır ama panel'de izin kartı çıkmaz, bekleme olmaz.
        """
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"error": "Invalid JSON"}, status=400)

        conv_id = data.get("conversation_id", "")
        if not conv_id:
            return web.json_response({"error": "conversation_id required"}, status=400)

        self._supervisor_conversations.add(conv_id)

        # Agent state'inde de işaretle
        agent = self.state_manager.find_agent_by_conversation(conv_id)
        if agent:
            self.state_manager.update_status(
                agent.id, AgentStatus.RUNNING,
                current_action="Denetleyici (YK Başkanı)"
            )

        return web.json_response({
            "ok": True,
            "conversation_id": conv_id,
            "supervisors": list(self._supervisor_conversations)
        })
