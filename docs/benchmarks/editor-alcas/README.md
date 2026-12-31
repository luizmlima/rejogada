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
- **300 ms de descanso antes de pedir um bloco.** Com 150, 300 e 500 ms, em celular simulado (CPU 4 vezes mais lenta), foram pedidos os mesmos blocos: 5 com cache vazio e 6 com cache cheio no uso intenso, 8,3 MB. O tempo até a imagem também não mudou fora da variação normal. Ficaram 300 ms, por não haver ganho em mudar. Uma rodada.

<!-- pendente:RESULT -->
_Medição em andamento; resultado ainda não registrado._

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

O script religa ao final os serviços que parou, mesmo se for interrompido com Ctrl+C, e avisa se algum não voltar. O arquivo a enviar aparece na última linha: `storage/benchmarks/comparativo-XXXXXXXX.tar.gz`. Contém relatórios, sem vídeos nem logs.

As câmeras do teste são sintéticas: quatro fluxos RTSP publicados no MediaMTX local. Ele mede o servidor, não as câmeras, o PoE nem a internet da arena.

### Como ler

O relatório compara cada item com o limite combinado e responde Aprovado, Reprovado ou **Inconclusivo**. Inconclusivo quer dizer que a diferença é menor que a variação entre rodadas da mesma versão. Um "Reprovado" precisa ser investigado e repetido, não descartado.
