# Capacidade, limites e R2

Levantamento feito no código, atualizado em 01/01/2027. Os números de tempo dependem da máquina; os de contagem, não.

## Limites existentes

| Limite | Valor | Vale para | Ao atingir |
|---|---|---|---|
| Requisições por minuto, por endereço / total | 240 / 1.200 | toda a API, exceto miniaturas | 429, `Retry-After: 60` |
| Pedidos de bloco por minuto | 90 / 180 pelo túnel; 24 / 48 sem `ARENA_TRUST_CLOUDFLARE=1` | `POST …/preview` | 429 |
| Lista de gravações e preço, por minuto | 60 / 240 | catálogo e cotação | 429 |
| Pedido, pagamento e recuperação, por minuto | 30 / 120 | compra | 429 |
| Miniaturas por minuto | 480 / 960 pelo túnel; 120 / 480 sem ele | miniaturas, contadas à parte | 429, sem nova tentativa automática |
| Requisições simultâneas na API | 32 | toda a API, exceto miniaturas | 503, `Retry-After: 5` |
| Pedidos de bloco simultâneos | 10 | dentro das 32 | 503 |
| Catálogo e preço simultâneos | 12 | dentro das 32 | 503 |
| Escritas / pedidos / consultas de pedido simultâneas | 12 / 8 / 8 | dentro das 32 | 503 |
| Miniaturas simultâneas | 8 | vagas próprias | 503 |
| Codificação de prévia | 2 por vez, ou 1 quando há compra em andamento ou calor, na ordem de chegada; espera até 60 s. Quem espera por um bloco que ficou pronto é atendido na hora | blocos ainda não preparados | 429, `Retry-After: 5` |
| Vídeo pesado ao mesmo tempo | 2 (`ARENA_VIDEO_CONCURRENCY`) | prévias e exportações | espera; a preparação antecipada desiste |
| Exportações em paralelo | 2 (`ARENA_EXPORT_WORKERS`) | compras | fila gravada no banco |
| Prévias pelo servidor | 3 Mbps por transferência, 8 transferências, 2 por pessoa | somente entrega local ([media-delivery.md](media-delivery.md)) | espera até 4 s, depois 503 |
| Compras pelo servidor | 10 Mbps por transferência, 5 transferências, 3 por pedido | somente entrega local | espera até 4 s, depois 503 |
| Banda das duas somadas | 28 Mbps; até 36 com o R2 parado | somente entrega local | fica mais lento |
| Envio ao R2 | 3 Mbps para prévias e 5 Mbps para compras | envio em segundo plano | espera |
| Pedidos sem pagamento | 60 por endereço, 300 no total | abuso do checkout | recusa de novo pedido |

Os limites de requisição ficam em memória e recomeçam a cada minuto. A gravação é outro processo, com prioridade maior no systemd, e não passa por nenhuma dessas filas.

No navegador, cada pessoa tem no máximo um bloco e uma tira de miniaturas em andamento. Só prévias são repetidas automaticamente, sempre depois do prazo pedido pelo servidor, com intervalos que crescem de 5 a 12 s, um sorteio de até 2 s e no máximo 2 minutos de espera somada. Pagamento nunca é repetido sozinho. Miniatura que falha descansa 30 s.

## Requisições por operação

Além da tabela, a página consulta a lista cerca de uma vez por minuto enquanto uma partida está sendo gravada ([partida-em-andamento.md](partida-em-andamento.md)).

Medido até o commit `61915a3`. Depois dele, a alça fora do trecho carregado só pede vídeo ao ser solta, e saltos seguidos em menos de 0,3 s pedem apenas o último ponto; a contagem não foi refeita.

Um visitante com celular emulado, servidor sem nada preparado (roteiro em `infrastructure/historico/requisicoes.py`). Entre parênteses, a referência `12f6a5e` quando difere.

