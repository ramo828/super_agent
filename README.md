# Super Agent 2.14.0

```bash
python -m super_agent
python -m super_agent --resume <run_id>
python3 tests/run_tests.py
```

## 2.14 kritik
- **K6:** LLM yoksa kitap BLOKE; şablon metin başarı sayılmaz.
- **FakeLLM** yalnızca tests/; `kaynak: fake_llm` teslim edilemez.
- **Resume** brief.json’u ezmez; `/devam` gerçekten çalıştırır.
- **Denetim** tekrar/yer tutucu/şablon imzası → yazı kapısı.
- Yönlendirici modeli gerçek LLM sarmalayıcısına bağlanır (Ollama ayaktaysa).

Sürüm: `config.VERSION`
