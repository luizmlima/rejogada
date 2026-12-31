# Benchmark físico rápido de 31/12/2026

`cf07a7f` contra `12f6a5e` no servidor da arena (i5-1145G7, VAAPI), com quatro câmeras, vídeo e pagamentos sintéticos, duas rodadas. Relatórios originais nesta pasta, sem alteração. Nada aqui usa o R2 real: no comparativo ele estava desligado e em [6-idades.md](6-idades.md) era simulado na própria máquina.

## Resultado

| Item | Referência → atual | Situação |
|---|---|---|
| Exportação p95 | 7,9 → 7,7 · 7,7 → 7,4 · 9,6 → 9,0 · 9,6 → 8,0 s | melhor nos quatro cenários |
| Abertura do player, p50 | pior caso +4,4% | dentro da meta |
| CPU média | pior caso +4,1 pontos (1 pessoa, cache frio) | dentro da meta, perto do limite |
| Memória da máquina | +19 a +55 MiB | semelhante |
| Cobertura das gravações | 100% em todas | aprovado |
| Miniaturas | 12,5 kB cada, nenhuma repetida | aprovado |
| Tráfego, 4 pessoas, cache frio | 32,86 → 38,73 MB | fora; explicado abaixo |
| Blocos repetidos | 0 → 2 por rodada | defeito corrigido |
| Mínimo de câmeras | 0 nas duas versões | erro de medição corrigido |
| Teste funcional das alças | falhou | erro do teste corrigido |

## Por que o tráfego subiu com quatro pessoas

Os 5,68 MB a mais de vídeo são quatro vezes a mesma diferença, uma por pessoa. A ponta final do recorte caía 7 s dentro de um bloco ainda não carregado:

- na referência, só o play pedia vídeo, e pedia um fragmento de 7 s (0,43 MB), codificado só para aquele recorte;
- na versão atual, ao soltar a alça entra o bloco inteiro de 30 s (1,86 MB), o mesmo que os outros visitantes e a preparação antecipada usam.

4 × (1,86 − 0,43) = 5,7 MB. É custo da funcionalidade, não vídeo repetido. Restam 0,15 MB de miniaturas e 0,04 MB do site.

## Pedidos repetidos

O roteiro espera no máximo 60 s antes de pausar. Com quatro pessoas e nada preparado, a pausa caía com um bloco ainda a caminho, e o player o cancelava:

- na referência, os quatro estavam na fila do servidor: quatro pedidos cancelados, nenhum vídeo perdido;
- na atual, dois estavam na fila e dois **já sendo baixados**. A alça precisou do mesmo bloco em seguida e ele foi pedido e baixado de novo.

A regra de cancelar ao pausar já existia em `12f6a5e`; a alça só tornou o prejuízo visível. O que já tinha chegado foi desperdiçado e **não aparece nos totais** de nenhuma versão, porque o navegador não informa o tamanho de um download cancelado. O servidor não codificou nada duas vezes.

**Correção:** ao pausar, um bloco já pronto e em transferência termina de chegar, e a alça ou o play o aproveita. O que ainda está na fila continua sendo cancelado, e nada novo é pedido em pausa. Trocar de ponto, quadra ou sair da página cancela como antes. Custo: quem pausa e vai embora sem sair da página recebe o resto de um bloco, no máximo 1,9 MB. O cenário `pausa` de `alcas.py` falha em `cf07a7f` e passa com a correção.

Descartados pelos dados e pelo código: corrida entre pedidos (há um por vez), geração duplicada no servidor e repetição de um segmento já recebido.

## Regressão encontrada fora do benchmark

Ao repetir `homologar.py`, que não fazia parte da rodada rápida, apareceu uma regressão de `cf07a7f`: ajustando a alça pelo teclado, cada toque contava como soltar e pedia blocos por onde ela só passava. Agora o vídeo entra quando os toques param por 0,3 s, e tocar em reproduzir ou saltar nesse intervalo dispensa o pedido. O arraste com o dedo não era afetado. `homologar.py` passou a fazer parte da etapa A.

## Câmeras em zero

O gravador só declara uma câmera "gravando" quando fecha o primeiro arquivo, aos 60 s. O teste esperava 30 s e começava a medir. Os cerca de 31 s de zeros, em todas as versões e só no primeiro cenário de cada rodada, são essa diferença; não houve interrupção. Agora a medição só começa com as quatro gravando, e o teste falha se isso não ocorrer em 120 s. Nenhuma leitura é descartada, e o relatório mostra quantas houve de cada estado. A leitura do estado também é refeita uma vez se o arquivo for trocado durante ela.