| Operação | Pedidos leves e outros | Blocos de vídeo | Miniaturas |
|---|---:|---:|---:|
| Abrir o site e o editor | 3 | 1 | 1 (0) |
| Trocar de quadra e horário | 1 | 1 | 1 (0) |
| Saltar para um ponto distante | 0 | 1 | 2 (0) |
| Avançar 10 s no trecho carregado | 0 | 0 | 0 |
| Reproduzir 40 s seguidos | 0 | 3 | 0 |
| Pausar por 5 s | 0 | 0 | 0 |
| Saltar e começar um recorte | 0 | 1 | 2 (0) |
| Arrastar o início dentro do trecho carregado | 0 | 0 | 0 |
| Arrastar o fim dentro do trecho carregado | 0 | 0 | 0 |
| Arrastar o fim sem parar e soltar fora do trecho | 0 | 1 (0) | 0 |
| Trazer o início para perto do fim | 0 | 0 | 0 |
| Levar o recorte para outro ponto | 0 | 1 | 2 (0) |
| Arrastar o fim com três paradas fora do trecho | 0 | 1 (0) | 0 |
| Adicionar a jogada | 1 | 0 | 0 |
| Editar a jogada | 1 | 0 | 0 |
| Remover a jogada | 0 | 0 | 0 |
| Adicionar de novo | 1 | 0 | 0 |
| Comprar (pagamento simulado) até ficar pronto | 8 (9) | 0 | 0 |
| Baixar o vídeo | 1 | 0 | 0 |
| **Sessão inteira** | **16 (17)** | **10 (8)** | **8 (0)** |

A abertura do site baixa ainda 4 arquivos estáticos, guardados pelo navegador por um ano. A diferença em "Comprar" é só o número de consultas enquanto o vídeo era exportado.

"Blocos" são pares: um pedido leve, que lê o cache ou codifica, e uma transferência de cerca de 1,9 MB. Nenhum bloco foi pedido duas vezes. Enquanto espera o pagamento ou o arquivo, a página consulta o pedido a cada 5 s.

## Quantas pessoas cabem

A sessão medida leva cerca de 3 minutos e pede 10 blocos e 36 requisições sem contar miniaturas: por volta de 4 blocos e 12 requisições por minuto por pessoa.

| Pessoas ativas no mesmo Wi-Fi | Blocos/min (limite 90) | API/min (limite 240) | Catálogo e preço/min (limite 60) | Miniaturas/min (limite 480) |
|---:|---:|---:|---:|---:|
| 1 | 4 | 12 | 2 | 3 |
| 4 | 16 | 48 | 8 | 12 |
| 8 | 32 | 96 | 16 | 24 |
| 16 | 64 | 192 | 32 | 48 |

- **16 pessoas no mesmo Wi-Fi cabem**, com folga pequena no limite geral (192 de 240). O primeiro limite por endereço a apertar é esse, perto de 20 pessoas ativas no mesmo minuto; o de blocos aperta perto de 22.
- Isso só vale com `ARENA_TRUST_CLOUDFLARE=1`, que faz o servidor enxergar o endereço de cada visitante. Sem essa opção, todos contam como um só, com 24 blocos por minuto: seis pessoas já chegam perto do limite. O arquivo `30-cloudflare-tunnel.conf` precisa estar ativo na arena; confira antes de abrir.
- Quem salta de um ponto a outro sem parar pode pedir 15 a 20 blocos por minuto. Cinco pessoas assim no mesmo Wi-Fi atingem o limite de blocos, e o site espera e tenta de novo.
- Estes números são **cálculo** a partir da contagem por operação.

## Primeiros gargalos, em ordem

1. **Codificar blocos que ninguém preparou.** São no máximo dois por vez. Com a geração antecipada em dia, quase tudo já está pronto (até 97% nos testes do servidor físico); o risco é um grupo grande procurar trechos antigos ao mesmo tempo.
2. **Transferências locais de prévia.** São oito de cada vez, a 3 Mbps: um bloco de 1,9 MB leva cerca de 5 s. Pelo R2, esse limite não existe. Se o R2 cair, oito pessoas carregando ao mesmo tempo ocupam tudo e a nona espera uma vaga por até 4 s; sem vaga, tenta de novo em cerca de 5 s.
3. **Envio ao R2.** Na projeção abaixo, durante o jogo as prévias usam 2 a 3 dos 3 Mbps reservados. Acima disso, os blocos demoram mais a chegar ao R2 e são entregues pelo servidor.
4. **Exportações**, com uma ou duas de cada vez.

### Erros da versão de referência no ambiente de nuvem

