# Otimizações experimentais (31/12/2026)

Cada uma é um commit e uma opção. Sem a opção, o comportamento é o anterior. Ficam no arquivo de ambiente da API (`optimization.env` ou `pilot.env`) e valem após reiniciar só a API. Para desligar, remova a linha e reinicie.

| Opção | Efeito | Situação |
|---|---|---|
| `ARENA_PREVIEW_PAIR=1` | preparo antecipado gera dois blocos em uma leitura | experimental |
| `ARENA_PREVIEW_PRIORITY=1` | cliente e compra interrompem trabalho antecipado; bloco urgente passa à frente | experimental |
| `ARENA_PREVIEW_LANES=2` | segunda prévia simultânea, quando compensa | experimental |
| `ARENA_PREVIEW_BACKLOG=1` | preparo das 48 h em ociosidade | aprovada; ligada no perfil de exemplo |
| `ARENA_MEDIA_TOTAL_MBPS`, `ARENA_MEDIA_BORROW_R2=1` | teto de banda e uso da parte ociosa do R2 | para homologação; ver [banda-e-upload.md](banda-e-upload.md) |

Nenhuma está ativa no servidor da arena: nada foi instalado.

## Duas metades em uma leitura

- **Só no preparo antecipado.** O pedido de um cliente gera apenas o bloco pedido, como antes.
- Se um cliente quer um bloco do par em andamento, espera só se isso for mais rápido que recomeçar. Se quer outro, o par é interrompido.
- Um bloco é unido ao vizinho com quem divide o arquivo. Funciona também quando o bloco cruza dois arquivos, o caso comum em gravação real.
- O bloco recém-gravado não espera pelo vizinho: se ele ainda não existe, é gerado sozinho. Por isso, o ganho maior é no preparo das 48 h.
- Cada metade é um vídeo próprio no cache, com os mesmos filtros, marca-d'água e opções.

**Verificado:** todos os quadros são idênticos aos dos blocos gerados sozinhos, com arquivos sintéticos com quadros B, alinhados ou não. **Medido na nuvem, por CPU, uma amostra:**

| | Separados | Par | CPU |
|---|---:|---:|---:|
| Bloco no início do arquivo | 20,2 s de CPU | 17,1 s | −15% |
| Bloco cruzando arquivos | 25,0 s de CPU | 20,0 s | −20% |

No serviço completo, com o preparo das 48 h em ociosidade (nuvem, CPU, sem gravação, uma rodada de 40 s):

| | Um bloco | Par |
|---|---:|---:|
| Blocos por minuto | 12 | 15 |
| CPU por bloco | 10,3 s | 8,1 s |
| Visitante chegando no meio | 3,1 s | 3,2 s |
| Compra chegando no meio | 8,6 s | 9,7 s |

A diferença na compra é de uma amostra: inconclusiva. A etapa `preparo` repete a medida no servidor.

O par ocupa a vaga por 6 a 8 s, contra 3 a 5 s de um bloco. É essa a razão das regras acima. Unir um bloco ao vizinho com quem divide pouco do arquivo economizaria só 6%, por isso não é feito.

## Prioridade

Ordem: gravação (outro processo, com prioridade maior no sistema), compra paga, bloco que o cliente precisa agora, bloco que só enche a memória do player, trabalho antecipado.

- Uma exportação antecipada, ainda não paga, é interrompida só quando falta vaga, e no máximo uma vez. **Se o pagamento chegar, ela não é mais interrompida.**
- O bloco que só enche a memória conta como pedido 15 s depois. Não espera para sempre.
- Limitação: uma compra que chega com as duas vagas ocupadas por prévias de clientes espera uma delas terminar, cerca de 4 a 7 s. Nenhuma vaga fica reservada para prévias.

## Segunda prévia simultânea

Só abre se, ao mesmo tempo:

- não há compra em exportação;
- há vaga de vídeo livre (o limite continua em 2);
- a CPU está abaixo de 88 °C e há 1 GiB de memória livre;
- as duas juntas rendem mais que uma após a outra. Se cada uma passar a levar mais de 1,8 vez o tempo normal, fecha por 5 minutos e tenta de novo.

Dois lugares nunca geram o mesmo bloco. O estado aparece em `storage/.media-delivery.json`, campo `preview_lanes`.

No cenário extremo sempre há compra em andamento, então esta opção quase não atua. O ganho esperado é no cenário comercial.

## Cenários de teste

- **Comercial:** 16 pessoas escolhendo e cerca de 30 compras por hora. É uma hipótese de noite cheia, não um dado da arena. Ajuste quando houver vendas reais.
- **Extremo:** as mesmas 16 pessoas e 4 compradores sem pausa, cerca de 9 compras por minuto.

Roteiro em [homologacao-fisica.md](homologacao-fisica.md#32-testes-curtos-por-grupo-de-otimização).
