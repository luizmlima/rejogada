# Alças, miniaturas e gravações antigas: medições

Referência: commit `12f6a5e`. Vídeo, câmeras, pagamentos e R2 **sintéticos**.

> Tudo aqui foi medido em uma máquina de nuvem com 4 núcleos, sem GPU e dividida com os navegadores do teste. É validação preliminar de software, não homologação do servidor da arena. O julgamento final depende da execução no equipamento físico, descrita no fim.

## Decisão: as alças usam o próprio player

Três alternativas foram implementadas e medidas com 4 pessoas e cache vazio (31/12/2026). As duas que extraíam quadros foram removidas.

| | Referência | Quadros individuais | **Player (escolhida)** | Híbrida |
|---|---:|---:|---:|---:|
| Tráfego (MB) | 29,5 | 30,0 | 49,0 | 49,1 |
| CPU da API e do FFmpeg (s) | 364 | 393 | 543 | 554 |
| Exportação p95 (s) | 12,3 | 13,0 | 18,2 | 18,3 |
| Alça até a imagem exata, fora do trecho carregado e sem cache | não havia | 0,7 a 1,5 s | 11,9 a 18,9 s | 0,05 a 18,2 s |

Resultado negativo que precisa ficar registrado: **a alternativa escolhida é a mais lenta e a mais pesada quando a alça sai do trecho carregado e o bloco ainda não existe.** Ela foi escolhida por decisão de projeto, por não criar endpoint, processo de vídeo nem reprodutor adicionais. O custo aparece só ao soltar a alça fora dos 30 s carregados: um bloco de cerca de 1,9 MB, que fica pronto para a reprodução seguinte. Com o bloco já preparado, a espera é a transferência: cerca de 5,9 s a 3 Mbps e 1,45 s com entrega simulada a 12 Mbps. Durante a espera, a miniatura mostra a imagem aproximada.

## Frequência das atualizações

- **100 ms entre buscas dentro do trecho carregado.** Com 50, 100 e 200 ms o vídeo mostrou 26, 17 e 11 quadros durante os mesmos arrastes, sem travar a interface em nenhum caso.
- **300 ms de descanso antes de pedir um bloco (até `61915a3`).** Substituído por decisão do responsável: agora o bloco só é pedido ao soltar a alça. Com 150, 300 e 500 ms, em celular simulado (CPU 4 vezes mais lenta), foram pedidos os mesmos blocos: 5 com cache vazio e 6 com cache cheio no uso intenso, 8,3 MB. O tempo até a imagem também não mudou fora da variação normal. Ficaram 300 ms, por não haver ganho em mudar. Uma rodada.

## Versão final contra `12f6a5e`

Uma pessoa editando, quatro câmeras sintéticas gravando, compras simuladas ao mesmo tempo, duas rodadas. Relatório completo em [nuvem-1-pessoa.md](nuvem-1-pessoa.md).

| Meta | Limite | Pior resultado | Situação |
|---|---:|---:|---|
| Tráfego do fluxo homologado, com miniaturas | +2% | +0,4% | Atingida |
| Abertura do player (p50) | +5% | +3,3% | Atingida |
| Requisições duplicadas evitáveis | 0 | 0 | Atingida |
| Gravação sem interrupção | 100% | 100% | Atingida |
| Erros funcionais | 0 | 0 | Atingida |
| **Exportação (p95)** | +5% | **+7,5%** (10,7 → 11,5 s) | **Não atingida** |
| **CPU média** | +5 p.p. | **+8,1 p.p.** (73,5 → 81,7%) | **Não atingida** |

As duas metas perdidas têm a mesma origem: arrastar a alça para fora do trecho carregado agora traz vídeo, o que não acontecia. O roteiro exagera esse uso de propósito, e nele foram 8,33 MB contra 4,89 MB. Nesta máquina cada bloco é codificado pela CPU; na arena, pela GPU. Por isso o resultado não decide nada sobre o servidor, mas também **não é aprovação**. Se a exportação ou a CPU passarem do limite no equipamento físico, a mudança precisa ser revista.

O item "Câmeras gravando: 0" daquele relatório é falso alarme do script, que começava a medir antes de as câmeras conectarem. Foi corrigido depois; a cobertura das gravações foi de 100%.

Não medidos com a versão final: 4, 8 e 16 pessoas no navegador, celular lento, sessão longa, entrega rápida e R2 real. As tentativas na nuvem com câmeras falharam por dois defeitos do próprio script, corrigidos: procurava a hora pelo fuso da máquina e esperava um vídeo que, no celular, só abre depois da escolha do horário. As versões experimentais, com 4 e 8 pessoas e cache vazio, tiveram 6 e 26 erros de espera com a alça pelo player, contra 0 e 3 da referência; é o cenário que mais precisa ser conferido na arena.

