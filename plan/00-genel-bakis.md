# AUTONOM ENGINE v2 — ARCHITECTURAL REFERENCE GUIDE

Bu belge, **Autonom Engine v2** sisteminin uçtan uca mimarisini, asenkron iletişim mantığını, otomatik onay politikalarını, süreç yaşam döngüsü denetimlerini ve gelecekteki geliştiricilere/modellerine (AI) referans olması gereken kritik sistem detaylarını içerir.

---

## 1. Komuta ve Hiyerarşi Mimarisi

Sistem, dört katmanlı bir hiyerarşi üzerinde çalışacak şekilde tasarlanmıştır:

```
┌─────────────────────────────────────────────────────────────┐
│  👤 KULLANICI (Genel Kurul Başkanı)                         │
│  - Kontrol Paneli üzerinden görsel izleme yapar.            │
│  - Kritik işlemlerde manuel karar verir (İzin / Red).        │
│  - IDE'ye başlangıç promptunu girer.                        │
└──────────────────┬──────────────────────────────────────────┘
                   │ Prompt girer
┌──────────────────┴──────────────────────────────────────────┐
│  🧠 IDE YAPAY ZEKASI (Yönetim Kurulu Başkanı / Supervisor)  │
│  - Üst düzey planlama yapar, stratejiyi belirler.           │
│  - Genel Müdür (GM) ajanını terminal'den başlatır.         │
│  - Tüm süreci WebSocket ve API üzerinden denetler.          │
└──────────────────┬──────────────────────────────────────────┘
                   │ agy --dangerously-skip-permissions -p "..."
┌──────────────────┴──────────────────────────────────────────┐
│  🎯 GENEL MÜDÜR AJAN (İcracı / Teamwork)                    │
│  - Verilen görevi alt parçalara (sub-tasks) böler.          │
│  - define_subagent ve invoke_subagent ile alt ajanları açar.│
│  - Sonuçları derleyip Yönetim Kurulu Başkanı'na raporlar.   │
└──────────────────┬──────────────────────────────────────────┘
                   │ Sub-agent delegasyonu
┌──────────────────┴──────────────────────────────────────────┐
│  👷 UZMAN ALT AJANLAR (Müdürler / Coder / Explorer)         │
│  - Sadece kendilerine verilen spesifik tekil işi yapar.     │
│  - Görevi tamamlayınca parent ajana sonuç raporunu döner.    │
└─────────────────────────────────────────────────────────────┘
```

---

## 2. Asenkron İletişim ve Hook Akışı

Ajanların sistem üzerinde attığı her adım (tool çağrıları, model yanıtları) intercept edilerek backend üzerinden panele aktarılır:

```
[Ajan A] ──(Tool çağrısı)──> [hooks/pre_tool_use.py]
                                  │
                             (HTTP POST)
                                  ▼
                         [engine/hook_handler.py]
                                  │
               ┌──────────────────┴──────────────────┐
        (Kural Eşleşmesi)                    (Kural Yoksa)
               │                                     │
         [Auto-Approve]                      [Panel / Event]
        (Anında Karar)                    (Event Loop Wait)
               │                                     │
               └──────────────────┬──────────────────┘
                                  ▼
                         [engine/state_manager.py] ──(WS Broadcast)──> [Kontrol Paneli]
                                  │
                           (HTTP Response)
                                  ▼
                       [hooks/pre_tool_use.py] ──(stdout: decision)──> [Ajan A (Çalışır/Durur)]
```

---

## 3. Otomatik Onay Politikası (Auto-Approve Policy Engine)

Ajanların işlemlerini bloke etmeden ve arayüzde sürekli manuel tıklama gerektirmeden hızlıca onaylamak için `state/policy.json` mekanizması kurulmuştur.

* **Kural Dosyası Konumu:** `state/policy.json`
* **Yapısı:**
  ```json
  {
    "rules": [
      {
        "tool_name": "invoke_subagent",
        "action": "allow",
        "args": {}
      },
      {
        "tool_name": "write_to_file",
        "action": "allow",
        "args": {
          "TargetFile": ".*[\\\\/]state[\\\\/].*"
        }
      }
    ]
  }
  ```
