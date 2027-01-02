# Preparação operacional

Onze pendências que não são de programação. **Nenhuma está feita.** Cada uma diz quando e como resolver; a ordem geral está no [roadmap](project-status.md#roadmap-até-a-abertura). Os comandos são para o servidor, com o usuário `arena`.

| # | Item | Quando | Pronto quando |
|---|---|---|---|
| 1 | Segunda cópia dos backups e da chave | na instalação das câmeras; obrigatória antes do primeiro Pix real | cópia de hoje existe fora do servidor |
| 2 | Teste de restauração | logo depois do item 1, e a cada três meses | banco restaurado em pasta de teste, com a contagem conferida |
| 3 | Monitoramento externo | no dia em que o Cloudflare Access sair | um aviso de teste chegou ao celular |
| 4 | CodeQL | qualquer momento, antes da abertura | alertas revisados |
| 5 | Tamanho dos logs | antes do teste de 72 h | limites ativos e conferidos |
| 6 | Franquias e custos do R2 | alerta antes de ligar o R2; conferência após uma semana | uso real abaixo da franquia |
| 7 | Limite compartilhado no Wi-Fi | na homologação física, com câmeras gravando | 16 pessoas usam sem aviso de espera |
| 8 | Limite por pedido | depois dos testes com Pix real, antes de abrir | valor aprovado e conferido |
| 9 | Limpeza dos dados sintéticos | pelo menos sete dias antes de abrir | nenhuma gravação sintética no site |
| 10 | Resend | depois de aprovar o serviço e antes dos Termos definitivos | código recebido em Gmail, Outlook e iCloud |
| 11 | Volta após queda de energia | na instalação, e de novo nas 72 h | servidor e quatro câmeras voltam sem ninguém tocar |

## 1. Segunda cópia dos backups e da chave

**Situação:** a manutenção diária guarda 14 cópias verificadas em `storage/backups`, no mesmo SSD do banco. Se o SSD falhar, perdem-se os pedidos e as cópias.

**Como:**

- Copiar `storage/backups` todos os dias, depois da manutenção das 04h, para um computador ou disco **fora do servidor**. De preferência, outro computador busca os arquivos por SSH: assim, quem invadir o servidor não alcança a segunda cópia.
- Guardar em local cifrado e com acesso só do responsável. O banco não guarda o e-mail do comprador em texto aberto, mas tem pedidos, valores e mensagens do atendimento, nas quais o cliente pode ter escrito dados pessoais.
- Não trocar `ARENA_BACKUP_DIR` para isso: a opção **muda o lugar** da cópia, não cria uma segunda.
- Manter pelo menos 14 dias e conferir toda semana a data da mais recente.

**Chave de recuperação:** `storage/config/recovery.key` fica fora dos backups de propósito. Copie-a uma vez, cifrada e **em lugar diferente das cópias do banco**: juntas, permitem testar se um e-mail fez uma compra. Sem a chave, as compras existentes deixam de ser encontradas por e-mail em outro aparelho; pedidos e pagamentos não são afetados. Copie de novo só se ela for trocada.

A senha do painel e os arquivos de `/etc/arena-replay/` também ficam fora dos backups. Na perda do servidor, crie senha e credenciais novas; não os junte à cópia do banco.

## 2. Teste de restauração

Uma cópia só vale depois de restaurada. O ensaio usa a **segunda cópia** e uma pasta vazia, e não toca na produção. Execute em um computador com Linux e o projeto instalado, com acesso à cópia, trocando os dois caminhos:

```bash
mkdir -m 700 /CAMINHO/ensaio && ARENA_BACKUP_DIR=/CAMINHO/segunda-copia/backups .venv/bin/python -m recorder.backup --storage /CAMINHO/ensaio --list
```

```bash
ARENA_BACKUP_DIR=/CAMINHO/segunda-copia/backups .venv/bin/python -m recorder.backup --storage /CAMINHO/ensaio --restore-latest --apply
```

```bash
.venv/bin/python -c "import sqlite3,sys; d=sqlite3.connect('file:'+sys.argv[1]+'?mode=ro',uri=True); print(d.execute('PRAGMA integrity_check').fetchone(), d.execute('SELECT COUNT(*), MAX(created_at) FROM orders').fetchone())" /CAMINHO/ensaio/database/orders.sqlite3
```

O resultado deve ser `ok`, com a quantidade de pedidos e a data do último compatíveis com o painel. Anote a data do ensaio e apague a pasta.

**Nunca use `--storage` apontando para a produção neste ensaio.** Restaurar de verdade apaga pedidos e pagamentos posteriores à cópia: só com o banco danificado, serviços parados e conferência no Mercado Pago do que aconteceu depois dela.

Os comandos foram conferidos com um banco vazio de teste; falta o ensaio com a cópia real.

## 3. Monitoramento externo

**Situação:** os alertas aparecem só no painel. Se o servidor desligar, ninguém é avisado.

**Como:** usar um serviço gratuito de verificação de sites, escolhido e aprovado pelo responsável, apontado para `https://rejogada.com.br/api/health`, a cada 5 minutos, com aviso por e-mail ou aplicativo após duas falhas seguidas. Deve esperar resposta 200 com `"status":"ok"`, e não só uma página qualquer. Não precisa de senha, credencial nem dados de clientes.

Antes da abertura ele não serve: o Cloudflare Access responde no lugar do site, mesmo com o servidor desligado. Não abra exceção no Access só para isso.

Ele avisa sobre servidor, internet e túnel, **não sobre câmeras, disco ou pagamentos**. Para esses, a rotina é abrir o painel antes de cada abertura e uma vez durante os jogos.

Para testar, pare `arena-api` com a arena fechada e sem pedidos, espere o aviso e ligue de novo.

## 4. CodeQL

No GitHub: **Settings → Advanced Security → Code scanning → CodeQL analysis → Set up → Default**, com Python, JavaScript/TypeScript e Actions. É gratuito em repositório público, não usa o servidor e não altera código.

Revise cada alerta em **Security → Code scanning**: corrigir, ou dispensar com o motivo por escrito. Os de gravidade alta ou crítica precisam de decisão antes da abertura. Correções seguem o processo normal, com testes e aprovação. Depois, atualize a tabela de [publication.md](publication.md).

## 5. Tamanho dos logs

São dois lugares:

- **Serviços do Rejogada (journald).** O modelo `infrastructure/systemd/journald-arena.conf.example` limita a 500 MB e 14 dias. Vale para **o computador inteiro**, e aplicá-lo apaga registros mais antigos. Veja antes a configuração atual e o uso:

```bash
systemd-analyze cat-config systemd/journald.conf; journalctl --disk-usage
```

  Se nada conflitar, copie o modelo para `/etc/systemd/journald.conf.d/70-arena-replay.conf`, reinicie `systemd-journald` e confira o uso de novo.

- **MediaMTX (Docker).** O `docker-compose.yml` não define limite, e o padrão do Docker costuma não ter nenhum. Confira o tipo de registro em uso:

```bash
sudo docker inspect -f '{{.HostConfig.LogConfig}}' arena-replay-mediamtx
```

  Se for `json-file` sem `max-size`, a solução sugerida é 10 MB por arquivo e três arquivos. Muda o `docker-compose.yml` e recria o contêiner, então exige aprovação e arena fechada.

Câmera desligada gera muitas mensagens: confira o uso de novo ao fim das 72 h.

## 6. Franquias e custos do R2

**Situação:** o código limita o armazenamento a 9 GB de prévias e 1 GB de compras, igual à franquia de 10 GB-mês. As operações são **contadas, mas não têm teto**. Acima da franquia, a Cloudflare cobra. Com até 20 clientes por dia, a previsão é folgada: [estimativas, revisão do teto e valores recomendados](r2-consumo-e-limites.md).

**Antes de ligar o R2:**

- criar alerta de orçamento de US$ 1 e notificações de uso em 50% e 80% da franquia. São avisos, **não interrompem a cobrança**;
- usar o teto de 8 GB para prévias e 1 GB para compras;
- usar o bucket só para o Rejogada, sem outros na mesma conta: a franquia é da conta;
- criar a regra de segurança de 2 dias e o cancelamento de envios incompletos com 1 dia.

**Acompanhar** no painel da Cloudflare, comparando com a seção Nuvem R2 do painel, que é estimativa: todo dia na primeira semana, toda semana no primeiro mês e depois uma vez por mês.

| Uso projetado para o mês | O que fazer |
|---|---|
| até 70% da franquia | nada |
| 70% a 90% | descobrir a causa: público maior, compras longas ou repetição |
| acima de 90% | decidir com o responsável. `ARENA_R2_ENABLED=0` interrompe novos envios, mas a entrega passa toda para a internet da arena. Os arquivos que já estão no bucket dependem da regra de 2 dias para sair |

O armazenamento faturável deve ficar perto de 77% da franquia com prévias de 500 kbps, ou 63% com 400, já com as compras; para ele, o sinal de alerta é passar de 85%. Confira também, uma vez por mês, o uso do Resend, se ativado, e as taxas do Mercado Pago.

## 7. Limite compartilhado no Wi-Fi

**Situação:** os celulares no Wi-Fi da arena podem aparecer para o servidor com o mesmo endereço. O primeiro limite a apertar é o de lista e preço, de 60 consultas por minuto. Durante um jogo, cada página consulta a lista cerca de uma vez por minuto, além das duas consultas de uso normal: por cálculo, 16 pessoas somam perto de 48 e 20 chegam a 60. A tabela de [capacidade](capacidade-e-limites.md#quantas-pessoas-cabem) é anterior a essa atualização.

Com até 20 clientes por dia, a previsão é de poucas pessoas ao mesmo tempo ([estimativa](r2-consumo-e-limites.md#volume-considerado)). O teste confirma que há folga; não é preciso preparar o site para mais do que isso.

**Como:**

1. Confirmar `ARENA_TRUST_CLOUDFLARE=1` (`30-cloudflare-tunnel.conf`). Sem ele, todos os visitantes contam como um só.
2. Com uma partida sendo gravada, pôr de 8 a 16 celulares no mesmo Wi-Fi, por cinco minutos: trocar de quadra, recortar e ver o preço.
3. Anotar quantas pessoas havia e quem viu aviso de espera. Repetir com metade delas no 4G, para separar limite do site de limite da internet.

Se aparecer espera com até 16 pessoas, a proposta é rever **só** o limite de lista e preço por endereço, mantendo o total de 240 por minuto e os demais. Não mude antes da medição e sem aprovação.

## 8. Limite por pedido

**Situação:** `ARENA_MP_MAX_CENTS=250` recusa compras acima de R$ 2,50. É proteção da homologação.

**Como:**

1. Decidir a maior compra aceita. A hora completa custa R$ 50, então o mínimo é `5000`. Várias jogadas longas no mesmo pedido podem custar mais; o máximo aceito pelo código é R$ 1.000.
2. Lembrar que, acima do limite, o cliente lê "Limite de homologação". O valor deve cobrir qualquer compra que a arena queira vender.
3. Alterar só em `/etc/arena-replay/mercadopago.env`, com `sudoedit`, **mantendo `ARENA_MP_ACCEPT_NEW=0`**, e reiniciar a API sem pedidos em andamento.
4. Conferir `pix_max_cents` e `pix_accept_new=false`:

```bash
curl -fsS http://127.0.0.1:8000/api/checkout/config
```

Liberar as cobranças é outra decisão, tomada depois e por escrito. Os Termos preliminares continuam bloqueando mesmo que a opção seja ligada.

## 9. Limpeza dos dados sintéticos

Não apague nada à mão em `storage/`: a retenção normal resolve quase tudo.

1. Fazer uma cópia do banco e confirmar a segunda cópia (item 1).
2. Desligar a fonte das gravações sintéticas e confirmar que os quatro canais mostram as câmeras reais. O `demo_hour` não deve ser usado em produção.
3. Encerrar o modo de teste. Reiniciar o servidor remove o que está em `/run`. Conferir `test_payments=false`.
4. **Esperar.** As gravações sintéticas somem do site em 48 horas e do disco na primeira manutenção depois de sete dias. Manter o Cloudflare Access durante as 48 horas, para nenhuma ser vendida. Uma gravação presa a pedido pendente continua no disco: resolva o pedido, não o arquivo.
5. Conferir o que ainda sairia, sem apagar, e as quatro quadras no site:

```bash
.venv/bin/python -m recorder.storage_manager
```

6. Apagar `storage/.email-teste.txt`, se existir. É a caixa do teste de e-mail.
7. No R2, os arquivos do site expiram sozinhos. Esvaziar pelo painel da Cloudflare **só o bucket de homologação**, se houver um, conferindo o nome.
8. Quando a versão estiver aprovada, apagar as cópias antigas em `~/rejogada-implantacoes/` e `/etc/arena-replay-anterior/`, que contém credenciais. **Manter `~/rejogada-comparativo`**, usado para atualizar o servidor.

**Pedidos de teste ficam no banco.** O painel já os separa das vendas reais, e recriar o banco apagaria a compra real de dezembro e seu estorno. Não edite nem apague pedidos.

## 10. Resend

**Situação:** a recuperação por e-mail está pronta e desligada. Os Termos a prometem.

**Como:** seguir o [passo a passo](recuperacao-por-email.md#ativar-depende-de-aprovação-do-responsável), no plano grátis e **sem cadastrar cartão**. Mudanças no DNS e a criação da conta dependem de aprovação do responsável. Para 20 clientes por dia, a previsão vai de 60 a 1.200 mensagens por mês; o código para em 2.700 por mês e 90 por dia.

Depois, recuperar uma compra em outro aparelho com Gmail, Outlook e iCloud, e conferir o spam.

## 11. Volta após queda de energia

**Situação:** os serviços iniciam com o sistema e reiniciam após falha. Ligar o computador sozinho depende da BIOS e **não foi testado**.

**Como:**

1. Na BIOS, procurar a opção de ligar quando a energia voltar. Em notebook, a bateria segura quedas curtas; o teste precisa cobrir também a bateria esgotada.
2. Impedir a suspensão, inclusive com a tampa fechada.
3. Conferir se os serviços e o MediaMTX estão habilitados:

```bash
systemctl is-enabled arena-replay.target docker cloudflared
```

4. Com a arena fechada, gravando em teste, desligar a energia do servidor, das câmeras e da rede. Religar e não tocar em nada.
5. Conferir em até 10 minutos: painel, quatro quadras gravando, site e HD montado. Perde-se só o minuto em gravação.

Repetir durante um jogo, como previsto no [roteiro](homologacao.md#câmeras-e-gravação).
