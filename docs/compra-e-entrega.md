# Depois do pagamento

Tudo que conclui uma compra acontece no servidor: aviso do Mercado Pago, conciliação periódica, fila e exportação. O navegador só mostra o estado. Tela bloqueada, página fechada, celular sem internet ou desligado não interrompem nada, e o pedido pode ser aberto em outro aparelho.

| Etapa | Quem faz | Se falhar |
|---|---|---|
| Confirmar o Pix | webhook e, sem ele, consulta periódica | continua consultando; nunca cria outra cobrança |
| Exportar | até duas ao mesmo tempo, antes de qualquer prévia extra | duas novas tentativas; depois, reembolso automático |
| Servidor reiniciado no meio | o pedido volta à fila ao ligar | — |
| Entregar | arquivo local, ou R2 quando o envio já terminou | o botão oferece o servidor da arena |

A página mostra só o que o servidor informa: aguardando pagamento, na fila, preparando, liberando o download, pronto ou falha. A animação não indica porcentagem e não muda o ritmo das consultas. Recorte e finalização do arquivo são um único estado no servidor, por isso aparecem juntos.

## Quando o cliente volta

- A página reabre a compra em andamento, ou a pronta que ainda não foi salva, e consulta o estado atual.
- Enquanto está visível, consulta a cada 5 s durante pagamento e preparo e a cada 60 s depois de pronta. Escondida, não consulta. Ao desbloquear, voltar ou recuperar a conexão, consulta na hora. Essas consultas vão só ao servidor da arena, não ao Mercado Pago.
- O link privado abre o pedido direto; o código é digitado em "Meus vídeos". Os dois são o mesmo segredo aleatório (UUID v4, 122 bits), ficam visíveis desde o pagamento e não pedem cadastro. Quem os tiver abre o pedido.

## Download automático

Quando o vídeo fica pronto, a página pede ao navegador **um** download. Condições: página visível, no aparelho que esperava por essa compra, um único arquivo de até 100 MB, sem modo de economia de dados e fora do navegador interno de aplicativos como o Instagram. Um registro local com trava entre abas impede repetição.

O navegador pode recusar ou perguntar antes, sobretudo no iPhone; a página não insiste nem consegue saber se foi aceito. "Salvar vídeo" fica sempre disponível e pode ser usado quantas vezes for preciso no prazo, sem nova cobrança nem nova exportação. Com vários arquivos ou hora completa, o download é só manual. Nenhum download continua com o navegador fechado por decisão do site: isso depende do celular.

## As duas horas

Contam do momento em que o arquivo fica pronto, não do pedido nem do pagamento. A página mostra o horário final e o tempo restante.

- Transferência iniciada antes do fim pelo servidor da arena termina normalmente: a limpeza espera.
- **Retomar** uma transferência interrompida depois do fim não é possível. O link de cada arquivo vale até 10 minutos e é renovado enquanto a página está aberta; um download interrompido por mais tempo que isso precisa começar de novo pelo botão.
- Se o servidor ficar desligado durante as duas horas, o prazo continua correndo.

Testes: `infrastructure/playwright/retorno.py` e `checkout_pix.py`, em Chromium de computador com Pix sintético. O comportamento de iPhone e Android reais está no [roteiro de homologação](homologacao.md#celulares).

## Em aberto: recuperação por e-mail

Não aprovada e não implementada. Exigiria um serviço de envio, guardar ou reutilizar o e-mail do pagamento e um texto de privacidade. Hoje valem o link privado, o código e a reabertura no mesmo aparelho. Decidir depois dos testes com celulares reais.
