/**
 * Metrics — Alt bar'ı günceller.
 */
class MetricsBar {
  constructor(containerId) {
    this.container = document.getElementById(containerId);
  }

  update(metrics) {
    this.container.innerHTML = `
      <span>📊 Toplam: <strong>${metrics.total}</strong> ajan</span>
      <span class="sep">│</span>
      <span>🟢 <strong>${metrics.active}</strong> aktif</span>
      <span>🟣 <strong>${metrics.waiting}</strong> bekliyor</span>
      <span>🔵 <strong>${metrics.completed}</strong> tamamlandı</span>
      <span>🔴 <strong>${metrics.failed}</strong> durduruldu/hatalı</span>
      <span class="sep">│</span>
      <span>🪙 <strong>${metrics.totalTokens.toLocaleString()}</strong> token</span>
    `;
  }
}
