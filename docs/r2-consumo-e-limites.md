# R2: consumo esperado, limites e proteção contra cobrança

Revisão de 02/01/2027, feita sobre o código, sem acesso ao servidor nem à Cloudflare e sem medição nova. Ativação e credenciais: [r2-piloto.md](r2-piloto.md).

## Resumo

- Com até **20 clientes por dia**, o uso fica folgado dentro da franquia: cerca de 16% a 18% da Classe A e menos de 1% da Classe B.
- O consumo **quase não depende do público**. Armazenamento e envios vêm de manter 24 horas das quatro quadras no R2, haja visitante ou não.
- O código limita **armazenamento**. Não limita operações nem garante custo zero, e a Cloudflare não oferece limite de gasto que bloqueie o R2: só avisos.
- Nenhuma mudança de código é necessária para começar. Recomendação: teto de **8 GB para prévias e 1 GB para compras**, e prévia de **400 kbps**, se aprovada na tela do celular com câmera real.

## Volume considerado

**Cliente** compra; **visitante** só assiste. O limite de 20 clientes por dia, nas quatro quadras somadas, foi informado pelo responsável. O restante são **suposições**, para trocar por números reais depois do primeiro mês.

| Por dia | Esperado | Folgado |
|---|---:|---:|
| Clientes | 20 | 20 |
| Visitantes que não compram | 40 | 100 |
| Blocos de 30 s vistos por cliente / visitante | 12 / 6 | 40 / 12 |
| Blocos com mais de 24 h | 10% | 30% |
| Compras por cliente | 1, de 60 s | 2, de 120 s |
| Downloads por compra | 1,5 | 3 |

O vídeo comprado foi calculado a 15,3 MB por 30 s, o maior valor [medido com QP 28](benchmarks/qualidade-2027-01-02/README.md), em vídeo sintético.

| Por mês de 30 dias | Esperado | Folgado | Referência |
|---|---:|---:|---|
| Compras | 600 | 1.200 | — |
| **Classe A**, total | **157 mil** | **182 mil** | franquia de 1 milhão |
| … envio dos blocos recentes | 109 mil | 109 mil | independe do público |
| … listagens do inventário | 43 mil | 43 mil | independe do público |
| … blocos antigos e compras | 5 mil | 30 mil | |
| **Classe B** (leituras) | **15 mil** | **64 mil** | franquia de 10 milhões |
| Compras guardadas ao mesmo tempo, se todas caírem nas mesmas 2 h | 0,6 GB | 2,4 GB: o que passar de 1 GB sai pelo servidor | teto de 1 GB |
| Vídeo baixado do R2, com prévias de 400 kbps | 49 GB | 310 GB | saída sem cobrança |
| E-mails, se 10% recuperarem a compra / todos, duas vezes | 60 | 1.200 | Resend: 3.000 por mês e 100 por dia; o código para em 2.700 e 90 |
| Exportação de compras, na GPU | cerca de 2 min por dia | cerca de 6 min por dia | estimado por 2,1 s a cada 30 s |

- Mesmo que 120 pessoas assistissem a uma hora inteira todos os dias, seriam 432 mil leituras por mês, 4% da franquia.
- **Banda:** na hora do jogo, o envio das prévias usa 2 Mbps a 500 kbps, ou 1,6 a 400. As compras somam de 18 a 73 GB por mês. Visitantes quase não mudam isso: só blocos antigos são enviados por causa deles.
- **Processamento:** quatro quadras fecham 8 blocos por minuto, e o servidor preparou cerca de 12 na [medição](preparo-antecipado.md). Esse é o trabalho principal, também fixo.
- **Simultaneidade:** 120 pessoas concentradas em duas horas, ficando 6 minutos cada, são cerca de 6 ao mesmo tempo. Os limites de requisição atuais bastam.

Não é preciso criar contabilização de requisições. O painel já soma envios, listagens e respostas pelo R2, e os avisos da Cloudflare cobrem o resto.

## Armazenamento por taxa de prévia

