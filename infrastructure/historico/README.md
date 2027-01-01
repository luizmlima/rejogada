# Roteiros históricos

Produziram resultados guardados em `docs/benchmarks/` e foram substituídos. Ficam aqui só como referência: não são testados nem mantidos, e os caminhos dentro deles são os antigos. Para repetir um deles, use o commit em que funcionava:

```bash
git worktree add ../rejogada-historico 326fb91
```

| Arquivo | O que media | Substituído por |
|---|---|---|
| `benchmark.py` | Carga direta na API, sem navegador: clientes, compras, substream | `infrastructure/benchmarks/comparativo.py` |
| `benchmark-optimized.sh`, `benchmark-payment.sh` | Perfil otimizado e espera do Pix | `infrastructure/benchmarks/benchmark.sh` |
| `benchmark-r2.sh`, `benchmark-r2-completo.sh`, `cache_cloud_drill.py` | R2 real e cache de 24 h com relógio virtual | `benchmark.sh cenario r2` e `backend/r2_probe.py` |
| `medir-aceleracao.py` | Decodificação e filtros na GPU (descartados: a CPU foi mais rápida) | `infrastructure/benchmarks/capacidade.py` |
| `requisicoes.py`, `idades.py` | Requisições do editor; gravações de 23 a 47 h | `infrastructure/playwright/alcas.py` e `antigas.py` |
| `relatorio-condensado.py`, `analisar-carga.py` | Relatórios das baterias de 31/12/2026 | `infrastructure/benchmarks/relatorio.py` |
| `simulate_cameras.sh`, `clean_benchmark_media.py` | Câmeras sintéticas avulsas e limpeza dos testes do `benchmark.py` | As medições atuais criam e apagam os próprios dados |
