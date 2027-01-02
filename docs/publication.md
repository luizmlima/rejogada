# Publicação do código e manutenção

O repositório contém o software completo, testes, exemplos de implantação e evidências sintéticas selecionadas. A configuração de uma instalação específica permanece no servidor. Não há necessidade de manter forks privados nem duas versões da aplicação.

O repositório já é **público**, com [todos os direitos reservados](../LICENSE).

## Verificações de publicação

Feitas na abertura do repositório. Repita as que se aplicarem quando entrarem arquivos, evidências ou histórico novos.

1. Manter o site de homologação protegido, o painel administrativo privado e novas cobranças reais desativadas. A exceção do webhook deve continuar limitada à rota autenticada pelo próprio backend.
2. Conferir o índice Git, inclusive arquivos novos. Comparar os valores exatos das credenciais atuais (R2 produção e teste, Pix e assinatura do webhook) com os arquivos indexados e o histórico local. Não passar segredos em argumentos de linha de comando, não imprimir os valores e não copiá-los para CI.
3. Rodar Gitleaks no índice e no histórico alcançável. Verificar também arquivos compactados, material privado, credenciais antigas, identificadores de contas, URLs assinadas, IPs/hostnames de câmeras, e-mails e registros reais. Scanners são complementares e não detectam tudo; revisar diffs, arquivos novos e histórico.
4. Preservar `docs/benchmarks/`: contém medições sintéticas, resultados negativos e limitações. Não publicar logs, capturas, bancos ou vídeos de clientes. Os caminhos, portas de loopback e nomes de usuário dos exemplos de instalação são convenções reproduzíveis, não credenciais nem autorização de acesso.
5. Fazer revisão de segurança do código, em especial autorização de downloads, validação de pagamentos, autenticação administrativa, exposição do origin e rate limiting. Resolver achados relevantes antes de expor a operação comercial. Código público não significa sistema pronto para lançamento.
6. Conferir branches, tags e histórico no servidor remoto; commits antigos podem ficar acessíveis ao tornar o repositório público. Revisar também releases, assets, issues, wiki e logs de Actions, se houver. A `LICENSE` reserva todos os direitos: tornar o código visível não autoriza o uso.
7. Manter ativas as proteções do GitHub em **Settings → Advanced Security**, sem contratar plano pago. Situação conferida em 02/01/2027:

| Recurso | Situação |
|---|---|
| Secret scanning e push protection | ativos |
| Alertas do Dependabot | ativos, nenhum aberto |
| Relato privado de vulnerabilidades | ativo |
| `main` protegida contra exclusão e force push | ativa |
| CodeQL | **não configurado**; [quando e como ativar](preparacao-operacional.md#4-codeql) |

## CI e mudanças futuras

- `secret-scan.yml` usa um runner hospedado pelo GitHub, checkout sem credenciais persistentes, token somente de leitura e Gitleaks fixado por digest, com saída redigida. Não usa segredos de produção, não instala dependências do projeto e não faz deploy. O contêiner do scanner não tem acesso à rede. Atualizações do digest devem ser revisadas separadamente.
- `dependabot.yml` monitora uv, npm e GitHub Actions; propostas são pull requests, não atualizações automáticas no Dell. Não fazer auto-merge de mudanças de dependências sem testes. O `boto3`, usado pelo R2, é dependência declarada em `pyproject.toml`, fixada em `uv.lock` e coberta por esse monitoramento.
- CodeQL **ainda não está ativo**. Será configurado pelo painel do GitHub (Default setup), sem workflow duplicado. Revisar os alertas antes de liberar o serviço; não incluir segredos ou runner self-hosted da arena no repositório público.
- A branch principal é protegida contra exclusão e force push. Trabalhar em branches para mudanças visuais. O deploy continua manual e separado da publicação do código.
- Não alterar arquivos de `/etc/arena-replay/` ao atualizar o Git. Não versionar configurações efetivas, dados, mídia, logs ou credenciais. O refinamento visual deve obedecer `CLAUDE.md`.

Documentação oficial: [segurança do GitHub](https://docs.github.com/en/code-security/getting-started/quickstart-for-securing-your-repository), [CodeQL](https://docs.github.com/en/code-security/how-tos/find-and-fix-code-vulnerabilities/configure-code-scanning/configure-code-scanning), [Dependabot](https://docs.github.com/en/code-security/concepts/supply-chain-security/about-the-dependabot-yml-file).