## Falha do Playwright

`Route is already handled!` vinha do teste. Ele segurava o pedido por 1,5 s com um temporizador e, antes disso, removia o interceptador, o que já libera o pedido; o temporizador tentava liberá-lo outra vez. Reproduzido nas versões 1.57 e 1.66. Agora o pedido fica retido até o teste mandar, e o teste **exige** o que antes tolerava: que a página cancele o pedido obsoleto e não cancele o necessário.

## GPU, CPU e temperatura

- **"GPU ocupada" de 100% não é saturação.** O número mede o tempo fora do repouso. O motor de vídeo ficou em 26% a 29% em média, com pico de 52%.
- **A CPU é o recurso mais disputado:** 74% em média e picos de 95% com quatro pessoas, porque decodificação e filtros rodam nela.
- **A espera em cache frio é fila.** Uma prévia sozinha leva cerca de 3,6 s para ficar pronta, mais 5 s de transferência a 3 Mbps. Com quatro trechos diferentes, a última pessoa espera cerca de 25 s, porque o servidor gera uma prévia por vez.
- **Calor:** até 89 °C. Houve 620 registros de redução de velocidade na referência com cache frio, 40 com cache quente e nenhum na versão atual. O contador soma os oito núcleos; os próximos testes medem o tempo.

## Aceleração por operação

Em todas as linhas com GPU, ela faz **somente a codificação H.264**. A CPU decodifica, redimensiona e aplica a marca-d'água, e cada quadro é enviado à GPU uma única vez, sem voltar.

| Operação | Decodificação | Filtros | Codificação |
|---|---|---|---|
| Prévia pedida, antecipada ou que cruza dois arquivos | CPU | CPU: corte, 854×480, marca | GPU |
| Recorte individual, alta qualidade | CPU | CPU: corte, marca | GPU |
| Recorte individual, redes sociais | CPU | CPU: corte, 720p, marca | GPU |
| Vídeo compilado | CPU | CPU, por trecho | GPU; a junção é cópia |
| Hora completa | CPU | CPU, minuto a minuto | GPU; a junção é cópia |
| Exportação antecipada | igual à compra, com prioridade baixa | igual | GPU |
| Miniaturas | CPU, só quadros-chave | CPU | CPU (WebP), por projeto |
| Gravação das câmeras | nenhuma | nenhum | nenhuma: cópia direta |

A cópia direta da hora completa existe no código, mas não vale para compras: a marca-d'água exige codificar.

**No benchmark, tudo que é elegível foi codificado na GPU:** o modo era `vaapi` e não houve nenhum aviso de falha, que é registrado antes de cada repetição por CPU.

**Quando a CPU assume:** no modo `vaapi`, se o FFmpeg falhar na GPU, a operação é refeita e o registro mostra `VAAPI export failed`. No modo `vaapi-strict`, a operação falha em vez de ser refeita. O painel conta hardware, processador e falhas desde o início da API.

**O caso silencioso:** se `ARENA_VIDEO_ENCODER` faltar, o padrão é CPU. Não é falha, então não há aviso nem alerta no painel, só a contagem "no processador". `verificar-configuracao.py` mostra isso.

**Possíveis ganhos, ainda sem medida e por isso não alterados:** um trecho no fim de um arquivo de um minuto decodifica também o começo, que é descartado; e a decodificação poderia usar a GPU, ao custo de trazer cada quadro de volta à memória. `medir-aceleracao.py`, na etapa A, mede os dois.

## O que os próximos testes passam a medir

- **Origem do tráfego:** vídeo pedido ao conferir a ponta (funcionalidade), pelas demais ações, segundos distintos recebidos (trabalho), baixado de novo e cancelado pela metade (desperdício), inclusive os bytes que antes não apareciam.
- **Cenário equivalente** (`--scenario equivalente`): em todas as versões a pessoa vê as duas pontas do recorte; em `12f6a5e`, indo até lá pela barra. As metas são as mesmas e o cenário original continua igual.
- **Fila e processamento separados:** tempo do pedido até o bloco pronto, tempo só de codificação e o codificador realmente usado em cada operação.
- **Máquina:** motores de vídeo e de render, frequências, tempo reduzido por calor, limitação da GPU e quantidade de FFmpeg ao mesmo tempo.
