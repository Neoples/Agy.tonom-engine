"""Autonom Engine — Ana giriş noktası.

HTTP server (hook endpoint'leri) + WebSocket server'ı başlatır.
Hook scriptleri → HTTP → bu backend → WebSocket → Panel
"""

import asyncio
import sys

# Windows encoding fix
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

from aiohttp import web
from engine.state_manager import StateManager
from engine.hook_handler import HookHandler
from server.ws_server import WSServer


HTTP_PORT = 8765
WS_PORT = 8766


async def main():
    print("=" * 50)
    print("  AUTONOM ENGINE v2 — IDE Hook Tabanlı")
    print("=" * 50)

    # 1. State Manager
    state_manager = StateManager("state/state.json")
    print(f"  ✅ StateManager hazır ({len(state_manager.agents)} ajan yüklendi)")

    # 2. WebSocket Server
    ws_server = WSServer(host="0.0.0.0", port=WS_PORT)

    # 3. Hook Handler
    hook_handler = HookHandler(state_manager)

    # Bağımlılıkları bağla
    ws_server.set_dependencies(state_manager, hook_handler)

    # State değişikliklerini WS'ye bağla
    def on_state_change(event_type, data):
        from dataclasses import asdict
        payload = data
        if hasattr(data, '__dataclass_fields__'):
            payload = asdict(data)
            if hasattr(data, 'status'):
                payload['status'] = data.status.value
        return ws_server.broadcast({
            "type": event_type,
            "data": payload
        })

    state_manager.on_change(on_state_change)

    # 4. HTTP Server (CORS + Hook routes)
    @web.middleware
    async def cors_middleware(request, handler):
        if request.method == "OPTIONS":
            resp = web.Response()
        else:
            try:
                resp = await handler(request)
            except web.HTTPException as ex:
                resp = ex
        resp.headers['Access-Control-Allow-Origin'] = '*'
        resp.headers['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS'
        resp.headers['Access-Control-Allow-Headers'] = 'Content-Type'
        return resp

    app = web.Application(middlewares=[cors_middleware])
    hook_handler.register_routes(app)

    # Panel static dosyalarını sun
    import os
    panel_dir = os.path.join(os.getcwd(), 'panel')
    if os.path.isdir(panel_dir):
        app.router.add_static('/panel/', path=panel_dir, name='panel', show_index=True)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, '0.0.0.0', HTTP_PORT)

    # 5. Her şeyi başlat
    await site.start()
    await ws_server.start()

    print(f"  ✅ HTTP API:    http://localhost:{HTTP_PORT}")
    print(f"  ✅ WebSocket:   ws://localhost:{WS_PORT}")
    print(f"  ✅ Panel:       http://localhost:{HTTP_PORT}/panel/index.html")
    print()
    print("  Hook scriptleri .agents/hooks.json ile yapılandırılmış.")
    print("  IDE veya CLI agent'ın tool çağrıları")
    print("  otomatik olarak bu backend'e yönlendirilir.")
    print()
    print("  Ctrl+C ile durdurun.")
    print("=" * 50)

    # Sonsuza kadar bekle
    try:
        await asyncio.Event().wait()
    except asyncio.CancelledError:
        pass
    finally:
        state_manager.force_save()
        await runner.cleanup()
        print("\n  Backend durduruldu.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n  Kapatılıyor...")
