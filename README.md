# Super Agent 2.11.0

Yerel Ollama modelleriyle çalışan, planlayan → uygulayan → doğrulayan → onaran CLI kodlama ajanı.

```bash
python -m super_agent
python3 tests_smoke.py
python3 tests_regression.py   # Ollama gerekmez
```

## 2.11.0 — süreç bağlamı + sistem/ağ fazı

- **surec_id/pid/port** executor özetinde görünür; her adımda çalışan süreç listesi context'e eklenir
- **hazir_mod=hemen**: hazır sinyali olmayan izleme komutlarında (airodump, tcpdump, ping…) anında dönüş
- **surec_girdi_gonder** + `etkilesimli=True`: stdin üzerinden girdi
- Süreç kaydı `sessions/surec_kayitlari.json`; agent açılışında yetim süreç uyarısı
- **SUPER_AGENT_MAX_SUREC** (varsayılan 8)
- Yeni faz **sistem_gorevi**: tarama/izleme/yakalama/pentest istekleri artık arastirma kısıtlarına düşmez
- curl -N / tail -f / tcpdump → surec_baslat yönlendirmesi
- find -exec {} / -delete ve kaçırılmış `\;` güvenlik sıkılaştırması

## 2.10.0
Arka plan süreç araçları (surec_baslat/log/durum/durdur), sunucu komut reddi, planner JSON normalizasyonu.

## Ortam
- `SUPER_AGENT_MAX_SUREC`, `SUPER_AGENT_ADIM_DUVAR`, `SUPER_AGENT_ALLOW_SUDO=0` (korunur)
