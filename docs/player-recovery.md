# Recuperação de reprodução sob demanda (pacote 7)

- O player da gravação tem navegação explícita para o trecho anterior e próximo, sem carregar antecipadamente outro bloco. A reprodução automática continua no fim natural do bloco.
- Em erro nativo de rede (MediaError 2) durante reprodução solicitada, faz uma tentativa adicional no mesmo intervalo e busca a posição interrompida. A API pode reutilizar a codificação persistente. O navegador pode precisar baixar bytes novamente; não é uma garantia de retomada HTTP exata.
- O limite de uma tentativa é por bloco; pausas intencionais, aba oculta, cancelamento e outros erros não disparam novas tentativas. Erros persistentes oferecem recuperação manual. Aplica-se também à conferência no carrinho.
- Não modifica preços, pagamento, retenção, servidor de gravação, armazenamento ou distribuição de mídia. Sem integração com nuvem ou pré-carregamento de blocos seguintes.
- Testes unitários cobrem a política de recuperação e o limite de posição. Ainda é necessário validar eventos nativos de mídia e reprodução no navegador real (especialmente iOS).
