# Segurança e divulgação responsável

O código da Rejogada é mantido para desenvolvimento e revisão técnica. A publicação do código não equivale à liberação comercial do serviço, nem autoriza testes contra uma instalação real.

## Relatar um problema

Utilize **Security → Report a vulnerability** neste repositório, quando a opção estiver habilitada. Não publique detalhes de vulnerabilidades exploráveis em issues, pull requests ou discussões. Se o canal privado estiver indisponível, solicite ao mantenedor um canal reservado sem expor os detalhes do problema.

Inclua a versão/commit afetado, impacto, condições de reprodução em ambiente local isolado e, se possível, uma correção proposta. Utilize apenas gravações sintéticas, dados fictícios, armazenamento de teste e pagamentos simulados. Não inclua segredos, URLs assinadas, dados pessoais ou arquivos de clientes. Não realize testes de carga ou financeiros em instalações reais sem autorização explícita.

## Controles de desenvolvimento

- Credenciais e configurações efetivas permanecem fora do Git. Arquivos `.example` são somente exemplos, não configurações de produção.
- Não disponibilizar originais, bancos de dados, logs brutos ou relatórios com dados de clientes.
- Usar ambiente e bucket de homologação isolados. Não copiar segredos da arena para CI ou agentes de código.
- Revisar resultados do Gitleaks, CodeQL e Dependabot. Um scanner sem alertas não constitui certificação de segurança.
- Se um segredo for exposto, revogá-lo e substituí-lo imediatamente; remover o arquivo ou mudar a visibilidade do repositório não desfaz cópias já realizadas.

Consulte [o checklist de publicação](docs/publication.md) e [o checklist de lançamento](docs/site-release.md). São processos distintos.
