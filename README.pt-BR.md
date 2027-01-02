# Rejogada

[English](README.md) | Português (Brasil)

Replay esportivo para uma arena de beach tennis com quatro quadras. Clientes escolhem, cortam, compram e baixam jogadas pelo celular, sem criar conta. **Piloto privado; não liberado comercialmente.** O Pix de produção e o R2 foram integrados, e a primeira compra real de R$ 2,50 foi concluída em 29/12/2026 com gravação sintética. O estorno foi realizado pelo operador e reconhecido no banco local (`refund_state=confirmed`); novas cobranças permanecem bloqueadas.

## Regras vigentes

- Agenda em America/Fortaleza: segunda a sexta 17h–00h, sábado e domingo 15h–00h; 53 h semanais por quadra. Manutenção fora da gravação.
- Catálogo móvel de 48 horas; originais no HD por sete dias, respeitando pedidos não resolvidos.
- Editor virtual com a duração da gravação, abertura sem nada selecionado, recorte de 30 s iniciado pelo cliente, duas alças de corte e buffer sob demanda. R$ 5/min proporcional; 30 s = R$ 2,50; hora completa de relógio = R$ 50.
- Partida em andamento: aparece minuto a minuto e pode ser cortada e comprada até o último minuto gravado. Não é transmissão ao vivo.
- Qualidade original recodificada ou social até 720p, mesmo preço, marca-d'água discreta. Prévias protegidas com marca visível.
- Pix Mercado Pago Orders, e-mail obrigatório pelo provedor (sem conta no site), exportação antecipada limitada e download somente após confirmação autenticada. Duas horas de disponibilidade após o pedido pago ficar pronto. Recuperação em outro aparelho pelo e-mail do pagamento e código temporário.
- Aceite obrigatório dos Termos e da Política de Privacidade antes do pagamento. Os dois ainda são preliminares, e isso também bloqueia cobranças reais. Atendimento no próprio site.
- R2 privado: cache quente de 24h, dia anterior sob demanda por 15 min, fallback local. Originais nunca enviados ao R2.

## Desenvolvimento

Python 3.12+, uv, Node.js compatível com o lockfile Vite, FFmpeg/FFprobe. O SDK boto3 da integração R2 é instalado pelo `uv sync`; o R2 permanece desativado por padrão. Não exporte segredos em testes.

```sh
uv sync --locked
uv run --locked python -m pytest -q
(cd frontend && npm ci && npm test && npm run build)
```

Não use dados nem credenciais reais em testes. Para instalar ou atualizar o servidor: [docs/implantacao.md](docs/implantacao.md).

## Como funciona

```text
Câmeras -> gravador -> originais no disco (7 dias)
                          |
            blocos de 30 s prontos com antecedência
              (CPU decodifica e filtra, GPU codifica)
                          |
      FastAPI + SQLite + React            R2 privado
   página, Pix, vídeo com teto de banda   blocos das últimas 24 h e compras
                          \               /
                       celular do cliente
```

- **Um computador só**, com quatro quadras. A gravação tem prioridade sobre tudo; depois vêm a compra, o bloco que alguém espera e, por último, o preparo antecipado.
- **Blocos compartilhados.** Várias pessoas no mesmo trecho custam uma codificação. Mover as alças não gera vídeo.
- **Banda com teto único** de 28 Mbps (até 36 com o R2 parado), lugares divididos por visita e margem livre para página e Pix.
- **Pix com dinheiro tratado como dinheiro:** intenção gravada antes da cobrança, idempotência, confirmação só por consulta ao provedor, conciliação e estornos no painel.

Detalhes em [ARCHITECTURE.md](ARCHITECTURE.md).

## Desempenho

Medido em 31/12/2026 no servidor da arena (Intel i5-1145G7), com câmeras, compras e R2 **sintéticos**:

| | Antes das otimizações | Versão medida |
|---|---:|---:|
| 16 pessoas, metade dos trechos preparada: vídeo aberto em (mediana) | 20,4 s | 8,0 s |
| 16 pessoas, nada preparado: vídeo aberto em (mediana) | 21,4 s | 13,5 s |
| 16 pessoas e 8 compras por minuto: compra pronta em (p95) | 11,2 s | 12,7 s |
| Compras entregues nesse cenário | 80 de 80 | 80 de 80 |

Com nada preparado, a compra ficou mais lenta (p95 de 8,7 para 13,2 s). A causa foi corrigida depois, mas a correção ainda não foi medida no servidor. Resultados completos, inclusive negativos: [docs/desempenho.md](docs/desempenho.md).

## Documentação

[Índice](docs/README.md) · [Arquitetura](ARCHITECTURE.md) · [Instalar, atualizar e reverter](docs/implantacao.md) · [Configuração](docs/configuracao.md) · [Estado e pendências](docs/project-status.md) · [Segurança](SECURITY.md)

Segredos ficam em `/etc/arena-replay`, fora do Git; banco e mídia, em `storage/`, também fora. Manter Cloudflare Access, painel privado e novas cobranças bloqueadas até decisão explícita de liberação.

## Licença

Copyright © 2026–2027 Luiz Anselmo Medeiros Lima. Todos os direitos reservados.

Este repositório é público para portfólio e demonstração técnica; não é código aberto. Visualizar e fazer fork no GitHub seguem os termos da plataforma, mas não há autorização geral para usar, modificar, distribuir ou explorar comercialmente o código. Componentes de terceiros mantêm as próprias licenças. Veja [LICENSE](LICENSE).
