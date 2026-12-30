# Rejogada

[English](README.md) | Português (Brasil)

Replay esportivo para uma arena de beach tennis com quatro quadras. Clientes escolhem, cortam, compram e baixam jogadas pelo celular, sem criar conta. **Piloto privado; não liberado comercialmente.** O Pix de produção e o R2 foram integrados, e a primeira compra real de R$ 2,50 foi concluída em 29/12/2026 com gravação sintética. O estorno foi realizado pelo operador e reconhecido no banco local (`refund_state=confirmed`); novas cobranças permanecem bloqueadas.

## Regras vigentes

- Agenda em America/Fortaleza: segunda a sexta 17h–00h, sábado e domingo 15h–00h; 53 h semanais por quadra. Manutenção fora da gravação.
- Catálogo móvel de 48 horas; originais no HD por sete dias, respeitando pedidos não resolvidos.
- Editor virtual com a duração da gravação, abertura sem nada selecionado, recorte de 30 s iniciado pelo cliente, duas alças de corte e buffer sob demanda. R$ 5/min proporcional; 30 s = R$ 2,50; hora completa de relógio = R$ 50.
- Qualidade original recodificada ou social até 720p, mesmo preço, marca-d'água discreta. Prévias protegidas com marca visível.
- Pix Mercado Pago Orders, e-mail obrigatório pelo provedor (sem conta no site), exportação antecipada limitada e download somente após confirmação autenticada. Duas horas de disponibilidade após o pedido pago ficar pronto. Recuperação por link privado/código.
- R2 privado: cache quente de 24h, dia anterior sob demanda por 15 min, fallback local. Originais nunca enviados ao R2.

## Desenvolvimento

Python 3.12+, uv, Node.js compatível com o lockfile Vite, FFmpeg/FFprobe. O SDK boto3 da integração R2 é instalado pelo `uv sync`; o R2 permanece desativado por padrão. Não exporte segredos em testes.

```sh
uv sync --locked
uv run --locked python -m pytest -q
(cd frontend && npm ci && npm test && npm run build)
```

No Dell já configurado, use `.venv/bin/python -m pytest -q` e o ambiente existente. `uv sync` pode remover SDK opcional instalado fora do lockfile; consulte `docs/r2-piloto.md` antes de atualizar dependências no servidor. Não usar dados ou credenciais reais em testes.

## Documentação atual

- [Arquitetura](ARCHITECTURE.md)
- [Segurança e divulgação responsável](SECURITY.md) e [publicação do código](docs/publication.md)
- [Instruções para agentes de código](CLAUDE.md)
- [Estado e pendências](docs/project-status.md)
- [Checklist de liberação](docs/site-release.md)
- [Resultados da homologação](docs/homologacao-2026-12-29.md) e [evidências JSON/CSV selecionadas](docs/benchmarks/README.md)
- [Pix produção](docs/pix-producao.md), [R2](docs/r2-piloto.md), [filas](docs/otimizacao-fila-final.md)

Documentos anteriores são registros históricos. Para regras e estado atuais prevalecem README, ARCHITECTURE, CLAUDE, project-status e site-release. Segredos em `/etc/arena-replay`, fora do Git; banco e mídia em `storage/`, não versionar. Manter Cloudflare Access, painel administrativo privado e novas cobranças bloqueadas até decisão explícita de liberação.
