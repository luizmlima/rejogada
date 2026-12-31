# Bateria condensada no servidor físico (31/12/2026)

`12f6a5e` (referência) contra `1abb05f`, mais `cf07a7f` com 4 pessoas. Servidor da arena (i5-1145G7, VAAPI), câmeras, vídeo, rede e pagamentos sintéticos, R2 desligado.

- [relatorio-original.md](relatorio-original.md): como saiu do servidor, com as metas não atingidas.
- [trabalho.md](trabalho.md): os mesmos dados por minuto, por pessoa e por vídeo. Gerado por `infrastructure/scripts/analisar-carga.py`.
- Os JSON são os dados brutos. `3-carga.json` contém as duas rodadas.

## O que os dados mostram

1. **Com 4 e 8 pessoas não há regressão.** Todas terminaram, sem erro, nas duas versões.
2. **Com 16, a versão atual falhou menos.** Os "61 contra 39 erros" contam coisas diferentes: 47 dos 61 são tentativas de alça que a referência não mede.

| 16 pessoas, somando as rodadas | Referência | Atual |
|---|---:|---:|
| Visitas interrompidas (de 64) | 39 | 14 |
| Terminaram, cache frio (de 32) | 9 | 19 |
| Terminaram, cache quente (de 32) | 16 | 31 |
| Alças que não mostraram o ponto em 60 s | não mede | 47 |

3. **O gargalo é a vaga de vídeo.** Existem 2 vagas. As exportações do teste ocuparam de 73% a 78% delas. A prévia leva cerca de 7 s para codificar, mas só saía uma a cada 12 s, porque esperava vaga. Oito blocos na fila somam cerca de 96 s, mais que os 60 s de espera do servidor e do teste.
4. **"Cancelado" era quase sempre recusa do servidor.** Ver abaixo.

## Os 61 erros

| Grupo | Quantidade | Causa |
|---|---:|---|
| Alça não mostrou o ponto em 60 s | 47 | Espera na fila. O teste desiste em 60 s; o site espera até 150 s. Não há evidência de dessincronia do player: nas rodadas houve 107 movimentos que mostraram o ponto com cache frio e 200 com cache quente |
| Tempo esgotado de 90 s ou reprodução | 14 | Mesma fila, na abertura, no salto ou no play. São as 14 visitas interrompidas |

Os 47 vieram de no máximo 16 pessoas por rodada, até 7 na mesma pessoa: não são 47 pessoas. O relatório antigo não registrava qual alça, qual ponto nem o estado do player; o teste agora registra.

**Defeito do teste.** Ao receber 503 ou 429, a página descarta o corpo da resposta, e o Chromium informa "pedido interrompido". O teste contava isso como cancelamento. Reproduzido isoladamente: 10 de 10 respostas 503. Logo, a frase "a versão atual não teve 429 nem 503" do relatório original **está errada**.

| Versão atual, 16 pessoas (1ª / 2ª rodada) | Frio | Quente |
|---|---:|---:|
| Recusados na chegada (503) | 64 / 82 | 61 / 50 |
| Devolvidos após 60 s de fila (429) | 12 / 10 | 10 / 8 |
| Cancelados pela página | 6 / 9 | 13 / 10 |
| Desses 503, com o bloco **já pronto** | 1 / 10 | 46 / 40 |

A separação usa o tempo de resposta (até 100 ms, ou 60 s), porque o código HTTP não foi gravado: é inferência forte, não registro direto.

## Por que o cache "quente" ainda codificou 23 a 27 blocos

Quase todos (23 e 26) nunca tinham sido entregues na passagem fria, porque as visitas dela pararam antes. Quatro por rodada eram blocos cortados no início do recorte, que ninguém mais usaria. O cache estava apenas parcialmente quente. A gravação do teste tem 2 horas, e o preparo antecipado só olhava os últimos 10 minutos.

## Comparação justa

Quem termina mais visitas faz mais pedidos. Por isso o total de tráfego (+58%) e de CPU sobe. Por unidade de trabalho:

| 16 pessoas | Referência | Atual |
|---|---:|---:|
| CPU por vídeo gerado (s), frio | 18,6 / 18,0 | 18,6 / 18,9 |
| Tráfego por pessoa que terminou (MB), frio | 14,3 / 16,3 | 12,9 / 13,8 |
| Tráfego por pessoa que terminou (MB), quente | 14,0 / 12,4 | 14,5 / 14,0 |
| Tráfego por minuto de vídeo (MB) | 3,9 a 4,1 | 3,8 a 3,9 |
| Trechos distintos por minuto, frio | 4,2 / 3,4 | 5,0 / 4,7 |
| Exportações por minuto, frio | 9,6 / 9,8 | 9,1 / 9,1 |

O roteiro da versão atual inclui conferir as alças, que a referência não faz. A exportação p95 6,5% mais lenta com 16 pessoas continua registrada como meta não atingida.

## Quanto o teste atrapalha a si mesmo

- **Navegadores, câmeras sintéticas e sistema:** 13% a 15% da CPU com 4 pessoas, 21% a 26% com 8, 23% a 26% com 16 frio e 29% a 35% com 16 quente, cerca de 2,8 dos 8 núcleos lógicos. Na arena, os celulares dos clientes fazem esse trabalho.
- **Exportações:** cerca de 9 por minuto com 16 pessoas, mais de 500 por hora. É um estresse, não um dia de vendas.
- **Vídeo sintético** a 4 Mbps, sem quadros B e sem perda de rede. Câmeras IP reais podem custar mais ou menos.
- **Rede local**, sem a latência do túnel nem do 4G.

Nada disso invalida os resultados: a comparação entre versões continua válida, porque as duas sofreram o mesmo. O número absoluto com 16 pessoas é que tende a ser pessimista.
