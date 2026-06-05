# 🤖 Autonom Engine v2 (Faz 3)

> [!WARNING]
> **ÖNEMLİ UYARI: DESTEK VE GÜNCELLEME YOKTUR**
> Bu proje tamamen olduğu gibi (AS-IS) yayınlanmıştır. Herhangi bir güncelleme, bakım, hata düzeltme veya teknik destek verilmeyecektir. Soru, talep veya hata bildirimleri için lütfen iletişim kurmayınız. Depo salt okunur (read-only) mantığıyla paylaşılmıştır.

Autonom Engine, IDE ve komut satırı araçlarıyla (CLI) tam entegre çalışan, dinamik hiyerarşik çoklu ajan (multi-agent) orkestrasyon motoru ve web tabanlı modern kontrol panelidir. 

Ajanların durumlarını, araç (tool) çağrılarını ve aralarındaki mesajlaşmaları gerçek zamanlı olarak izlemenizi, manuel onay/red süreçlerini yönetmenizi ve hiyerarşi kurallarını işletmenizi sağlar.

---

## ✨ Özellikler

- **Hiyerarşik Çoklu Ajan Yönetimi**: Root ajan altından dinamik olarak alt ajanlar (`Subagents`) oluşturulabilir ve yönetilebilir.
- **🛡️ Katı Politika ve Sınır Kuralları**:
  - **Dikey Derinlik Sınırı**: Maksimum 3. seviyeye kadar alt ajan derinliği (`Root -> L1 -> L2 -> L3`) desteklenir. 4. seviyeye geçiş otomatik olarak engellenir.
  - **Yatay Çocuk Sınırı**: Seviye 1 ajanlar en fazla **5 çocuk**, Seviye 2 ajanlar en fazla **2 çocuk** oluşturabilir.
- **⚡ Çift Tetiklemeli Kontrol Arayüzü**: Kontrol paneli üzerindeki tüm aksiyonlar (Duraklat, Devam, Öldür, Mesaj Enjeksiyonu, İzin Kararları) hem WebSocket hem de doğrudan HTTP POST API üzerinden yedekli çalışır.
- **🎨 Canlı SVG Ajan Haritası**:
  - D3.js tabanlı force-directed grafik üzerinde dinamik hiyerarşik ağaç gösterimi.
  - Ajanlar arası mesajlaşmaları gösteren **mor pulsing çizgiler** ve geçici mesaj balonları.
  - Gerçekleştirilen işlemlerin detaylı Türkçe açıklamaları (Örn: *'test_file.txt' dosyası yazılıyor...*).
- **🛡️ Güvenlik ve İzin Yönetimi**: Hassas dosya yazma veya komut çalıştırma araçları çalışmadan önce panelden izin istenir veya `policy.json` kurallarına göre otomatik karar verilir.

---

## 🛠️ Kurulum ve Çalıştırma

### Gereksinimler

- Python 3.10+
- Modern Web Tarayıcısı (Chrome, Edge, Firefox vb.)
- Antigravity CLI (`agy`) kurulu ve yapılandırılmış olmalıdır.

### 1. Bağımlılıkları Yükleyin

```bash
pip install -r requirements.txt
```

### 2. Sunucuyu Başlatın

```bash
python main.py
```

Sunucu başarıyla ayağa kalktığında aşağıdaki adresleri göreceksiniz:
- **HTTP API**: `http://localhost:8765`
- **WebSocket**: `ws://localhost:8766`
- **Kontrol Paneli**: [http://localhost:8765/panel/index.html](http://localhost:8765/panel/index.html)

---

## 📂 Dizin Yapısı

```
autonom/
├── engine/
│   ├── hook_handler.py     # HTTP API ve Hook endpoint'lerini yönetir
│   └── state_manager.py    # RAM + JSON debounced kalıcı durum yönetimi
├── server/
│   └── ws_server.py        # Real-time WebSocket sunucusu
├── panel/                  # Modern web arayüzü (D3.js & Vanilla JS/CSS)
│   ├── index.html
│   ├── css/
│   └── js/
├── state/
│   ├── state.json          # Kaydedilen son durum
│   └── policy.json         # Otomatik izin kuralları
├── cli.py                  # Backend yönetimi için CLI aracı
└── main.py                 # Ana giriş noktası
```

---

## 🔌 API Referansı

### Ajan Kontrolleri (POST)
- `/api/agent/launch`: Yeni root ajan başlatır.
- `/api/agent/kill`: Belirtilen ajanı (ve isteğe bağlı olarak alt ajanlarını) sonlandırır.
- `/api/agent/pause`: Ajanın çalışmasını duraksatır.
- `/api/agent/resume`: Duraksatılmış ajanı devam ettirir.
- `/api/agent/inject`: Çalışan ajanın konuşmasına dışarıdan mesaj enjekte eder.

---

## 🤝 Katkıda Bulunma

1. Bu depoyu çatallayın (Fork).
2. Yeni bir özellik dalı (Feature Branch) oluşturun: `git checkout -b feature/yeniozellik`
3. Değişikliklerinizi kaydedin: `git commit -am 'Yeni özellik eklendi'`
4. Dalınızı gönderin: `git push origin feature/yeniozellik`
5. Bir Çekme İsteği (Pull Request) oluşturun.

---

## 📄 Lisans

Bu proje **MIT Lisansı** ile lisanslanmıştır.
