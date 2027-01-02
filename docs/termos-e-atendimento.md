# Termos, aceite e atendimento

> **Os dois documentos são versões preliminares.** Não foram revisados por advogado nem aprovados pelo responsável. Enquanto estiverem assim, o servidor recusa cobranças reais novas.

## Documentos

Os textos estão em `backend/legal_texts/termos.md` e `backend/legal_texts/privacidade.md`. O site os mostra em `/termos` e `/privacidade`, sem JavaScript, e oferece uma cópia para salvar.

Os Termos são uma página curta: preço, prazo de 2 horas, responsabilidade de baixar, recuperação por e-mail, atendimento e direitos do consumidor. A identificação do fornecedor tem um único lugar reservado, no fim, ainda vazio.

Cada documento é identificado por um código calculado do próprio texto. Mudar uma vírgula gera outro documento: ninguém é dado como tendo aceito o que não leu. Textos já aceitos ficam no banco e continuam abrindo em `/termos/CODIGO`, mesmo depois de uma versão nova.

## Aceite

- A caixa vem desmarcada em cada compra. Sem ela, o botão de pagar fica desativado.
- O navegador envia os códigos dos documentos em vigor. O servidor confere e grava, **na mesma transação que autoriza a cobrança**: pedido, versão e código dos dois documentos, data e horário (UTC). Tabela `order_acceptances`.
- Aceite ausente, incompleto ou de versão antiga recebe 428, e o provedor de pagamento não é chamado. O serviço de Pix confere o registro outra vez antes de cobrar.
- Repetir o pagamento de um pedido que já tem cobrança devolve a mesma cobrança, com o primeiro aceite.
- O cliente consulta e salva os termos aceitos em **Detalhes do pedido**. No painel, a versão aceita aparece nos detalhes do pedido.
- Compras anteriores a esta versão não têm registro de aceite.

## Atendimento

`/atendimento` recebe dúvida, reclamação, cancelamento e pedidos sobre dados ou imagem. Não pede e-mail nem telefone. O cliente recebe um protocolo na hora e lê a resposta na mesma página, no mesmo aparelho ou digitando o protocolo em outro. **Quem tem o protocolo lê a conversa.**

- O painel mostra as solicitações em **Pedidos** e avisa na Visão geral. Cada uma recebe uma resposta, que não pode ser alterada. O prazo informado ao cliente é de 5 dias.
- **Nada é cancelado ou reembolsado automaticamente.** O reembolso continua sendo feito no Mercado Pago, e a conciliação o reconhece.
- Ninguém é avisado fora do painel: **é preciso abri-lo todos os dias.**
- Limites contra abuso: 5 solicitações por hora por conexão e 200 por dia sem pedido vinculado. Um pedido confirmado tem espaço próprio, de até 5.

## Como tornar definitivo

1. Preencha os trechos `[A PREENCHER]` e resolva os `[A REVISAR PELO ADVOGADO]` nos dois arquivos.
2. Troque `versao` e mude `situacao: preliminar` para `situacao: definitivo`. O servidor não inicia com documento definitivo que ainda tenha `[A PREENCHER`.
3. Confirme que a recuperação por e-mail está ligada: os Termos a oferecem ([recuperacao-por-email.md](recuperacao-por-email.md)).
4. Ajuste `test_repository_documents_are_not_approved_by_accident`, que existe para essa troca não passar despercebida.
5. Instale como qualquer atualização.

## O que falta do responsável

- Nome empresarial, CNPJ ou CPF, endereço e contato. O Decreto 7.962/2013 exige isso em local de destaque.
- Revisão por advogado: se o texto curto basta (a versão longa, com desistência em 7 dias, uso da imagem e regras do site, está no histórico do Git, `2e9f0d9`), arrependimento em vídeo digital já baixado, base legal da filmagem e da oferta pública dos trechos, imagem de menores e de terceiros, transferência internacional.
- Prazo de guarda de pedidos, aceites e atendimentos.
- Aviso visível de filmagem nas quadras e regra para aulas e torneios infantis.
- Quem responde ao atendimento e quem faz os reembolsos.