Com 8 pessoas e nada preparado, a própria `12f6a5e` teve três respostas 503 e três esperas acima de 90 s. A máquina tinha 4 núcleos, sem GPU, e rodava também os oito navegadores: CPU média de 94%. As oito pessoas precisaram de 20 blocos novos, codificados um por vez. A fila passou de um minuto e as dez vagas se esgotaram. Havia um agravante: quando alguém saltava para outro ponto, o pedido abandonado continuava ocupando a vaga até terminar. É limitação de processamento dessa máquina, e não prova o que ocorre no servidor da arena com VAAPI.

### Sobrecarga: o que mudou

Causa das desistências com 16 pessoas em 16 trechos que ninguém preparou: a fila leva mais de um minuto (um bloco por vez), só cabem dez pedidos nela, e a página desistia depois de cinco tentativas, cerca de 25 s. O erro aparecia embora o servidor estivesse funcionando.

Sem aumentar vaga, processamento ou banda:

- **A página espera o tempo da fila**, por até 2 minutos, com intervalos crescentes e sorteados, e avisa: "Muita gente assistindo agora. Seu vídeo abre em instantes, sem precisar tocar."
- **Quem chegou antes é atendido antes.** A ordem não era garantida.
- **Quem saiu libera o lugar** e o servidor não processa vídeo para ele. Um bloco que já começou é concluído, porque serve ao próximo.
- **Pedido que perdeu a utilidade é cancelado pela página**: trocar de quadra, horário ou ponto, soltar a alça em outro lugar ou sair. Na fila, some; já em codificação, o arquivo é concluído e guardado, mas não é enviado ao R2 até alguém presente pedir.
- A preparação antecipada continua cedendo a vez a quem está esperando.

| 16 pessoas, 16 trechos de 36 h, nada preparado (nuvem) | Antes | Depois |
|---|---:|---:|
| Desistiram com erro | 2 | 0 |
| Blocos entregues | 14 | 16 |
| Primeiro bloco, p50 / p95 (s) | 37,1 / 57,7 | 74,6 / 119,5 |

Os dois tempos não são comparáveis: "antes" exclui quem desistiu, e a medição de "depois" dividiu a máquina com outro teste. A espera continua longa: a mudança evita o erro, não acelera o processamento. Quem resolve a demora é ter o bloco pronto, pela preparação antecipada ou pela GPU do servidor da arena.

## R2

