# Recuperação de compras por e-mail

O cliente toca em **Recuperar compra**, informa o e-mail usado no pagamento, digita o código de seis dígitos que recebe e vê as compras disponíveis. Sem cadastro e sem senha. No mesmo navegador nada disso é preciso: a compra reabre sozinha.

**Desligada por padrão.** Sem um serviço de envio configurado, a opção não aparece no site.

## O que o cliente vê

| Situação | Tela |
|---|---|
| Pronta | arquivos, horário final e tempo restante |
| Paga, na fila ou em preparo | estado atual; aparece sozinha quando fica pronta |
| Falha na preparação | aviso e situação do reembolso |
| Nenhuma, vencida ou inexistente | "Nenhum vídeo disponível", a mesma mensagem nos três casos |
| Pagamento ainda não confirmado | não aparece; surge depois da confirmação |

Recuperar não muda o prazo: as duas horas contam de quando o arquivo ficou pronto, pelo relógio do servidor.

Compras feitas **antes** desta versão não têm e-mail associado. Continuam abrindo no mesmo navegador e pelos links `#recuperar=` já guardados, que o site deixou de oferecer, mas ainda aceita.

## Como a compra é associada

O e-mail é o mesmo campo exigido pelo Mercado Pago; nada é perguntado a mais. Ao iniciar o pagamento, na mesma transação do banco, grava-se em `order_contacts` um **resumo com chave** (HMAC-SHA-256) do e-mail em minúsculas. O endereço não é guardado. A chave fica em `storage/config/recovery.key` (0600), fora do banco e das cópias dele; se ela se perder, os resumos existentes deixam de servir e só as compras novas voltam a ser encontradas.

O resumo é apagado quando a compra vence ou é reembolsada, dois dias depois se nunca foi paga, e em 30 dias em qualquer caso. Uma falha nessa associação é registrada, sem dados, e nunca impede o pagamento.

## Proteções

| Proteção | Valor |
|---|---|
| Código | 6 dígitos de gerador criptográfico, 5 minutos, um só uso |
| Guarda do código | só um resumo com chave, só em memória; reiniciar a API cancela todos |
| Tentativas por código | 5; a quinta errada o invalida |
| Novo código | 60 s entre pedidos e 5 por hora para o mesmo e-mail |
| Por conexão | 20 por hora, quando o túnel informa o endereço (`ARENA_TRUST_CLOUDFLARE=1`) |
| Mensagens por dia | 90; no máximo 40 para e-mails sem compra disponível, para que abuso não consuma a cota dos clientes |
| Rotas de recuperação, por minuto | 30 por endereço, 120 no total |
| Sessão | cookie `HttpOnly`, `SameSite=Strict`, restrito a `/api/recovery`, 1 hora, sem renovação |
| Download | cada consulta confere de novo dono, estado e prazo; os links são os mesmos, assinados por até 10 minutos |

Antes da confirmação, a resposta é igual para qualquer e-mail, e o envio ocorre à parte para o tempo de resposta também não revelar nada. Nenhum registro contém e-mail, código ou sessão.

**Limites conhecidos**

- Quem digita o e-mail errado no pagamento não recupera em outro aparelho, e quem controla o endereço digitado poderia ver a compra.
- Alguém que saiba o e-mail de um cliente pode gastar os cinco códigos da hora. O navegador da compra continua funcionando.
- Se as 40 mensagens para e-mails sem compra acabarem, esses endereços deixam de receber até a virada do dia (UTC), sem aviso na tela.
- Se o serviço aceitar a mensagem e ela não chegar, o site não sabe; a tela sugere conferir o spam e reenviar.

## Serviço de envio

Comparação de janeiro de 2027, por pesquisa. **Confirme os valores na página de cada serviço antes de contratar.**

| Serviço | Franquia grátis | Depois | Observações |
|---|---|---|---|
| **Resend (recomendado)** | 3.000 por mês, 100 por dia | US$ 20 por mês | API simples, sem dependência nova; registros DNS copiados do painel para o Cloudflare |
| Brevo | 300 por dia | cerca de US$ 9 por mês | marca do Brevo nas mensagens grátis; voltado a marketing |
| Mailtrap | 4.000 por mês, 150 por dia | — | alternativa equivalente |
| MailerSend | 500 por mês | — | pede cartão |
| Postmark | 100 por mês | — | boa entrega, franquia pequena |
| Amazon SES | nenhuma para contas novas | cerca de US$ 0,10 por mil | mais barato em volume, mais configuração: IAM e saída do modo restrito |
| Cloudflare Email Service | nenhuma para envio geral | a partir de US$ 5 por mês | em beta; exige Workers pago |

Recomendação: **Resend**. A franquia cobre com folga o uso esperado, e o limite interno de 90 mensagens por dia fica abaixo dos 100 do plano grátis, então não há como gerar cobrança. Trocar de serviço exige só outra classe em `backend/mailer.py`.

### Ativar (depende de aprovação do responsável)

1. Criar a conta no Resend e adicionar um subdomínio só para envio, como `mail.rejogada.com.br`, para não misturar com o domínio principal.
2. No DNS do Cloudflare, criar **exatamente** os registros que o painel mostrar: DKIM (TXT), SPF (TXT) e MX do retorno. Todos como "Somente DNS". Não alterar registros existentes; um domínio só pode ter um SPF.
3. Se não houver DMARC, começar com `v=DMARC1; p=none;` em `_dmarc` e endurecer depois de ver os relatórios.
4. Deixar desligado o rastreamento de aberturas e cliques.
5. Criar uma chave com permissão **só de envio**, limitada a esse domínio.
6. No servidor, criar `/etc/arena-replay/email.env` (root, 0600) com `sudoedit`. Nunca colocar a chave no Git nem em conversa:

```ini
ARENA_EMAIL_PROVIDER=resend
ARENA_EMAIL_API_KEY=a-chave-do-painel
ARENA_EMAIL_FROM=Rejogada <codigo@mail.rejogada.com.br>
```

7. Carregar o arquivo na API e reiniciar fora do horário de jogos:

```bash
printf '[Service]\nEnvironmentFile=/etc/arena-replay/email.env\n' | sudo tee /etc/systemd/system/arena-api.service.d/70-email.conf && sudo systemctl daemon-reload
```

Configuração errada é registrada e deixa só a recuperação desligada; o site continua no ar. Para desligar, `ARENA_EMAIL_PROVIDER=disabled`.

### Testar sem enviar nada

Com `ARENA_EMAIL_PROVIDER=test`, a última mensagem fica em `storage/.email-teste.txt` (0600). Esse modo é recusado quando o Pix real está configurado. Testes: `tests/test_email_recovery.py` e `infrastructure/playwright/recuperacao.py`.

## Privacidade (LGPD)

- **Finalidade:** gerar o Pix e devolver o acesso à compra, a pedido do próprio cliente. Não há uso para divulgação.
- **Dados guardados pela arena:** o resumo com chave descrito acima, pelo prazo acima. É pseudonimização, não anonimização: continua sendo dado pessoal.
- **Com terceiros:** Mercado Pago (pagamento) e o serviço de envio (endereço e mensagem, com transferência internacional). Ambos devem constar do texto de privacidade.
- **Pendente do responsável:** o texto de privacidade do site, com esses pontos e um canal de atendimento.
