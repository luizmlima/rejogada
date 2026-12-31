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

**Coluna de 50 Mbps aprovada para homologação em 31/12/2026:** 28 para vídeos, 8 para o R2 e 14 livres para túnel, retransmissões, página, Pix e painel. `ARENA_MEDIA_TOTAL_MBPS` soma prévias e compras em um só teto.

| Variável | Link de 30 | Link de 50 | Link de 100 |
|---|---:|---:|---:|
| `ARENA_MEDIA_TOTAL_MBPS` | 14 | 28 | 64 |
| `ARENA_MEDIA_BORROW_R2` | 1 | 1 | 1 |
| `ARENA_MEDIA_PREVIEW_MBPS` | 22 | 36 | 72 |
| `ARENA_MEDIA_DOWNLOAD_MBPS` | 22 | 36 | 72 |
| `ARENA_MEDIA_PREVIEW_STREAM_MBPS` | 3 | 3 | 3 |
| `ARENA_MEDIA_DOWNLOAD_STREAM_MBPS` | 7 | 10 | 10 |
| `ARENA_R2_UPLOAD_MBPS` | 8 | 8 | 8 |
| Soma máxima controlada | 22 | 36 | 72 |

Cálculo, não medição: uma prévia tem cerca de 0,5 Mbps, então 28 Mbps sustentam em teoria mais de 40 pessoas assistindo. O que limita antes são as 8 vagas: um bloco de 1,9 MB ocupa uma vaga por cerca de 5 s.

## Uso da banda ociosa

- **Entre prévias e compras:** sem compras, as prévias usam o teto inteiro, e vice-versa. Por isso os dois limites próprios ficam iguais à soma. Com os dois juntos, a divisão é por transferência.
- **Do R2 para os vídeos:** com `ARENA_MEDIA_BORROW_R2=1`, os vídeos usam também o que os envios ao R2 não estão usando: 3 Mbps sem envio de prévia e 5 sem envio de compra. Quando um envio começa, a parte dele volta já no próximo pedaço de vídeo. No link de 50, os vídeos vão de 28 a 36.
- **Dos vídeos para o R2: avaliado e não feito.** O R2 já tem banda acima do que o uso projetado pede, e acelerá-lo pressionaria o momento de maior movimento.
- **A margem de 14 Mbps nunca é emprestada.** A soma controlada não passa de 36.

O teto é aplicado ao conteúdo dos vídeos. Os cabeçalhos do túnel e retransmissões saem da margem.

## Limitações

- O teto não dá prioridade a compras sobre prévias; divide por ordem de chegada. Uma reserva para compras seria mudança estrutural.
- **Não há limite por pessoa, só por transferência.** O navegador pede um bloco de prévia de cada vez, mas quem abrir vários fluxos de propósito pode monopolizar: na API real, com clientes sintéticos, uma pessoa com 7 fluxos ocupou 7 das 8 vagas e recebeu 17 Mbps; das outras três, duas não receberam nada em 12 s. Os pagamentos e a página não são afetados. Um limite por pessoa é mudança funcional e aguarda decisão; o cuidado é que várias pessoas no Wi-Fi da arena aparecem com o mesmo endereço.
- Medido do mesmo modo, os tetos foram respeitados: 35,4 Mbps com o R2 parado e 27,7 com ele enviando.
- O servidor não detecta congestionamento do link. O editor reduz a busca antecipada quando o bloco demora a carregar, a fila cresce ou o celular pede economia de dados.

## Como medir e aplicar

Meça o upload no servidor, por cabo, três vezes em horário de movimento, com a ferramenta de preferência do operador. Use o **menor** valor.

1. Escolha a coluna do link medido, ou a imediatamente inferior.
2. Edite `/etc/arena-replay/pilot.env`.
3. Reinicie só a API, sem pedido em andamento.
4. Comece sem `ARENA_MEDIA_BORROW_R2`. Acrescente-o depois que o passo 5 der certo.
5. Durante uma compra e com algumas pessoas assistindo, abra a página e o painel: devem responder normalmente.

Para desfazer, apague `ARENA_MEDIA_TOTAL_MBPS` e `ARENA_MEDIA_BORROW_R2`, volte os valores anteriores e reinicie a API.
