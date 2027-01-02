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
| Novo código | 60 s entre pedidos; 5 por hora e 10 por 24 h para o mesmo e-mail, no máximo 3 por hora pedidos pela mesma conexão |
| Por conexão | 20 por hora, quando o túnel informa o endereço (`ARENA_TRUST_CLOUDFLARE=1`) |
| Mensagens por dia | 90. No máximo 40 para e-mails sem compra disponível, e as 25 últimas só para quem ainda não recebeu nenhuma |
| Mensagens por mês | 2.700 |
| Contagem | em `storage/config/email-uso.json`, só números; sobrevive a reinícios. Se não puder ser lida ou gravada, nada é enviado |
| Rotas de recuperação, por minuto | 30 por endereço, 120 no total |
| Sessão | cookie `HttpOnly`, `SameSite=Strict`, restrito a `/api/recovery`, 1 hora, sem renovação |
| Download | cada consulta confere de novo dono, estado e prazo; os links são assinados por até 10 minutos e deixam de valer no fim das duas horas. Quem receber um link dentro desses minutos consegue baixar |

Antes da confirmação, a resposta é igual para qualquer e-mail, e o envio ocorre à parte para o tempo de resposta também não revelar nada. Nenhum registro contém e-mail, código ou sessão.

**Limites conhecidos**

- O pagamento sugere a correção de erros comuns no provedor (`gmial.com`), sem bloquear ninguém, e a tela de preparo mostra o endereço usado. Um erro no nome antes do `@` não é percebido: a compra não abre em outro aparelho, e quem controla o endereço digitado poderia vê-la.
- Uma conexão sozinha gasta no máximo 3 dos 5 códigos por hora de um cliente. Várias conexões juntas ainda conseguem esgotá-los. O navegador da compra continua funcionando.
- Para esgotar a reserva dos clientes seria preciso uma compra paga para cada mensagem das últimas 25 do dia.
- Sem `ARENA_TRUST_CLOUDFLARE=1`, os limites por conexão não se aplicam.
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

Escolhido: **Resend**, no plano grátis, ainda não contratado. Os limites internos de 90 por dia (UTC, como o do Resend) e 2.700 por mês ficam abaixo da franquia e valem mesmo com reinícios. Segundo as fontes consultadas, o plano grátis não cobra excedente: recusa o envio. A garantia final é não cadastrar cartão nem mudar de plano. Trocar de serviço exige só outra classe em `backend/mailer.py`.

### Ativar (depende de aprovação do responsável)

Só depois de validar com a caixa de teste. Os nomes dos botões podem mudar; o que importa é o valor mostrado no painel.

