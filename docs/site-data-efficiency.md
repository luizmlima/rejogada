# Pacote 6 — economia de dados e navegação no site

Incremental sobre o pacote 5. Sem alterar configuração, infraestrutura, preços,
retenção, arquivos comprados ou serviços de nuvem. Mantém o controle de acesso
existente, `Cache-Control: no-store` e o carregamento automático sob demanda.

- O catálogo aceita `compact=true` para juntar intervalos exatamente contíguos.
  O site usa essa opção. Lacunas e sobreposições não são preenchidas; a validação
  de compra e de prévia continua usando o catálogo original. A resposta legada
  sem o parâmetro não muda, inclusive para outros clientes da API.
- O seletor mantém a prévia aberta quando o novo instante está dentro dela.
  Arrastar o seletor pausa a reprodução sem requisitar outro vídeo; ao clicar
  em assistir, reposiciona o player existente se ele estiver utilizável. O
  navegador ainda pode requisitar bytes do próprio arquivo se precisar deles.
  O botão de seleção de uma jogada nesse instante altera somente os marcadores
  (30 segundos, limitados ao fim da gravação), sem baixar mídia.
- Editar os marcadores não ativa o modo de jogada. Somente o botão de
  reprodução da jogada limita o player ao recorte. A reprodução da gravação
  continua após o fim de cada bloco; o botão de continuar assistindo retorna
  ao modo de gravação sem exigir a seleção de outro intervalo.
- O polling de pedidos é suspenso quando a aba está oculta, cancela a consulta
  em curso e atualiza ao retornar. Há apenas uma consulta automática por vez.
  Pix pendente: 5 s; demais pagamentos pendentes: 15 s; processamento: 5 s;
  pronto: 60 s. As operações de pagamento e renovação de links não são repetidas
  pelo novo mecanismo. A expiração continua sendo validada no servidor.
- Testar no Dell após build: procurar um horário dentro de uma prévia aberta,
  verificar que não há novo POST de preview, continuar até o próximo bloco,
  consultar pedidos com a aba oculta e reaberta. Testar também lacunas de
  gravação e seleção de 30 s perto do fim da janela.

Não é HLS nem integração de armazenamento externo. A redução de requisições não
resolve por si só as restrições de distribuição de mídia do Cloudflare.