Calculado com a agenda atual e 24 horas quentes. Só o bloco de 500 kbps foi medido (1,88 MB); os outros são proporcionais.

| Taxa | Bloco de 30 s | Ocupação nos dias de 7 h | Ocupação com 9 h (maior pico) | **Mensal faturável** | Envio por mês |
|---|---:|---:|---:|---:|---:|
| 500 kbps (atual) | 1,88 MB | 6,3 GB | 8,1 GB | **7,1 GB** | 205 GB |
| **400 kbps** | 1,50 MB | 5,1 GB | 6,5 GB | **5,7 GB** | 164 GB |
| 350 kbps | 1,32 MB | 4,4 GB | 5,7 GB | **5,0 GB** | 143 GB |
| 300 kbps | 1,13 MB | 3,8 GB | 4,9 GB | **4,3 GB** | 123 GB |

- **Ocupação instantânea:** o que está no R2 agora. Como cada bloco sai ao completar 24 horas e outro entra, fica quase constante: o equivalente a 7 horas de jogo depois de um dia útil e a 9 horas depois de um dia de fim de semana.
- **Pico diário:** o maior valor do dia. De terça a sexta corresponde a 7 horas; no sábado, no domingo **e na segunda**, que começa ainda com o domingo inteiro, a 9 horas.
- **Mensal faturável:** a média dos picos diários em 30 dias, que é a conta da Cloudflare. Some as compras: até 0,6 GB no cenário esperado e 1 GB no máximo.

A taxa não muda o número de operações, só tamanho e banda.

| Com compras no teto de 1 GB | 500 kbps | 400 kbps |
|---|---:|---:|
| Maior ocupação possível com 9 h de jogo | 9,1 GB | 7,5 GB |
| Faturável | até 8,1 GB | até 6,7 GB |
| Horas de jogo em 24 h que cabem em 8 GB de prévias | 8,9 | 11,1 |

Ou seja: com 500 kbps e teto de 8 GB, faltaria cerca de 0,1 GB no fim de semana. Com 400 kbps, sobra 1,5 GB, inclusive se a arena abrir mais cedo.

## Recomendação

