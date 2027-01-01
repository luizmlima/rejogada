# Orientações para modificar a Rejogada

Objetivo desta fase: refinamento visual e melhorias finas de UX, preservando arquitetura e regras homologadas. Leia README.md, ARCHITECTURE.md e docs/project-status.md antes de editar. O índice é docs/README.md. Não considerar docs/historico/ e infrastructure/historico/ como estado vigente. Para revisar desempenho, leia docs/desempenho.md e docs/benchmarks/README.md; os JSON/CSV selecionados são evidência sintética, não autorização para alterar o backend. Não assumir que piloto = lançamento.

## Escopo autorizado de refinamento

Priorizar celular (QR opcional), clareza, identidade em português, tipografia, cores, contrastes, acessibilidade, espaçamentos, estados de carregamento/erro, animações discretas, responsividade desktop e aparência do painel. Preferir CSS, layout e componentes apresentacionais. Não reintroduzir excesso de botões ou campos separados de início/fim. Manter uma única experiência semelhante ao editor iPhone/WhatsApp, com duas alças, barra de navegação/buffer, preço e play.

## Invariantes

- Não alterar preços, regras de duração, horários, retenção, qualidade, marca-d'água, recuperação sem conta ou comportamento de Pix sem decisão explícita.
- Duração virtual, carregamento inicial de 30s, busca direta, buffer limitado, reprodução apenas do recorte. Não carregar a hora inteira, prévias individuais a cada movimento das alças, nem trocar o player MSE em cada bloco. Preservar fallback de navegador e acessibilidade dos controles.
- Não alterar backend, contrato de API, SQLite, FFmpeg, VAAPI, filas, limites de concorrência, R2, assinatura de URLs, idempotência, webhook, estornos, CSP ou autenticação do admin para simplificar a aparência. Se uma mudança funcional for necessária, separar a proposta e aguardar aprovação.
- Não criar contas de clientes. O e-mail do checkout é exigência do provedor, não cadastro. Nunca armazenar ou expor e-mail, códigos Pix, tokens, links assinados ou credenciais em logs/telemetria. Não pedir CPF sem requisito aprovado.
- Não publicar site, abrir Cloudflare Access, habilitar pagamentos, alterar serviços ou rodar testes com bucket/credenciais reais sem autorização. Não colocar segredos em Git. Não apagar banco, gravações ou pedidos pendentes.
- Uma única arena, quatro quadras. Sem arquitetura multi-arena, novas dependências ou serviços externos não solicitados.

## Fluxo de trabalho

1. Inspecionar arquivos e diff antes de editar; preservar alterações locais existentes. Não usar reset destrutivo. Criar mudanças pequenas, verificáveis.
2. Testar em mobile e desktop. Manter semântica dos controles, labels e testes Playwright; se alterar seletor, atualizar o teste mantendo a mesma cobertura, sem enfraquecê-lo.
3. Executar `.venv/bin/python -m pytest -q`, `(cd frontend && npm test && npm run build)` e `git diff --check`. Playwright isolado: `python infrastructure/playwright/homologar.py --optimized --encoder vaapi --speculative --report /tmp/rejogada-visual-<novo-id>`; sem R2 real/credenciais por padrão. Build prévio necessário. Nunca reutilizar o banco de produção.
4. Reportar arquivos alterados, testes efetivamente executados, limitações e capturas mobile/desktop. Não fazer commit ou push sem autorização do responsável. Validar em Safari/iPhone físico antes da abertura comercial.

## Pendências não são autorização para mudanças visuais destrutivas

A conciliação local do estorno real foi confirmada. Verificação HTTP de revogação, diagnóstico HTTP 503, testes físicos e autorização comercial continuam sob responsabilidade do operador. Não inventar resultado de testes nem declarar lançamento aprovado.

## Publicação e segurança

Siga `SECURITY.md` e `docs/publication.md`. Nunca solicite ou copie credenciais de produção para o Git, CI ou ferramentas de revisão. Mantenha os relatórios sintéticos e o código completo; não publique dados reais. As verificações de segurança do GitHub não realizam deploy nem autorizam cobranças.
