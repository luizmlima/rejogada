# Player: blocos, memória e requisições

Valores conferidos no código e em uma sessão real do navegador em 01/01/2027. **Não há bloco de 3 segundos** no código atual, e a busca no histórico do Git não encontrou nenhum. O único "3" parecido é o limite de banda de 3 Mbps por transferência.

| O quê | Valor | Onde |
|---|---|---|
| Arquivo da gravação original | 60 s, MPEG-TS, sem recodificar; o corte cai no quadro-chave seguinte da câmera | `recorder/continuous.py` |
| Arquivo de prévia reutilizável | **30 s**, alinhado ao relógio, cerca de 1,9 MB | `editorBuffer.mjs`, `backend/main.py` |
| Fragmento interno do MP4 | 2 s: 15 por arquivo, `moov` no início. Não é arquivo nem requisição | `video_worker/processor.py` |
| Quadros-chave | a cada 2 s (60 quadros a 30 FPS), sem quadros B | `video_worker/processor.py` |
| Pedido ao abrir | um bloco de 30 s; parado, nada mais | `nextEditorBlock` |
| À frente, reproduzindo | 60 s; 90 s se a conexão for lenta; 60 s com economia de dados ou servidor cheio | `editorBufferTarget` |
| Memória | até 150 s ao redor da reprodução (cerca de 10 MB); blocos de outras jogadas ficam enquanto o total couber em 120 s | `editorDiscard` |

A única exceção ao bloco de 30 s é a borda de um recorte reproduzido antes de o bloco inteiro ter sido carregado, e a conferência na tela de compra, que pede só o trecho. Os dois já existiam.

## Requisições

Medido com 120 s reproduzidos: 4 blocos pedidos além do inicial, ou seja, **2 blocos por minuto**. Cada bloco são duas requisições à arena: `POST /preview`, que prepara ou encontra o arquivo, e um `GET` do arquivo. Com o R2 ligado, o `GET` responde com um redirecionamento e há uma terceira, ao R2. Fragmentos não geram requisição.

| No R2 | Operações |
|---|---|
| Bloco novo | 1 objeto e 1 envio (classe A), uma vez, para todos os visitantes |
| Cada visitante que baixa o bloco | 1 leitura (classe B) |
| Inventário | 1 listagem (classe A) a cada 5 minutos, por página de mil objetos |

| Ação | Requisições de vídeo |
|---|---|
| Mover uma alça | nenhuma |
| Soltar a alça ou saltar dentro do que já carregou | nenhuma |
| Soltar a alça ou saltar para fora | 1 bloco de 30 s |
| Abrir uma jogada anterior ainda na memória | nenhuma |
| Abrir uma jogada de outra gravação, ou que já saiu da memória | 1 bloco; se outra pessoa já o pediu, não há nova codificação |
| Salvar ou excluir uma jogada | nenhuma; uma consulta de preço |

O cache do navegador não participa: os vídeos são enviados com `no-store`. A reutilização vem da memória do player e do arquivo de 30 s no servidor.

## Abertura progressiva

Antes, a página baixava os 30 s inteiros antes de mostrar a primeira imagem. Como o arquivo já tem o índice no início e fragmentos completos, agora cada fragmento entra no player ao chegar. O arquivo, o endereço e a quantidade de requisições são os mesmos.

A reprodução começa com 4 s carregados, desde que o vídeo chegue pelo menos 1,5 vez mais rápido do que é reproduzido. Numa conexão lenta ela espera mais, para não parar em seguida.

Chromium em ambiente de desenvolvimento, vídeo sintético, mesmo servidor e o limite real de 3 Mbps. Uma amostra por caso; tempos contados da resposta do servidor:

| | Antes | Depois |
|---|---|---|
| Primeiro byte | 0,01 s | 0,01 s |
| Primeira imagem | 5,1 s | **0,4 s** |
| Reproduzindo | 5,2 s | **1,1 s** |
| Bloco completo | 5,1 s | 5,1 s |
| Requisições por bloco | 2 | 2 |
| Dados do bloco | 1,9 MB | 1,9 MB |

O que continua igual: um trecho que ninguém preparou precisa ser codificado inteiro antes do primeiro byte (6 a 7 s no servidor da arena, mais a fila), e, com o R2 ligado, também enviado a ele. O preparo das 48 h existe para isso ser raro.

- As miniaturas só começam depois do primeiro bloco completo; não competem com ele.
- Durante um salto, a última imagem fica na tela, escurecida, com o aviso de carregamento. Nenhuma imagem é pedida para isso.
- Quem sai no meio de um bloco cancela o resto. O que chegou continua útil; se faltar, pede-se o mesmo bloco compartilhado.
- iPhone anterior ao iOS 17.1 não tem o recurso usado aqui e continua esperando o bloco inteiro.

## Não feito, por exigir decisão

- **Entregar enquanto codifica:** encurtaria a espera do trecho frio, mas o arquivo só é publicado depois de conferido. Mudaria cache, fila e validação.
- **Responder antes de enviar ao R2:** o trecho frio abriria pelo servidor da arena, sem esperar o envio. Não muda as operações do R2, mas usa o envio da internet duas vezes naquele momento. Convém medir antes, com a internet da arena.
