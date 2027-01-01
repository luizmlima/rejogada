# Roteiros de homologação

Marque aqui ou em uma cópia. Anote aparelho, navegador, horário e número do pedido quando algo falhar.

## Aprovação visual e funcional

Depois da atualização, em um celular e em um computador. Com novas cobranças bloqueadas, os itens de Pix ficam para a etapa do Mercado Pago.

| Tela | Conferir | Celular | Computador |
|---|---|:-:|:-:|
| Início | nome, cores, "Como funciona?", sem rolagem lateral | ☐ | ☐ |
| Quadra, data e horário | quatro quadras; trocar de quadra e de dia; quadra sem gravação mostra aviso | ☐ | ☐ |
| Abertura do vídeo | indicador enquanto carrega; primeira imagem; só os primeiros 30 s baixados | ☐ | ☐ |
| Reprodução e barra | um toque reproduz vários blocos seguidos; pausar; saltar para longe e voltar | ☐ | ☐ |
| Recorte | as duas alças aparecem depois de "Começar recorte"; miniatura acompanha o dedo; ao soltar, o player mostra o ponto escolhido; play respeita início e fim | ☐ | ☐ |
| Preço | 30 s custam R$ 2,50; muda com a duração; hora completa R$ 50,00 | ☐ | ☐ |
| Várias jogadas | adicionar três, conferir, editar, remover; aviso de trecho repetido | ☐ | ☐ |
| Pagamento | código Pix, botão de copiar, prazo | ☐ | ☐ |
| Preparo | "Pode guardar o celular"; link e código visíveis | ☐ | ☐ |
| Vídeo pronto | um download automático ou, se recusado, o botão; tempo restante; baixar de novo | ☐ | ☐ |
| Recuperação | link e código em outro navegador | ☐ | ☐ |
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
| 8 | Abrir o link privado em outro celular | pedido pronto, sem pagar | ☐ | ☐ |
| 9 | Três recortes separados e uma hora completa | download manual de cada arquivo | ☐ | ☐ |
| 10 | Compartilhar pelo WhatsApp | vídeo chega inteiro | ☐ | ☐ |
