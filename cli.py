"""Autonom Engine CLI — Komut satırından backend yönetimi.

Kullanım:
  python cli.py health
  python cli.py status
  python cli.py activity
  python cli.py permissions
  python cli.py decide <perm_id> allow|deny [reason]
"""

import argparse
import json
import sys
import urllib.request
import urllib.error

# Windows encoding fix
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

BASE_URL = "http://localhost:8765"


def api_get(path: str) -> dict:
    """GET isteği."""
    try:
        req = urllib.request.Request(f"{BASE_URL}{path}")
        resp = urllib.request.urlopen(req, timeout=5)
        return json.loads(resp.read().decode('utf-8'))
    except urllib.error.URLError as e:
        print(f"❌ Bağlantı hatası: {e}")
        print("   Backend çalışıyor mu? → python main.py")
        sys.exit(1)


def api_post(path: str, data: dict) -> dict:
    """POST isteği."""
    try:
        payload = json.dumps(data).encode('utf-8')
        req = urllib.request.Request(
            f"{BASE_URL}{path}",
            data=payload,
            headers={"Content-Type": "application/json"}
        )
        resp = urllib.request.urlopen(req, timeout=10)
        return json.loads(resp.read().decode('utf-8'))
    except urllib.error.URLError as e:
        print(f"❌ Bağlantı hatası: {e}")
        print("   Backend çalışıyor mu? → python main.py")
        sys.exit(1)


def cmd_health(args):
    result = api_get('/health')
    print(f"\n  ✅ Backend: {result['status']}")
    print(f"  📊 Ajan:    {result['agents']}")
    print(f"  🛡️ İzin:    {result['pending_permissions']} bekliyor")
    print()


def cmd_status(args):
    result = api_get('/api/status')
    agents = result.get('agents', {})
    if not agents:
        print("📭 Hiç ajan yok.")
        return

    print(f"\n  {'ID':<20} {'Durum':<18} {'Tool':<20} {'Görev'}")
    print("  " + "-" * 78)
    for id, agent in agents.items():
        status_emoji = {
            "running": "🟢",
            "idle": "⚪",
            "waiting_permission": "🟡",
            "paused": "⏸️",
            "completed": "✅",
            "error": "🔴",
            "killed": "☠️"
        }.get(agent['status'], "❓")
        print(f"  {id:<20} {status_emoji} {agent['status']:<15} {agent.get('current_tool', ''):<20} {agent['task'][:30]}")
    print()


def cmd_activity(args):
    result = api_get(f'/api/activity?limit={args.limit}')
    if not result:
        print("📭 Henüz aktivite yok.")
        return

    print(f"\n  Son {len(result)} aktivite:")
    print("  " + "-" * 60)
    for entry in result:
        ts = entry.get('timestamp', '')[-8:]  # HH:MM:SS
        etype = entry.get('type', '')
        tool = entry.get('tool', '')
        agent = entry.get('agent_id', '')[:12]
        if etype == 'tool_call':
            print(f"  {ts}  🔧 {tool:<25} [{agent}]")
        elif etype == 'tool_done':
            print(f"  {ts}  ✅ {tool:<25} [{agent}]")
        elif etype == 'permission_resolved':
            dec = entry.get('decision', '')
            emoji = "✅" if dec == "allow" else "❌"
            print(f"  {ts}  {emoji} İzin: {tool:<20} [{agent}] → {dec}")
        elif etype == 'invocation':
            num = entry.get('invocation_num', 0)
            print(f"  {ts}  🤖 Model çağrısı #{num:<10} [{agent}]")
    print()


def cmd_permissions(args):
    result = api_get('/api/status')
    perms = result.get('pending_permissions', {})
    if not perms:
        print("✅ Bekleyen izin yok.")
        return

    print(f"\n  Bekleyen İzinler ({len(perms)}):")
    print("  " + "-" * 60)
    for perm_id, perm in perms.items():
        print(f"  🛡️ {perm_id}")
        print(f"     Tool: {perm['tool_name']}")
        print(f"     Ajan: {perm['agent_id']}")
        print(f"     Zaman: {perm['requested_at']}")
        print()

    print("  İzin vermek için: python cli.py decide <perm_id> allow")
    print("  Reddetmek için:   python cli.py decide <perm_id> deny")
    print()


def cmd_decide(args):
    result = api_post('/api/permission/decide', {
        "perm_id": args.perm_id,
        "decision": args.decision,
        "reason": args.reason or ""
    })
    if result.get('ok'):
        emoji = "✅" if args.decision == "allow" else "❌"
        print(f"  {emoji} {args.perm_id} → {args.decision}")
    else:
        print(f"  ❌ Hata: {result.get('error', 'Bilinmeyen')}")


def cmd_kill(args):
    result = api_post('/api/agent/kill', {
        "agent_id": args.agent_id,
        "kill_children": args.children
    })
    if result.get('ok'):
        print(f"  ☠️ {args.agent_id} öldürüldü")
    else:
        print(f"  ❌ Hata: {result.get('error', 'Bilinmeyen')}")


def cmd_pause(args):
    result = api_post('/api/agent/pause', {"agent_id": args.agent_id})
    if result.get('ok'):
        print(f"  ⏸️ {args.agent_id} duraksatıldı")
    else:
        print(f"  ❌ Hata: {result.get('error', 'Bilinmeyen')}")


def cmd_resume(args):
    result = api_post('/api/agent/resume', {"agent_id": args.agent_id})
    if result.get('ok'):
        print(f"  ▶️ {args.agent_id} devam ettiriliyor")
    else:
        print(f"  ❌ Hata: {result.get('error', 'Bilinmeyen')}")


def main():
    parser = argparse.ArgumentParser(description="Autonom Engine CLI")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("health", help="Backend durumunu kontrol et")
    sub.add_parser("status", help="Ajan durumlarını göster")

    p_act = sub.add_parser("activity", help="Aktivite logunu göster")
    p_act.add_argument("--limit", type=int, default=20)

    sub.add_parser("permissions", help="Bekleyen izinleri göster")

    p_dec = sub.add_parser("decide", help="İzin kararı ver")
    p_dec.add_argument("perm_id", help="İzin ID (perm_1, perm_2, ...)")
    p_dec.add_argument("decision", choices=["allow", "deny"])
    p_dec.add_argument("reason", nargs="?", default="", help="Karar sebebi")

    p_kill = sub.add_parser("kill", help="Ajanı öldür")
    p_kill.add_argument("agent_id", help="Ajan ID")
    p_kill.add_argument("--children", action="store_true", help="Alt ajanları da öldür")

    p_pause = sub.add_parser("pause", help="Ajanı duraksat")
    p_pause.add_argument("agent_id", help="Ajan ID")

    p_resume = sub.add_parser("resume", help="Ajanı devam ettir")
    p_resume.add_argument("agent_id", help="Ajan ID")

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return

    commands = {
        "health": cmd_health,
        "status": cmd_status,
        "activity": cmd_activity,
        "permissions": cmd_permissions,
        "decide": cmd_decide,
        "kill": cmd_kill,
        "pause": cmd_pause,
        "resume": cmd_resume,
    }
    commands[args.command](args)


if __name__ == "__main__":
    main()