**1. Conta.** Crie em [resend.com](https://resend.com) com um e-mail da arena e ative a verificação em duas etapas. Fique no plano **Free**, sem cadastrar cartão.

**2. Domínio.** Em *Domains → Add Domain*, informe `mail.rejogada.com.br`, só para envio, e escolha a região São Paulo (`sa-east-1`), se disponível. Não ative o recebimento (*receiving*): mensagens recebidas gastam a mesma franquia. Deixe o rastreamento de aberturas e cliques desligado.

**3. DNS no Cloudflare.** Prefira copiar à mão em vez de *Sign in to Cloudflare*, para ver cada registro. Em *rejogada.com.br → DNS → Records → Add record*, crie os que o Resend mostrar. Com o subdomínio acima, devem ser estes:

| Tipo | Nome | Conteúdo |
|---|---|---|
| MX | `send.mail` | o servidor mostrado no painel, prioridade 10 |
| TXT | `send.mail` | o SPF mostrado no painel (`v=spf1 … ~all`) |
| TXT | `resend._domainkey.mail` | a chave DKIM, copiada inteira |
| TXT | `_dmarc.mail` | `v=DMARC1; p=none;` |

Não altere nem apague registros existentes. Se já houver algum com o mesmo nome, pare e confira antes. Esses registros não mudam o site, o túnel nem o Cloudflare Access.

**4. Verificação.** No Resend, clique em *Verify DNS Records* e espere aparecer *Verified*. Pode levar de minutos a algumas horas.

**5. Chave.** Em *API Keys → Create API Key*, permissão **Sending access**, domínio **mail.rejogada.com.br**. Ela aparece uma vez só. Não a coloque em conversa, e-mail, captura de tela ou Git.

**6. Guardar no servidor.** O primeiro comando cria o arquivo protegido; o segundo abre o editor, para a chave não ficar no histórico do terminal:

```bash
sudo test -e /etc/arena-replay/email.env || sudo install -m 0600 -o root -g root /dev/null /etc/arena-replay/email.env
```

```bash
sudoedit /etc/arena-replay/email.env
```

Conteúdo:

```ini
ARENA_EMAIL_PROVIDER=resend
ARENA_EMAIL_API_KEY=a-chave-do-painel
ARENA_EMAIL_FROM=Rejogada <codigo@mail.rejogada.com.br>
```

**7. Carregar.** Fora do horário de jogos e sem pedidos em andamento. Se o modo temporário de aprovação estiver ligado com `ARENA_EMAIL_PROVIDER=test`, ele prevalece: retire essa linha antes.

```bash
printf '[Service]\nEnvironmentFile=/etc/arena-replay/email.env\n' | sudo tee /etc/systemd/system/arena-api.service.d/70-email.conf && sudo systemctl daemon-reload && sudo systemctl restart arena-api
```

**8. Testar o recebimento.**

1. `curl -fsS http://127.0.0.1:8000/api/site` deve mostrar `"recovery":true`.
2. Faça uma compra simulada com um e-mail seu e recupere-a em outro aparelho. Repita com Gmail, Outlook e iCloud.
3. Confira tempo de chegada, pasta de spam e, em *Mostrar original* no Gmail, `SPF`, `DKIM` e `DMARC` como `PASS`.
4. Em caso de falha, veja `sudo journalctl -u arena-api -n 50 --no-pager`. Aparece só o código HTTP: 401 ou 403 indicam chave ou domínio; 429, limite.

Configuração errada é registrada e deixa só a recuperação desligada; o site continua no ar. Para desligar, `ARENA_EMAIL_PROVIDER=disabled`. Se a chave vazar, apague-a no painel do Resend e crie outra.

### Testar sem enviar nada

Com `ARENA_EMAIL_PROVIDER=test`, a última mensagem fica em `storage/.email-teste.txt` (0600). Esse modo é recusado quando o Pix real está configurado. Testes: `tests/test_email_recovery.py` e `infrastructure/playwright/recuperacao.py`.

## Privacidade (LGPD)

O site tem um aviso curto em **Privacidade**, no rodapé e ao lado do campo de e-mail da compra. Ele descreve só o que o sistema faz; **mudou o tratamento, mude `frontend/src/Privacy.tsx`**.

- **Responsável:** aparece no aviso quando `ARENA_PRIVACY_CONTROLLER` traz nome ou razão social e CNPJ.
- **Finalidade do e-mail:** gerar o Pix e devolver o acesso à compra, a pedido do cliente. Não há divulgação.
- **Guardado pela arena:** o resumo com chave, pelo prazo acima. É pseudonimização, não anonimização: continua sendo dado pessoal. O registro do pedido (data, trecho, valor e situação) permanece, sem prazo de exclusão.
- **Com terceiros:** Mercado Pago e o serviço de envio (endereço e mensagem, com possível transferência internacional). O Cloudflare transporta o acesso ao site.
- **Imagem:** quem joga é filmado. Isso exige aviso visível na arena, e menores de idade pedem cuidado próprio. O aviso do site não substitui isso.

**Pendente do responsável:** revisão por advogado, identificação do responsável, canal para pedidos dos titulares, prazo de guarda dos registros de venda e sinalização nas quadras.
