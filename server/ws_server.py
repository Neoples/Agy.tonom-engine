"""WebSocket Server — Panel'e gerçek zamanlı veri gönderen ve
panel'den komut alan server.

Port 8766'da çalışır.
"""

import asyncio
import json
from dataclasses import asdict
from typing import Set

import websockets


class WSServer:
    """Panel ile gerçek zamanlı iletişim."""

    def __init__(self, host: str = "0.0.0.0", port: int = 8766):
        self.host = host
        self.port = port
        self.clients: Set = set()
        self.state_manager = None  # main.py'den set edilir
        self.hook_handler = None   # main.py'den set edilir

    def set_dependencies(self, state_manager, hook_handler):
        """main.py state_manager ve hook_handler'ı bağlar."""
        self.state_manager = state_manager
        self.hook_handler = hook_handler

    async def handler(self, websocket):
        """Yeni client bağlantısı."""
        self.clients.add(websocket)
        print(f"[WS] Panel bağlandı. Toplam: {len(self.clients)}")

        try:
            # İlk bağlantıda mevcut state'i gönder
            if self.state_manager:
                state_data = self.state_manager.get_full_state_dict()
                # Aktivite geçmişini de ekle
                if self.hook_handler:
                    state_data["activities"] = self.hook_handler._activity_log[-50:]
                await websocket.send(json.dumps({
                    "type": "full_state",
                    "data": state_data
                }))

            # Panel'den gelen komutları dinle
            async for message in websocket:
                try:
                    await self._handle_command(json.loads(message), websocket)
                except Exception as e:
                    print(f"[WS] Komut hatası: {e}")
                    await websocket.send(json.dumps({
                        "type": "error",
                        "data": {"message": str(e)}
                    }))
        finally:
            self.clients.discard(websocket)
            print(f"[WS] Panel ayrıldı. Toplam: {len(self.clients)}")

    async def _handle_command(self, command: dict, websocket):
        """Panel'den gelen komutu işle."""
        cmd_type = command.get("type", "")

        if cmd_type == "approve_permission":
            perm_id = command["perm_id"]
            if self.hook_handler:
                # hook_handler'daki pending decision'ı çöz
                pending = self.hook_handler._pending_decisions.get(perm_id)
                if pending:
                    pending["decision"] = "allow"
                    pending["event"].set()
                    self.state_manager.resolve_permission(perm_id, "allow")

        elif cmd_type == "deny_permission":
            perm_id = command["perm_id"]
            reason = command.get("reason", "Panel'den reddedildi")
            if self.hook_handler:
                pending = self.hook_handler._pending_decisions.get(perm_id)
                if pending:
                    pending["decision"] = "deny"
                    pending["reason"] = reason
                    pending["event"].set()
                    self.state_manager.resolve_permission(perm_id, "deny")

        elif cmd_type == "get_activity":
            limit = command.get("limit", 50)
            if self.hook_handler:
                await websocket.send(json.dumps({
                    "type": "activity_log",
                    "data": self.hook_handler._activity_log[-limit:]
                }))

        elif cmd_type == "kill_agent":
            agent_id = command.get("agent_id", "")
            kill_children = command.get("kill_children", False)
            if self.state_manager:
                from engine.state_manager import AgentStatus
                agent = self.state_manager.get_agent(agent_id)
                if agent:
                    self.state_manager.update_status(
                        agent_id, AgentStatus.KILLED,
                        current_action="Kullanıcı tarafından öldürüldü"
                    )
                    if kill_children:
                        for child_id in agent.children_ids:
                            child = self.state_manager.get_agent(child_id)
                            if child and child.status not in (AgentStatus.KILLED, AgentStatus.COMPLETED):
                                self.state_manager.update_status(
                                    child_id, AgentStatus.KILLED,
                                    current_action="Parent ile birlikte öldürüldü"
                                )

        elif cmd_type == "pause_agent":
            agent_id = command.get("agent_id", "")
            if self.state_manager:
                from engine.state_manager import AgentStatus
                self.state_manager.update_status(
                    agent_id, AgentStatus.PAUSED,
                    current_action="Kullanıcı tarafından duraksatıldı"
                )

        elif cmd_type == "resume_agent":
            agent_id = command.get("agent_id", "")
            if self.state_manager:
                from engine.state_manager import AgentStatus
                agent = self.state_manager.get_agent(agent_id)
                if agent and agent.status == AgentStatus.PAUSED:
                    self.state_manager.update_status(
                        agent_id, AgentStatus.RUNNING,
                        current_action="Devam ettiriliyor"
                    )

        elif cmd_type == "inject_message":
            agent_id = command.get("agent_id", "")
            message = command.get("message", "")
            if self.hook_handler and self.state_manager:
                from datetime import datetime
                agent = self.state_manager.get_agent(agent_id)
                if agent and message:
                    if agent.conversation_id not in self.hook_handler._pending_injections:
                        self.hook_handler._pending_injections[agent.conversation_id] = []
                    self.hook_handler._pending_injections[agent.conversation_id].append(message)
                    
                    self.hook_handler._log_activity({
                        "type": "message_injected",
                        "agent_id": agent_id,
                        "message": message,
                        "timestamp": datetime.now().isoformat()
                    })

    async def broadcast(self, message: dict):
        """Tüm client'lara mesaj yayınla."""
        if not self.clients:
            return
        text = json.dumps(message, default=str)
        await asyncio.gather(
            *[client.send(text) for client in self.clients],
            return_exceptions=True
        )

    async def start(self):
        """WebSocket server başlat."""
        self._server = await websockets.serve(
            self.handler, self.host, self.port
        )
        return self._server
