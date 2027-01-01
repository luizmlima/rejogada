# Preparo antecipado das prévias

Um bloco de 30 s pronto abre em milissegundos; um novo custa de 4 a 8 s de codificação, mais a fila. Por isso o servidor prepara blocos quando está ocioso. Ligado por padrão no perfil homologado; `ARENA_PREVIEW_WARM=0` desliga tudo.

| | Trechos recentes | Trechos antigos |
|---|---|---|
| O que prepara | últimos 10 minutos fechados | o que faltar das 48 h, do mais novo para o mais velho |
| Quando | sem cliente esperando prévia | ninguém pediu prévia nova há 30 s, nenhuma exportação ou vaga de vídeo em uso, CPU abaixo de 80 °C e 1 GiB de memória livre |
| Destino | disco local e, conforme a idade, R2 | **somente disco local** |

- Quando os dois blocos do mesmo minuto faltam, são feitos em uma só leitura do arquivo.
- Se um cliente ou uma compra chegar, o preparo é interrompido em até 0,1 s e recomeça depois. A gravação é outro processo, com prioridade maior; o preparo usa a menor.
- Os antigos param quando o cache chega a 18 GiB menos 512 MiB, ou o disco ao limite de segurança. Nada é apagado para abrir espaço, e a última hora da janela não é preparada.
- Um bloco pronto nunca é refeito, nem após reiniciar. Um trecho antigo só vai ao R2 quando um cliente o abre.

## Capacidade medida

No servidor, com quatro câmeras sintéticas gravando: cerca de 12 blocos por minuto, para 8 que as quadras fecham, com 9,7 a 13,2 s de CPU por bloco. Sobram 4 por minuto, ou 240 em uma hora sem visitantes. Um fim de semana cheio pode chegar a 8.640 blocos em 48 h, cerca de 16 GB: cabe nos 18 GiB, com pouca folga.

Com 16 pessoas navegando sem parar, o preparo para, de propósito. O ganho vem antes do movimento: entre jogos, na madrugada e na manhã.

## Acompanhar

`storage/.media-delivery.json`, campo `preparation`: preparados recentes, antigos e pares, quantos faltam e o atraso. Ainda não aparece no painel.