## Gravações de 6 a 47 horas

`idades.py`, R2 simulado com os limites de envio reais (3 Mbps para prévias, 5 Mbps para pedidos). Relatório completo em [idades.md](idades.md).

| Primeiro bloco, p50 (s) | 1 pessoa | 4, trechos diferentes | 8, trechos diferentes | 16, trechos diferentes |
|---|---:|---:|---:|---:|
| Nada preparado, 25 h | 10,1 | 18,1 | 28,7 | 39,5 |
| Nada preparado, 36 h | 9,9 | 17,3 | 26,9 | 37,1 |
| Nada preparado, 47 h | 10,3 | 17,7 | 25,7 | 42,1 |
| Já preparado, 25 a 47 h | 0,0 a 6,8 | 0,1 | 0,2 | 0,3 a 5,5 |

- A idade não muda o custo. O que pesa é o bloco já existir ou não.
- **Várias pessoas no mesmo trecho custam uma geração e um envio**, com 4, 8 ou 16 pessoas. Nenhum objeto foi enviado duas vezes ao R2.
- Miniaturas: 0,5 s para gerar uma tira, reutilizada por todos. Com 16 pessoas, até uma recebeu 503 na miniatura em algumas rodadas; o editor funciona sem ela.
- Exportação de 30 s: 9,7 s sozinha e de 11,1 a 15,4 s com 16 pessoas pedindo trechos novos.
- **Resultado negativo:** com 16 trechos novos ao mesmo tempo, de 2 a 4 pessoas desistiram com erro 503 em cada idade. Corrigido depois desta medição, ver [capacidade-e-limites.md](../../capacidade-e-limites.md#sobrecarga-o-que-mudou).

## Repetir no servidor da arena

Roteiro completo, com testes, verificação e recuperação dos serviços: [homologacao-fisica.md](../../historico/homologacao-fisica.md).

Leia antes: o teste usa um clone separado e dados temporários próprios. Não lê credenciais, banco nem gravações da instalação. Para medir sem interferência, ele precisa dos serviços `arena-*` parados, então **faça fora do horário de jogos e sem pedidos em aberto**.

1. Clone separado da instalação:

```bash
git clone --branch claude/determined-bohr-l7ivx1 https://github.com/luizmlima/rejogada.git ~/rejogada-comparativo
```

2. Conferência curta (cerca de 1 hora, estimada). Sem `--allow-interrupt`, o script se recusa a rodar com serviços ativos:

```bash
cd ~/rejogada-comparativo && bash infrastructure/scripts/benchmark-comparativo.sh --rapido --allow-interrupt
```

3. Comparação completa (reserve de 6 a 8 horas; estimativa, não medida):

```bash
cd ~/rejogada-comparativo && systemd-inhibit --what=sleep:idle bash infrastructure/scripts/benchmark-comparativo.sh --allow-interrupt
```

4. Opcional, com o R2 de verdade. Exige o bucket `rejogada-homologacao` vazio e as variáveis descritas em `infrastructure/playwright/README.md`, **nunca** as de produção:

```bash
cd ~/rejogada-comparativo && bash infrastructure/scripts/benchmark-comparativo.sh --allow-interrupt --r2-test
```

Antes de parar os serviços, o script deixa um vigia no systemd (`rejogada-religar-<número>`), que os religa quando o teste terminar por qualquer motivo: sucesso, erro, Ctrl+C, terminal fechado, `kill -9` ou autorização do `sudo` vencida. Se o vigia não puder ser criado, nada é parado. Se o teste não terminar até as 14:00 (horário da arena, ajustável com `--devolver-ate`), ele é encerrado e os serviços voltam. O arquivo a enviar aparece na última linha: `storage/benchmarks/comparativo-XXXXXXXX.tar.gz`. Contém relatórios, sem vídeos nem logs.

As câmeras do teste são sintéticas: quatro fluxos RTSP publicados no MediaMTX local. Ele mede o servidor, não as câmeras, o PoE nem a internet da arena.

### Como ler

O relatório compara cada item com o limite combinado e responde Aprovado, Reprovado ou **Inconclusivo**. Inconclusivo quer dizer que a diferença é menor que a variação entre rodadas da mesma versão. Um "Reprovado" precisa ser investigado e repetido, não descartado.
