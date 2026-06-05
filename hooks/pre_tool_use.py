#!/usr/bin/env python3
"""PreToolUse Hook — Tool çalışmadan ÖNCE ateşlenir.

stdin'den JSON okur, backend'e HTTP POST atar.
Backend izin gerektiriyorsa, kullanıcı panel'den cevap verene kadar bekler.
stdout'a JSON yazar: {"decision": "allow"} veya {"decision": "deny", "reason": "..."}
"""

import json
import sys
import urllib.request
import urllib.error
import os

BACKEND_URL = "http://localhost:8765/api/hook/pre_tool_use"


def get_real_parent_pid():
    pid = os.getpid()
    ppid = os.getppid() if hasattr(os, "getppid") else None
    if sys.platform != "win32" or not ppid:
        return ppid
    try:
        import ctypes
        from ctypes import wintypes
        class PROCESSENTRY32(ctypes.Structure):
            _fields_ = [
                ("dwSize", wintypes.DWORD),
                ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_void_p),
                ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", wintypes.LONG),
                ("dwFlags", wintypes.DWORD),
                ("szExeFile", ctypes.c_char * 260)
            ]
        TH32CS_SNAPPROCESS = 0x00000002
        hSnapshot = ctypes.windll.kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if hSnapshot == -1:
            return ppid
        pe = PROCESSENTRY32()
        pe.dwSize = ctypes.sizeof(PROCESSENTRY32)
        grandparent_pid = ppid
        if ctypes.windll.kernel32.Process32First(hSnapshot, ctypes.byref(pe)):
            processes = {}
            while True:
                processes[pe.th32ProcessID] = (pe.th32ParentProcessID, pe.szExeFile.decode('ansi', errors='ignore').lower())
                if not ctypes.windll.kernel32.Process32Next(hSnapshot, ctypes.byref(pe)):
                    break
            if ppid in processes:
                p_parent, p_name = processes[ppid]
                if any(x in p_name for x in ('cmd.exe', 'powershell.exe', 'conhost.exe')):
                    grandparent_pid = p_parent
        ctypes.windll.kernel32.CloseHandle(hSnapshot)
        return grandparent_pid
    except Exception:
        return ppid


def main():
    # stdin'den hook verisini oku
    try:
        raw = sys.stdin.read()
        input_data = json.loads(raw) if raw.strip() else {}
    except Exception:
        # Parse edilemezse izin ver
        print(json.dumps({"decision": "allow"}))
        return

    # Backend'e gönderilecek payload
    payload = {
        "toolName": input_data.get("toolCall", {}).get("name", "unknown"),
        "toolArgs": input_data.get("toolCall", {}).get("args", {}),
        "conversationId": input_data.get("conversationId", ""),
        "workspacePaths": input_data.get("workspacePaths", []),
        "stepIdx": input_data.get("stepIdx", 0),
        "pid": get_real_parent_pid(),
    }

    try:
        data = json.dumps(payload).encode('utf-8')
        req = urllib.request.Request(
            BACKEND_URL,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        # Long-poll: backend izin bekleyebilir, 30 sn timeout
        resp = urllib.request.urlopen(req, timeout=30)
        result = json.loads(resp.read().decode('utf-8'))

        # Backend'den gelen karar
        decision = result.get("decision", "allow")
        reason = result.get("reason", "")

        output = {"decision": decision}
        if reason:
            output["reason"] = reason

        print(json.dumps(output))

    except urllib.error.URLError:
        # Backend kapalı — otomatik izin ver
        print(json.dumps({"decision": "allow"}))
    except Exception as e:
        # Herhangi bir hata — logla ve izin ver
        sys.stderr.write(f"[pre_tool_use hook] Hata: {e}\n")
        print(json.dumps({"decision": "allow"}))


if __name__ == "__main__":
    main()
