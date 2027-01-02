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
- Em outro aparelho, a compra abre com o e-mail do pagamento e um código temporário ([recuperação por e-mail](recuperacao-por-email.md)). Links privados guardados de versões anteriores continuam abrindo, mas não são mais oferecidos.

## Download automático

Quando o vídeo fica pronto, a página pede ao navegador **um** download. Condições: página visível, no aparelho que esperava por essa compra, um único arquivo de até 100 MB, sem modo de economia de dados e fora do navegador interno de aplicativos como o Instagram. A decisão é gravada numa transação do IndexedDB, que o navegador executa uma aba por vez: só a primeira a registrar o pedido baixa. Sem esse registro, nada é baixado sozinho e o botão continua. Cada compra tem o seu registro, e nenhuma consulta ao servidor foi acrescentada.

O navegador pode recusar ou perguntar antes, sobretudo no iPhone; a página não insiste nem consegue saber se foi aceito. "Salvar vídeo" fica sempre disponível e pode ser usado quantas vezes for preciso no prazo, sem nova cobrança nem nova exportação. Com vários arquivos ou hora completa, o download é só manual. Nenhum download continua com o navegador fechado por decisão do site: isso depende do celular.

## As duas horas

Contam do momento em que o arquivo fica pronto, não do pedido nem do pagamento. Um aviso aparece logo antes do botão de pagamento; depois, a página mostra o horário final e o tempo restante.

- Transferência iniciada antes do fim pelo servidor da arena termina normalmente: a limpeza espera.
- **Retomar** uma transferência interrompida depois do fim não é possível. O link de cada arquivo vale até 10 minutos e é renovado enquanto a página está aberta; um download interrompido por mais tempo que isso precisa começar de novo pelo botão.
- Se o servidor ficar desligado durante as duas horas, o prazo continua correndo.

Testes: `infrastructure/playwright/retorno.py`, `duas_abas.py`, `recuperacao.py` e `checkout_pix.py`, em Chromium de computador com Pix sintético. O comportamento de iPhone e Android reais está no [roteiro de homologação](homologacao.md#celulares).
