# Partida em andamento

Quem joga às 18h e marca um ponto às 18h15 não espera até as 19h: o que já foi gravado pode ser visto, recortado e comprado. Não é transmissão ao vivo. O site trabalha com arquivos fechados, de um minuto.

## O que já existia e não mudou

- O gravador fecha um arquivo por minuto e anota o fim dele. O servidor lê essa anotação: o minuto ainda em gravação não aparece, não toca e não é vendido.
- Cada quadra já mostrava a hora em andamento ("18h, 18:00–18:15"). Prévia, preço e pedido de um momento futuro são recusados pelo servidor.
- A hora completa só é aceita com os 60 minutos gravados sem falha. Com a câmera interrompida, cada parte aparece separada e o intervalo não é vendido.
- Os blocos recentes são preparados em segundo plano, uma vez cada, depois que o minuto fecha.

## O que faltava

A página pedia a lista uma vez só. Para ver minutos novos era preciso tocar em **Atualizar**, e isso desfazia o recorte aberto.

Agora a lista cresce sozinha:

- uma consulta a cada 60 s, a mesma lista que a página já pedia. Nada é perguntado ao R2;
- só com a página à vista e enquanto a lista ou a hora em gravação está na tela. Durante o pagamento, com a aba escondida ou editando uma hora antiga no celular, nenhuma;
- quem volta à página depois de um minuto ou mais recebe a lista na hora;
- sem gravação nova há 10 minutos, as consultas periódicas param;
- uma consulta que falha não mostra erro nem apaga a lista; a próxima tenta de novo.

O editor aberto só ganha minutos no fim. Recorte, posição, vídeo carregado e compra ficam como estão, e nada muda enquanto um dedo segura a alça. Crescer não pede vídeo nem preço.

O servidor, o gravador, os arquivos e o R2 não mudaram.

## Atraso

Entre a jogada e ela aparecer na tela: até 60 s para o minuto fechar, mais até 60 s para a próxima consulta. O normal é cerca de um minuto, e o máximo, pouco mais de dois. Foi decisão do responsável não reduzir isso: vale mais poupar o servidor e os limites gratuitos.

A primeira gravação do dia, ou a primeira depois que uma câmera reconecta, pode levar um minuto a mais: quando o primeiro arquivo tem uma diferença de horário, ele só é aceito depois que o segundo a confirma. Quem está com a página aberta antes de a arena começar a gravar, ou numa câmera parada há mais de 10 minutos, precisa tocar em **Atualizar** ou sair e voltar à página.

## Consumo, antes e depois

Simulação na nuvem em 02/01/2027: quatro câmeras sintéticas gravando pelo comando do gravador, 130 s por caso, codificação na CPU, R2 substituído por um contador. Em cada caso os visitantes assistem aos mesmos trechos; a única diferença são as consultas. Uma amostra por caso, resultado **preliminar**.

| Clientes | Consultas à lista | CPU da API (s) | CPU com vídeo (s) | CPU da gravação (s) | Memória máx. (MiB) | Codificações | Envios ao R2 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 1 → 3 | 6,1 → 5,8 | 102 → 105 | 2,8 → 2,7 | 75 → 75 | 22 → 22 | 21 → 21 |
| 5 | 5 → 15 | 8,4 → 8,7 | 106 → 107 | 2,7 → 2,8 | 87 → 84 | 22 → 22 | 21 → 21 |
| 10 | 10 → 30 | 10,4 → 10,9 | 109 → 110 | 2,7 → 2,8 | 91 → 93 | 22 → 22 | 21 → 21 |
| 20 | 20 → 60 | 14,3 → 15,6 | 116 → 118 | 2,8 → 2,9 | 104 → 107 | 23 → 23 | 22 → 22 |

- Cada consulta custa cerca de 0,03 s de CPU e 146 bytes de resposta, mais cabeçalhos. Com 20 pessoas, cerca de 1% de um núcleo. As outras diferenças estão dentro da variação normal.
- As quatro câmeras gravaram todos os minutos em todos os casos. Espaço em disco igual, com variação de até 2%.
- Vídeo entregue igual. Com 20 pessoas simultâneas houve 2 respostas "ocupado" antes e 1 depois, todas em vídeo.
- **Custo de infraestrutura: nenhum acréscimo.** Nenhuma operação a mais no R2, nenhum serviço novo.
- As consultas foram medidas com intervalo entre 30 e 60 s. Depois foi fixado em 60 s, o que não aumenta a quantidade.

Dados em [benchmarks/andamento-2027-01-02](benchmarks/andamento-2027-01-02/resultados.json).

## Limite conhecido

A lista e o preço dividem um limite de 60 consultas por minuto para cada endereço de internet ([capacidade-e-limites.md](capacidade-e-limites.md)). Todos no Wi-Fi da arena contam como um endereço. Vinte pessoas acompanhando usam cerca de 20 das 60. Se o limite for atingido, a lista da tela continua valendo.

## Como conferir

```bash
.venv/bin/python -m pytest -q tests/test_recording_in_progress.py
```

No navegador, um cenário por vez (`cresce`, `dedo`, `pausa`, `encerrada`, `virada`), em `celular` e `computador`:

```bash
.venv/bin/python infrastructure/playwright/andamento.py --device celular --part cresce --report /tmp/rejogada-andamento-1
```
