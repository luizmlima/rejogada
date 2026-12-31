# Upload da arena: 30, 50 e 100 Mbps

**A velocidade real do link ainda não foi medida.** Os 50 Mbps são hipótese. O servidor usou em média 1,4 a 5,2 Mbps nos testes de 31/12, sem túnel e sem R2.

## O que ocupa o upload

| Origem | Limite atual | Vale em produção? |
|---|---|---|
| Prévias entregues pelo servidor | 3 Mbps por transferência, 24 no total, 8 vagas | sim |
| Compras entregues pelo servidor | 10 Mbps por transferência, 50 no total, 5 vagas | sim |
| Envio ao R2 | 8 no total: 3 para prévias e 5 para compras | sim |
| Página, API, Pix, painel | sem teto | sim |
| Vídeo baixado direto do R2 | não usa o upload da arena | — |

Os limites são por transferência, não por pessoa. A soma no pior caso é 82 Mbps: **acima de um link de 50**. Sem um teto único, a página e o Pix disputariam banda com os vídeos.

## Configuração proposta

Usa 80% do link. O resto cobre túnel, retransmissões, página, Pix e painel. `ARENA_MEDIA_TOTAL_MBPS` é novo e vem desligado: soma prévias e compras em um só teto.

| Variável | Link de 30 | Link de 50 | Link de 100 |
|---|---:|---:|---:|
| `ARENA_MEDIA_TOTAL_MBPS` | 14 | 28 | 64 |
| `ARENA_MEDIA_PREVIEW_MBPS` | 12 | 24 | 24 (atual) |
| `ARENA_MEDIA_DOWNLOAD_MBPS` | 14 | 28 | 50 (atual) |
| `ARENA_MEDIA_PREVIEW_STREAM_MBPS` | 3 | 3 | 3 |
| `ARENA_MEDIA_DOWNLOAD_STREAM_MBPS` | 7 | 10 | 10 |
| `ARENA_R2_UPLOAD_MBPS` | 8 | 8 | 8 |
| Soma máxima controlada | 22 | 36 | 72 |

Cálculo, não medição: uma prévia tem cerca de 0,5 Mbps, então 24 Mbps sustentam em teoria mais de 40 pessoas assistindo. O que limita antes são as 8 vagas: um bloco de 1,9 MB ocupa uma vaga por cerca de 5 s.

O que está ocioso é aproveitado: sem compras em andamento, as prévias usam até o próprio teto, e vice-versa. O envio ao R2 fica separado, porque é ele que tira tráfego futuro da arena.

## Limitações

- O teto não dá prioridade a compras sobre prévias; divide por ordem de chegada. Uma reserva para compras seria mudança estrutural.
- Não há limite por pessoa, só por transferência. O navegador pede um bloco de prévia de cada vez.
- O servidor não detecta congestionamento do link. O editor reduz a busca antecipada quando o bloco demora a carregar, a fila cresce ou o celular pede economia de dados.

## Como medir e aplicar

Meça o upload no servidor, por cabo, três vezes em horário de movimento, com a ferramenta de preferência do operador. Use o **menor** valor.

1. Escolha a coluna do link medido, ou a imediatamente inferior.
2. Edite `/etc/arena-replay/pilot.env`.
3. Reinicie só a API, sem pedido em andamento.
4. Durante uma compra e com algumas pessoas assistindo, abra a página e o painel: devem responder normalmente.

Para desfazer, apague `ARENA_MEDIA_TOTAL_MBPS`, volte os valores anteriores e reinicie a API.
