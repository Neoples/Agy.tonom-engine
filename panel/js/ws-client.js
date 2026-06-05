/**
 * WebSocket Client — Backend'e bağlanır, auto-reconnect yapar.
 */
class WSClient {
  constructor(url = 'ws://localhost:8766') {
    this.url = url;
    this.ws = null;
    this.handlers = {};
    this.reconnectDelay = 1000;
    this.maxReconnectDelay = 16000;
    this.isConnected = false;
  }

  connect() {
    try {
      this.ws = new WebSocket(this.url);

      this.ws.onopen = () => {
        this.isConnected = true;
        this.reconnectDelay = 1000;
        this._emit('connected');
        console.log('[WS] Bağlandı');
      };

      this.ws.onmessage = (event) => {
        try {
          const msg = JSON.parse(event.data);
          this._emit(msg.type, msg.data);
        } catch (e) {
          console.error('[WS] Parse hatası:', e);
        }
      };

      this.ws.onclose = () => {
        this.isConnected = false;
        this._emit('disconnected');
        console.log('[WS] Bağlantı koptu, yeniden deneniyor...');
        setTimeout(() => this.connect(), this.reconnectDelay);
        this.reconnectDelay = Math.min(this.reconnectDelay * 2, this.maxReconnectDelay);
      };

      this.ws.onerror = (error) => {
        console.error('[WS] Hata:', error);
      };
    } catch (e) {
      console.error('[WS] Bağlantı hatası:', e);
      setTimeout(() => this.connect(), this.reconnectDelay);
    }
  }

  send(type, data = {}) {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type, ...data }));
    }
  }

  on(event, handler) {
    if (!this.handlers[event]) this.handlers[event] = [];
    this.handlers[event].push(handler);
  }

  _emit(event, data) {
    (this.handlers[event] || []).forEach(fn => fn(data));
  }
}

const wsClient = new WSClient();
