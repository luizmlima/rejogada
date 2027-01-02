# Roteiros de homologação

Marque aqui ou em uma cópia. Anote aparelho, navegador, horário e número do pedido quando algo falhar.

## Aprovação visual e funcional

Depois da atualização, em um celular e em um computador. Com novas cobranças bloqueadas, os itens de Pix ficam para a etapa do Mercado Pago.

| Tela | Conferir | Celular | Computador |
|---|---|:-:|:-:|
| Início | nome, cores, "Como funciona?", sem rolagem lateral | ☐ | ☐ |
| Quadra, data e horário | quatro quadras; trocar de quadra e de dia; quadra sem gravação mostra aviso | ☐ | ☐ |
| Abertura do vídeo | indicador enquanto carrega; primeira imagem; reprodução começa antes de a barra de carregado completar 30 s; nunca fica só preto | ☐ | ☐ |
| Reprodução e barra | um toque reproduz vários blocos seguidos; pausar; saltar para longe: a última imagem fica até a nova chegar; voltar é imediato | ☐ | ☐ |
| Recorte | as duas alças aparecem depois de "Começar recorte"; miniatura acompanha o dedo; ao soltar, o player mostra o ponto escolhido; play respeita início e fim | ☐ | ☐ |
| Preço | 30 s custam R$ 2,50; muda com a duração; hora completa R$ 50,00 | ☐ | ☐ |
| Várias jogadas | adicionar três; **no próprio editor**, abrir a primeira, ajustar, salvar, desfazer, excluir e voltar ao corte atual; total atualizado; conferir e editar também na compra; aviso de trecho repetido | ☐ | ☐ |
| Pagamento | código Pix, botão de copiar, prazo | ☐ | ☐ |
| Preparo | etapas com animação; "Pode guardar o celular"; orientação para voltar depois | ☐ | ☐ |
| Vídeo pronto | um download automático ou, se recusado, o botão; tempo restante; baixar de novo | ☐ | ☐ |
| Primeira visita | o convite aparece uma vez; tutorial de três passos; "Ver tutorial" no rodapé; o recorte aberto não muda | ☐ | ☐ |
| Recuperação | em outro navegador, e-mail da compra e código (em teste, de `storage/.email-teste.txt`) | ☐ | ☐ |
| Retorno | bloquear a tela durante o preparo, voltar e ver o estado atual | ☐ | — |
| Trecho saindo das 48 h | aviso de tempo extra; compra permitida por até 15 minutos | ☐ | ☐ |
| Servidor cheio | com muitas abas, a página avisa que está ocupada e abre sozinha | ☐ | ☐ |
| Painel | entrada com senha, resumo, câmeras e serviços | ☐ | ☐ |
| Painel: financeiro | histórico e filtros; Pix real separado de teste; alertas de pagamento | ☐ | ☐ |
| Painel: configurações | horários 17h–00h e 15h–00h; salvar e recarregar | ☐ | ☐ |

## Equipamentos e serviços reais

### Câmeras e gravação