* **Regex Desteği:** `args` altındaki parametreler (örneğin `TargetFile` veya `CommandLine`), ajanın çağırdığı argümanlarla Regex `re.search()` kullanılarak karşılaştırılır. Eşleşme durumunda `action` alanındaki karar (`allow`/`deny`) anında uygulanır.
* **Eşleşme Olmadığında:** Varsayılan izin akışına düşer (Tehlikeli tool'lar için 15 saniyelik panel onay beklemesi başlar, 15 saniye sonunda otomatik `allow` kararı üretilir).

---

## 4. Supervisor (Yönetim Kurulu Başkanı) Hakları ve Bypass Modu

IDE Yapır Zekası (siz), sistem üzerinde üst düzey denetim sahibi olduğunuz için onay kurgularından tamamen muaf tutulmalısınız.

* **Supervisor ID:** `89870887-fa4d-4303-915d-2951014ba0d8`
* **İzin Muafiyeti:** `HookHandler` başlatılırken bu ID `_supervisor_conversations` setine eklenir. Sizin tarafınızdan yapılan tüm tehlikeli tool çağrıları (`run_command` vb.) panelde onay istemeden anında `allow` döner.
* **Statü Kilidinin Çözülmesi (`state_manager.py`):** Normal şartlarda tamamlanan (`completed`), kapatılan (`killed`) veya hata alan (`error`) ajanların durumları güvenlik amacıyla kilitlenir. Ancak supervisor ajanının çalışmaya devam edebilmesi için bu kilit bypass edilmiştir:
  ```python
  if agent.status in (AgentStatus.COMPLETED, AgentStatus.KILLED, AgentStatus.ERROR):
      if agent.conversation_id == "89870887-fa4d-4303-915d-2951014ba0d8":
          pass  # Supervisor statüsü kilitlenmez, tekrar RUNNING olabilir
  ```

---

## 5. D3 Harita Node Kararlılığı & Görsel Tasarım

Arayüzde (panel) ajanların birbiriyle ilişkilerini gösteren D3.js tabanlı ağaç yapısı bulunmaktadır.

* **Fiziksel Sınırlar & İtme:** Node'ların arayüz dışına çıkmasını engellemek için `panel/js/agent-map.js` üzerinde `_boundaryForce` uygulanmıştır ve koordinatlar `30px` marjla ekran sınırlarına clamp edilmiştir.
* **Jitter (Titreme) Engelleme:** Her durum güncellemesinde `simulation.restart()` çağrısı yapılması düğümlerin sürekli titremesine sebep oluyordu. Bu durum, yalnızca hiyerarşik veya yapısal bir değişiklik olduğunda (node/link sayısı değiştiğinde) simülasyonun restart edilmesi sağlanarak çözülmüştür.
* **Odak Kaybının Önlenmesi (`sidebar.js`):** Sidebar periyodik DOM güncellemeleri yaparken kullanıcının `#inject-msg` textarea odağını veya yazdığı metinleri kaybetmemesi için güncelleme öncesinde imleç pozisyonu, odak durumu ve yazılan içerik belleğe alınır ve güncelleme sonrasında geri yüklenir.

---

## 6. Süreç Yaşam Döngüsü ve Liveness Checker (Windows Uyumlu)

* **Ctrl+C / SIGINT Algılama:** Ajanların terminalde yarıda kesilmesi durumunda hayalet düğüm kalmaması için Windows API (`kernel32.dll`) kullanılarak sürecin canlılığı 4 saniyede bir kontrol edilir. `OpenProcess` ve `GetExitCodeProcess` çağrıları `exit_code == 259` (STILL_ACTIVE) durumunu kontrol eder. Aktif olmayan süreçlerin durumları `killed` yapılır ve 30 saniye sonra panelden silinmesi planlanır.
* **Grandparent PID Tespiti:** Windows üzerinde hook scriptleri çalıştırıldığında `os.getppid()` çağrısı en yakın kabuk sürecini (`powershell.exe` veya `cmd.exe`) döner. Bu durum yanlış süreçlerin takip edilmesine sebep oluyordu. Win32 native `CreateToolhelp32Snapshot` API'si ile süreç ağacı taranarak aradaki kabuk süreçleri bypass edilir ve asıl parent PID doğru şekilde tespit edilir.

---

## 7. AI Modeline Altın İpuçları (Kendime Notlar)

1. **PowerShell Stdin Kilitlenmeleri:** Windows ortamında terminalden `agy` ajanlarını arka planda başlatırken mutlaka stdin'i kapatın. Aksi takdirde süreç kilitlenir.
   * *Doğru Kullanım:* `$null | agy --dangerously-skip-permissions -p "..."`
2. **MCP Sunucu Kullanımı:** IDE içerisinde geliştirme yaparken ve doküman ararken google-developer-knowledge gibi MCP araçlarını (`search_documents`, `answer_query`) kullanmayı ihmal etmeyin. Büyük kod ve mimari yapılarda araştırma yapmayı inanılmaz derecede hızlandırır.
3. **Statü Takibi:** `/api/status` endpoint'i tüm ajanların RAM üzerindeki güncel durumunu verir. Bir işlemin tamamlanıp tamamlanmadığını anlamak için bu API'yi `read_url_content` ile okumak en pratik yoldur.