| Parâmetro | Hoje | Recomendado | Como |
|---|---|---|---|
| Teto de prévias no R2 | 9 GB | **8 GB** (`ARENA_R2_PREVIEW_BYTES=8000000000`) | configuração |
| Teto de compras no R2 | 1 GB | 1 GB; já é o máximo aceito | — |
| Taxa da prévia | 500 kbps | **400 kbps** (`ARENA_PREVIEW_BITRATE_KBPS=400`), depois da [aprovação visual](homologacao.md#qualidade-e-tamanho) | configuração |
| Resolução e FPS | 854 × 480, 30 FPS | manter | fixos no código |
| Janela quente, catálogo, originais, compra | 24 h, 48 h, 7 dias, 2 h | manter | fixos no código |
| Compressão da compra | QP 28; na CPU, CRF 26 | manter | `ARENA_VAAPI_QP`; o valor da CPU acompanha |

- O teto total é a soma dos dois: **8 + 1 = 9 GB**. Não existe variável única, e cada parte não usa o espaço da outra. O código recusa valores acima de 9 GB e 1 GB.
- O teto de 8 GB pode entrar já na configuração do R2, mesmo com 500 kbps: o pouco que não couber sai pelo servidor.
- **350 kbps** só se for aprovado e houver motivo, como abrir mais horas. **300 kbps** não é recomendado: economiza pouco além disso e arrisca a bola e a rede em jogos noturnos.
- A taxa muda em `local.env` ([como](configuracao.md#banda-de-envio)), fora do horário de jogos. As prévias das 48 horas são preparadas de novo uma vez, e as antigas ocupam o R2 até completarem 24 horas.
- **Nada foi alterado no servidor.**

## O que o teto contabiliza

| Item | Conta? | Detalhe |
|---|---|---|
| Prévias da janela quente | sim | |
| Prévias de 24 a 48 h, sob demanda | sim | mesmo teto; 15 minutos cada, no máximo cerca de 340 MB |
| Vídeos comprados e preparados antes do pagamento | sim | teto próprio, de 1 GB |
| Vencidos ainda não apagados | sim | contam até a exclusão ser confirmada |
| Envios em andamento, inclusive simultâneos | sim | o tamanho inteiro é **reservado antes** do envio |
| **Partes de um envio interrompido** | **não** | não aparecem na listagem. Só arquivos acima de 16 MB, ou seja, compras |
| **Objetos fora de `previews/` e `orders/`, de outros buckets ou de outros produtos** | **não** | dividem a mesma franquia da conta |
| Metadados | não | poucos milhares de objetos: irrelevante |

**Concorrência:** não encontrei como dois envios ultrapassarem o teto. A conferência e a reserva ocorrem sob a mesma trava, há uma via por tipo e as cotas são separadas. Vale para **um** processo da API e um único servidor gravando no bucket. Depois de erro ou reinício, o inventário é relido antes de aceitar envios; sem ele, nada é enviado.

**Limpeza:** apaga vencidos a cada 30 segundos, não a cada envio. Duas consequências, ambas seguras para o custo, porque o vencido continua contando:

- durante o envio de uma compra grande, a limpeza espera o envio acabar. Um arquivo de 1 GB leva cerca de 27 minutos a 5 Mbps;
- com o servidor desligado, nada é apagado. Aí só a regra de segurança do bucket resolve.

## Quando o espaço acaba

| Prioridade do responsável | Situação |
|---|---|
| 1. Entregar as compras | **Atendida.** Prévias não tomam o espaço delas, e compra não depende do R2: sem vaga, sai pelo servidor. A limpeza não apaga compra paga no prazo |
| 2. Respeitar o teto | **Atendida** para o que o teto contabiliza |
| 3. Preservar prévias recentes e usadas | **Não atendida no R2.** Com o teto cheio, os blocos **novos** deixam de ser enviados e os antigos ficam até vencer |
| 4. Remover primeiro as antigas | **Não atendida no R2.** Não há remoção antecipada; só o cache do disco local faz isso |

Portanto, **a janela quente não encolhe sozinha** sob pressão, e não há opção de configuração para isso. Reduzir a taxa da prévia é o único ajuste equivalente. O catálogo de 48 horas não é afetado em nenhum caso, porque qualquer bloco pode sair do servidor.

Com 400 kbps e 8 GB, essa situação não deve ocorrer na agenda atual.

Duas ressalvas sobre compras:

- os vídeos preparados **antes** do pagamento usam o mesmo 1 GB por até 15 minutos. Muitos Pix gerados e não pagos podem levar uma compra paga a sair pelo servidor. O código limita isso a 16 minutos de vídeo a cada 15 minutos; quem pagou é enviado primeiro;
- uma hora completa normalmente passa de 1 GB e sempre sai pelo servidor.

**Entrega pelo servidor:** até 10 Mbps por compra, dentro do teto de 28 a 36 Mbps. Com 20 clientes por dia, é suficiente como reserva, se a internet tiver os 50 Mbps de envio ainda não medidos. Ela passa pela Cloudflare, cujos termos permitem limitar contas que servem vídeo pela CDN sem um serviço próprio, como o R2. Como exceção é um uso pequeno; como regra, não é recomendável. Falta confirmar como isso se aplica ao túnel.

## O que poderia gerar consumo excessivo

| Situação | O que o código já faz | O que resta |
|---|---|---|
| Visitante abrindo muitos blocos | limite por minuto, blocos compartilhados e uma via de 3 Mbps | no pior caso, 24 horas por dia, cerca de 650 mil envios por mês a 400 kbps: ainda na franquia |
| Mesmo bloco enviado duas vezes | confere o inventário, junta pedidos iguais | bloco antigo pode ser reenviado a cada 15 minutos |
| Teto cheio | recusa sem consultar o R2 | nenhum custo extra |
| **Falha contínua do R2** | pausa de 15 s, sem repetição interna | o intervalo **não aumenta**. Cada tentativa relista o inventário: se durar o mês inteiro sem ninguém notar, a soma chega à ordem de 1 milhão de operações. O painel mostra o alerta |
| Compra grande interrompida várias vezes | pausa de 15 s | pode deixar partes que o teto não vê; regra do bucket abaixo |
| **Abuso de um endereço assinado** | o endereço vence em até 10 minutos | nesse prazo, o R2 aceita leituras repetidas **sem passar pelo servidor**, e o painel não as vê. Seriam precisas mais de 10 milhões no mês para cobrar |
| Servidor desligado com objetos no bucket | nada | regra do bucket |
| Bucket de homologação com arquivos | nada | esvaziar; divide a franquia |

## Imposto pelo código, estimativa ou aviso

| Tipo | O quê |
|---|---|
| **Imposto pelo código** | teto de bytes por tipo; via e velocidade de envio; validade dos endereços; preparo antes do pagamento; e-mails por dia e mês |
| **Só estimativa, no painel** | GB-mês, Classe A e Classe B (esta é um mínimo: conta endereços autorizados, não leituras) |
| **Só aviso, na Cloudflare** | alerta de orçamento e notificação de uso. **Nenhum interrompe o R2** |
| **Regra do bucket** | exclusão por idade e cancelamento de envios incompletos |

**O custo não é garantidamente zero.** O teto evita o excesso mais provável, o de armazenamento. Operações, partes incompletas, outros buckets e mudanças na franquia ficam fora do controle do código. Para este volume, o risco é baixo; os preços por excedente estão em [capacidade](capacidade-e-limites.md#r2).

## Configurar no R2

1. Bucket privado e exclusivo, classe Standard. Nenhum outro bucket com arquivos; esvaziar o de homologação.
2. Regras do bucket: apagar objetos de `rejogada-v1/` com **2 dias** e cancelar envios incompletos com **1 dia** (o padrão da Cloudflare são 7).
3. Em `/etc/arena-replay/r2.env`, `ARENA_R2_PREVIEW_BYTES=8000000000` e `ARENA_R2_ORDER_BYTES=1000000000`. O restante, como em [r2-piloto.md](r2-piloto.md).
4. Alerta de orçamento de US$ 1 na conta e notificações de uso do R2, para armazenamento e operações, em 50% e 80% da franquia, se o plano oferecer.
5. Conferir o uso todo dia na primeira semana ([rotina](preparacao-operacional.md#6-franquias-e-custos-do-r2)).

**Em emergência:** `ARENA_R2_ENABLED=0` e reiniciar a API. Os envios param e tudo passa a sair pelo servidor. Endereços já emitidos valem por até 10 minutos; revogar a credencial na Cloudflare deve invalidá-los antes disso. Os arquivos que ficarem no bucket saem pela regra de 2 dias.

## Proteções que faltam no código

**Nenhuma é obrigatória para abrir com este volume.** Cada uma só deve ser feita se o sinal aparecer, com aprovação e testes.

| Proteção | Sinal para fazer |
|---|---|
| Com o teto cheio, remover do R2 as prévias mais antigas antes de recusar as novas, sem tocar em compras, originais ou nas 48 h | ocupação de prévias acima de 90% do teto, ou mais horas de funcionamento |
| Aumentar aos poucos a pausa depois de falhas seguidas, até alguns minutos | falhas do R2 por mais de um dia |
| Limpeza independente do envio de compras | vencidos acumulando durante compras grandes |
| Compra paga tomar o lugar de vídeo preparado e ainda não pago | compra paga saindo pelo servidor por falta de espaço |
| Parar envios perto do limite mensal de operações | projeção acima de 70% da Classe A |

Fontes: [preços do R2](https://developers.cloudflare.com/r2/pricing/), [regras do bucket](https://developers.cloudflare.com/r2/buckets/object-lifecycles/), [limites de gasto](https://developers.cloudflare.com/billing/manage/spend-management/) e [alertas de orçamento](https://developers.cloudflare.com/billing/manage/budget-alerts/) da Cloudflare, e [preços do Resend](https://resend.com/pricing), consultados por pesquisa em 02/01/2027.