Consulta à documentação oficial em 31/12/2026: o plano Standard inclui por mês **10 GB-mês, 1 milhão de operações Classe A e 10 milhões de Classe B**. A saída para a internet e a exclusão de objetos não são cobradas. Acima da franquia: US$ 0,015 por GB-mês, US$ 4,50 por milhão (A) e US$ 0,36 por milhão (B), com arredondamento para cima. Gravar o mesmo objeto mais de uma vez por segundo é recusado; o site grava cada um uma vez. [Preços](https://developers.cloudflare.com/r2/pricing/) · [Limites](https://developers.cloudflare.com/r2/platform/limits/)

- Classe A: cada envio e cada listagem do inventário (uma a cada cinco minutos por mil objetos).
- Classe B: cada bloco ou compra lida pelo celular.

### Projeção mensal

**O volume esperado é muito menor que o destas tabelas:** até 20 clientes por *dia*. A estimativa para ele, e a revisão do teto de armazenamento, estão em [r2-consumo-e-limites.md](r2-consumo-e-limites.md). O que segue, por *hora*, serve para saber onde o sistema encosta nos limites.

Contas em `infrastructure/scripts/projecao_r2.py`, com quatro quadras e a agenda atual (227 horas por mês). **As premissas de público são suposições**, não medições: no cenário realista, 12 blocos por pessoa, 10% de trechos com mais de 24 h, 20% compram 60 s; no conservador, 40 blocos, 30% antigos, 50% compram 120 s. O tamanho do bloco vem das medições (1,88 MB) e o da compra supõe câmera de 4 ou 6 Mbps.

#### Cenário realista

| Clientes por hora | 20 | 40 | 80 | 160 |
|---|---:|---:|---:|---:|
| sessões por mês | 4 543 | 9 086 | 18 171 | 36 343 |
| pedidos por mês | 909 | 1 817 | 3 634 | 7 269 |
| armazenamento quente, média dos picos (GB) | 7,09 | 7,09 | 7,09 | 7,09 |
| maior pico diário de prévias (GB) | 8,12 | 8,12 | 8,12 | 8,12 |
| pedidos pagos guardados por 2 h, desejado (GB) | 0,24 | 0,48 | 0,96 | 1,92 |
| GB-mês total | 7,33 | 7,57 | 8,05 | 8,09 |
| Classe A | 163 131 | 174 034 | 195 840 | 239 451 |
| Classe B | 55 877 | 111 754 | 223 509 | 447 017 |
| envio de prévias (Mbps, durante o jogo) | 2,11 | 2,21 | 2,41 | 2,81 |
| envio de pedidos (Mbps) | 0,27 | 0,53 | 1,07 | 2,13 |
| entregue direto pelo R2 (GB/mês) | 143 | 287 | 573 | 1 147 |
| miniaturas pelo servidor local (GB/mês) | 0,23 | 0,45 | 0,91 | 1,82 |
| miniaturas pelo servidor local (Mbps) | 0,00 | 0,00 | 0,01 | 0,02 |
| pessoas ao mesmo tempo, se cada uma ficar 6 min | 2,00 | 4,00 | 8,00 | 16,00 |

#### Cenário conservador

| Clientes por hora | 20 | 40 | 80 | 160 |
|---|---:|---:|---:|---:|
| sessões por mês | 4 543 | 9 086 | 18 171 | 36 343 |
| pedidos por mês | 2 271 | 4 543 | 9 086 | 18 171 |
| armazenamento quente, média dos picos (GB) | 7,54 | 7,54 | 7,54 | 7,54 |
| maior pico diário de prévias (GB) | 8,64 | 8,64 | 8,64 | 8,64 |
| pedidos pagos guardados por 2 h, desejado (GB) | 1,80 | 3,60 | 7,20 | 14,40 |
| GB-mês total | 8,54 | 8,54 | 8,54 | 8,54 |
| Classe A | 236 271 | 320 314 | 488 400 | 824 571 |
| Classe B | 188 529 | 377 057 | 754 114 | 1 508 229 |
| envio de prévias (Mbps, durante o jogo) | 3,20 | 4,27 | 6,40 | 10,67 |
| envio de pedidos (Mbps) | 2,00 | 4,00 | 8,00 | 16,00 |
| entregue direto pelo R2 (GB/mês) | 977 | 1 953 | 3 907 | 7 814 |
| miniaturas pelo servidor local (GB/mês) | 0,68 | 1,36 | 2,73 | 5,45 |
| miniaturas pelo servidor local (Mbps) | 0,01 | 0,01 | 0,03 | 0,05 |
| pessoas ao mesmo tempo, se cada uma ficar 6 min | 2,00 | 4,00 | 8,00 | 16,00 |

Clientes por hora não são pessoas ao mesmo tempo: 160 por hora, ficando 6 minutos cada, são cerca de 16 simultâneas.

O que isso mostra:

- **Armazenamento é o item mais perto do limite**, e quase não depende do público: vem de manter 24 h das quatro quadras. A média fica entre 7,1 e 7,5 GB e o maior dia chega a 8,1–8,6 GB, abaixo do teto de 9 GB configurado. Somado o teto de 1 GB das compras, o pior caso configurado encosta nos 10 GB da franquia.
- **Classe A** passa de 80% da franquia só no cenário conservador com 160 clientes por hora. **Classe B** fica abaixo de 16% em todos.
- Com muitas compras, o limite de 1 GB e a via de 5 Mbps não bastam para manter todas no R2 por 2 h. O excedente é entregue pelo servidor da arena, como já ocorre hoje. No cenário realista isso começa perto de 80 clientes por hora.
- As miniaturas **não usam o R2**. Pelo servidor local, somam menos de 6 GB por mês no pior caso, e menos de 0,1 Mbps.

| Quem entrega | O quê |
|---|---|
| R2, direto ao celular | blocos e compras já enviados |
| Servidor da arena | página, API, miniaturas, blocos ainda não enviados e qualquer falha do R2 |
| Cache do navegador | arquivos do site (um ano) e, na memória da visita, vídeo e miniaturas já baixados |

O painel já conta uploads, Classe A, respostas pelo R2 e bytes locais sem consultar o R2. As miniaturas não criam operação no R2; seus bytes entram no total de prévias entregues pelo servidor local.