- ☐ Instalar as quatro câmeras em rede cabeada, com endereço fixo e relógio sincronizado.
- ☐ HD externo montado por UUID, com o identificador conferido ([operacao.md](operacao.md)).
- ☐ Gravar um dia inteiro nos quatro canais; conferir nitidez, enquadramento e horário.
- ☐ Desligar uma câmera, o switch e a internet, um de cada vez; cada quadra volta sozinha e o painel avisa.
- ☐ Desligar e religar o servidor em horário de jogo.
- ☐ 72 horas seguidas sem falha.
- ☐ Exportar uma hora completa real nas duas qualidades; anotar tamanho e tempo.
- ☐ Só depois, avaliar o [substream](configuracao.md#substream-desligado-até-a-homologação-com-câmeras).

### Qualidade e tamanho

O QP 28 foi adotado antes desta comparação; nada mais muda até ela. Use o mesmo minuto de jogo real, de dia e à noite, na tela do celular. Cada opção é avaliada pela pergunta: dá para reconhecer o jogador, seguir a bola e entender o lance?

**Prévia.** Objetivo: a menor que ainda responda sim. Candidata: **400 kbps em 480p** ([por quê](r2-consumo-e-limites.md#recomendação)); comece comparando-a com a atual, à noite.

| Opção | Dados por bloco de 30 s, estimados pela taxa | Jogador, bola, movimento | Primeira imagem no 4G | CPU, GPU e tempo de preparo |
|---|---|---|---|---|
| 480p a 500 kbps (atual) | 1,9 MB | ☐ | ☐ | ☐ |
| 480p a 400 kbps | 1,5 MB | ☐ | ☐ | ☐ |
| 360p a 350 kbps | 1,3 MB | ☐ | ☐ | ☐ |
| 360p a 250 kbps | 0,9 MB | ☐ | ☐ | ☐ |

Disco, R2, banda e o preparo das 48 h acompanham a coluna de dados. Só a taxa já é configurável (`ARENA_PREVIEW_BITRATE_KBPS`, de 250 a 1000); 360p exige mudança no código.

**Vídeo comprado.** Sempre a 30 FPS. Compressão atual: QP 28. Referência anterior, com QP 24: R$ 7,33 correspondem a 88 s, e 68 MB em 88 s são cerca de 6,2 Mbps. O número vem de vídeo sintético; quadra real pode ser bem diferente, porque a alta qualidade usa nível de qualidade fixo (`ARENA_VAAPI_QP`), sem teto de taxa.

| Opção | Tamanho por minuto | Exportação | Download no 4G | CPU e GPU | Nitidez |
|---|---|---|---|---|---|
| Câmera e arquivo 1080p, QP 28 (atual) | ☐ | ☐ | ☐ | ☐ | ☐ |
| Câmera 1080p, outra compressão (QP 24, 26 e 30) | ☐ | ☐ | ☐ | ☐ | ☐ |
| Câmera 1080p, taxa variável com teto (média de 3 Mbps) | ☐ | ☐ | ☐ | ☐ | ☐ |
| Câmera 1080p, arquivo 720p ("redes sociais", já existe) | ☐ | ☐ | ☐ | ☐ | ☐ |
| Câmera com taxa menor em 1080p | ☐ | ☐ | ☐ | ☐ | ☐ |
| Câmera em 720p | ☐ | ☐ | ☐ | ☐ | ☐ |

**Objetivo do responsável:** manter 1080p a 30 FPS, com média entre 2,5 e 4 Mbps, ou cerca de 10 a 15 MB por 30 s. É uma meta, não um limite. Prioridades: jogador nítido, bola visível e movimento fluido.

| Taxa média | 30 s | 1 min | 1 h |
|---|---:|---:|---:|
| 2,5 Mbps | 9,4 MB | 19 MB | 1,1 GB |
| 3 Mbps | 11 MB | 23 MB | 1,4 GB |
| 4 Mbps | 15 MB | 30 MB | 1,8 GB |
| 6,2 Mbps (sintético, com o QP 24 anterior) | 23 MB | 47 MB | 2,8 GB |

A hora completa não cabe no espaço de 1 GB reservado às compras no R2 em nenhuma dessas taxas: é entregue pelo servidor, a 10 Mbps. A 6,2 Mbps leva cerca de 37 min para baixar; a 3 Mbps, cerca de 18.

A alta qualidade **já é de taxa variável**: com nível fixo, cena parada gasta menos e cena agitada gasta mais. O que falta é saber a média numa quadra real. O **QP 28 já está em uso**, por decisão do responsável: na [GPU do servidor, com vídeo sintético](benchmarks/qualidade-2027-01-02/README.md), deu 3 MB de dia e 15,3 MB à noite por 30 s, contra 9 e 25,1 MB do QP 24. Se a quadra real pedir outra coisa, nesta ordem:

1. **QP 26 ou 24 (mais nítido) ou 30 (menor).** Só muda `ARENA_VAAPI_QP`, [sem código](configuracao.md#qualidade-do-vídeo-comprado). Mantém a qualidade constante, mas sem teto.
2. **Taxa variável com média de 3 ou 3,5 Mbps e teto de 6.** Tamanho mais previsível, com folga para cenas agitadas. Exige uma mudança pequena no código: a opção de 720p já usa esse modo.
3. **Câmera entre 3 e 4 Mbps.** Alivia também a gravação. Depois dela, reveja o QP: um arquivo vendido maior que o original não ganha nitidez, só peso.

Nenhuma acrescenta etapa: a compra já é codificada uma vez, para levar a marca discreta. Se a GPU falhar, a CPU refaz no nível equivalente, que acompanha o mesmo ajuste.

Para testar, compare o mesmo lance em cada valor, de dia e à noite. Confira a bola em movimento rápido, a rede e o fundo escuro, onde a compressão aparece primeiro.

Comece pela câmera: resolução e taxa menores na origem aliviam gravação, disco, preparo, exportação e envio de uma vez, mas o que ela não grava não volta. O substream só alivia as prévias.

### Internet e R2

- ☐ Medir o envio por cabo, três vezes em horário de movimento, e ajustar a [banda](configuracao.md#banda-de-envio) pelo menor valor.
- ☐ Baixar um vídeo comprado pelo 4G ou 5G, com a arena movimentada.
- ☐ Depois de uma semana, conferir no painel da Cloudflare armazenamento e operações. As contas do projeto são estimativa; a franquia pode mudar e não é garantia.

### Mercado Pago

Cada item movimenta dinheiro real e precisa de autorização sua. Evite valores iguais em sequência: o provedor pode recusar por risco.

- ☐ Uma compra de R$ 2,50: pagar, **fechar o navegador**, esperar e abrir pelo link em outro aparelho.
- ☐ Um Pix gerado e não pago: encerra sozinho e não aparece alerta.
- ☐ Um estorno pelo painel do Mercado Pago: o site bloqueia novos downloads e o painel mostra reembolsado.
- ☐ O histórico do painel confere com o extrato.

### Celulares

Faça em um **iPhone com Safari** e um **Android com Chrome**.

| # | Passo | Resultado esperado | iPhone | Android |
|---|---|---|:-:|:-:|
| 1 | Recortar com as duas alças e reproduzir | ponto certo, sem travar | ☐ | ☐ |
| 2 | Gerar o Pix, ir ao app do banco, pagar e voltar | a página mostra o pagamento sem recarregar | ☐ | ☐ |
| 3 | Bloquear a tela durante o preparo por 2 minutos | ao desbloquear, aparece pronto | ☐ | ☐ |
| 4 | Ver o vídeo ficar pronto com a página aberta | um download começa, ou o aparelho pergunta; **anote o que aconteceu** | ☐ | ☐ |
| 5 | Tocar em "Salvar vídeo" e abrir o arquivo | o MP4 toca; anote onde ficou salvo | ☐ | ☐ |
| 6 | Fechar o navegador à força e abrir o site | a compra reaparece; não há segundo download automático | ☐ | ☐ |
| 7 | Trocar de Wi-Fi para 4G durante um download | continua, ou recomeça pelo botão | ☐ | ☐ |
| 8 | Recuperar a compra em outro celular, com o e-mail | o código chega em segundos, fora do spam; o pedido abre pronto, sem pagar | ☐ | ☐ |
| 9 | Três recortes separados e uma hora completa | download manual de cada arquivo | ☐ | ☐ |
| 10 | Compartilhar pelo WhatsApp | vídeo chega inteiro | ☐ | ☐ |
