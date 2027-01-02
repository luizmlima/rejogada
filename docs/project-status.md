# Estado do projeto — 02/01/2027

Piloto privado de uma arena com quatro quadras, ainda **não liberado comercialmente**. Interface aprovada pelo responsável; faltam os testes com equipamentos reais. Histórico das etapas: [project-status-2026-12](historico/project-status-2026-12.md).

| | Situação |
|---|---|
| Branch oficial | `main`: é dela que o servidor é atualizado |
| Produção | `dbbb95c`, instalada pelo operador e aprovada em testes funcionais e visuais em 02/01/2027. Depois dela mudaram só documentos |
| Última medição física | `a1faca1`, 01/01/2027 ([resultados](desempenho.md)). Depois dela, no processamento de vídeo, mudou só a compressão da compra em alta qualidade: [QP 28, medido na GPU do servidor](benchmarks/qualidade-2027-01-02/README.md) |
| Funcionalidades | fase encerrada; o foco é operação, homologação física, segurança e lançamento |
| Repositório | público, para portfólio e demonstração técnica, com [todos os direitos reservados](../LICENSE); `main` protegida contra exclusão e force push |
| Novas cobranças | bloqueadas, também porque os Termos e a Política são preliminares |
| Compra real | uma, de R$ 2,50, em 29/12/2026, estornada pelo operador e confirmada no banco |

## Roadmap até a abertura

A [revisão final](#revisão-final) não encontrou problema crítico. Nada abaixo está feito, salvo indicação. O **como** de cada item operacional está em [preparacao-operacional.md](preparacao-operacional.md); os testes, em [homologacao.md](homologacao.md#equipamentos-e-serviços-reais).

Volume previsto no início: **até 20 clientes por dia**, somadas as quatro quadras, além de visitantes que não compram. Não há necessidade de ampliar limites nem infraestrutura.

### 1. Serviços externos

Próxima etapa. Pode começar sem as câmeras, com o site protegido e sem pagamentos reais.

| Pendência | Como |
|---|---|
| R2: teto de 8 GB + 1 GB, regras do bucket e alertas de cobrança | [configurar](r2-consumo-e-limites.md#configurar-no-r2) |
| Resend, se aprovado, sem cartão | [item 10](preparacao-operacional.md#10-resend) |
| CodeQL | [item 4](preparacao-operacional.md#4-codeql) |
| Segunda cópia dos backups, chave guardada à parte e restauração com a cópia real | [itens 1 e 2](preparacao-operacional.md#1-segunda-cópia-dos-backups-e-da-chave) |
| Limite dos logs, inclusive MediaMTX e Docker | [item 5](preparacao-operacional.md#5-tamanho-dos-logs) |

### 2. Ao instalar as câmeras

| Pendência | Risco que evita |
|---|---|
| Configurar `court01` a `court04` no MediaMTX com os endereços reais, guardando as senhas fora do Git, e documentar o passo a passo | o repositório ainda não traz essa configuração |
| Câmeras em H.264, com endereço fixo e relógio sincronizado | horários errados; outro formato não foi testado |
| HD externo por UUID. A 4 a 6 Mbps por câmera, 7 dias ocupam cerca de 380 a 570 GB (cálculo) | com menos de 30 GB livres, a gravação para |
| [Servidor que liga sozinho após queda de energia](preparacao-operacional.md#11-volta-após-queda-de-energia) e não suspende; nobreak recomendável | noite sem gravação |

### 3. Homologação física

| Pendência | O que confirmar |
|---|---|
| Gravação nas quatro câmeras | um dia inteiro, jogos à noite, [qualidade e tamanho](homologacao.md#qualidade-e-tamanho), 72 h seguidas, quedas de energia, rede e câmera |
| Internet da arena | envio medido por cabo em horário de movimento. Os [limites de banda](configuracao.md#banda-de-envio) supõem 50 Mbps, ainda não medidos |
| [Wi-Fi compartilhado](preparacao-operacional.md#7-limite-compartilhado-no-wi-fi) | por cálculo, perto de 20 pessoas **ao mesmo tempo** atingem o limite por endereço; o esperado é bem menos |
| Espera com trechos não preparados | com 16 pessoas, mediana de 13,5 s na [última medição](desempenho.md) |
| [R2 e seus custos](preparacao-operacional.md#6-franquias-e-custos-do-r2) | uma semana de uso normal, comparada à [estimativa](r2-consumo-e-limites.md) |
| Prévia de 400 kbps | aprovação na tela do celular, sobretudo à noite; depois, mudar só a configuração |
| Celulares | iPhone com Safari e Android: corte, reprodução, download e compartilhamento |
| Hora completa (R$ 50) | exportação nas duas qualidades e download dentro de 2 h. Acima de 1 GB não cabe no espaço de compras do R2 e sai pelo servidor: cerca de 37 min a 6,2 Mbps |

Só depois disso, avaliar o [substream](configuracao.md#substream-desligado-até-a-homologação-com-câmeras).

### 4. Decisões do responsável

| Pendência | Observação |
|---|---|
| [Termos e Política](termos-e-atendimento.md#o-que-falta-do-responsável) revistos por advogado, com identificação do fornecedor | enquanto forem preliminares, cobranças novas são recusadas |
| Uso de imagem, menores e aviso de filmagem nas quadras | com o advogado |
| Prazo de guarda de pedidos, aceites e atendimentos | hoje não há exclusão |
| [Recuperação por e-mail](recuperacao-por-email.md): ativar ou retirar dos Termos | os Termos a prometem e ela está desligada |
| Endereço do Instagram | opcional; sem ele, nada aparece no site |
| Quem abre o painel todos os dias e quem responde ao atendimento | não há aviso fora do painel |

### 5. Preparação da abertura

Nesta ordem, com o site ainda protegido pelo Cloudflare Access:

1. Encerrar o modo temporário de teste no servidor e conferir `test_payments=false`.
2. [Limpar os dados sintéticos](preparacao-operacional.md#9-limpeza-dos-dados-sintéticos).
3. Testar com Pix real, com autorização: compra com o navegador fechado, Pix não pago, estorno bloqueando novos downloads, estorno fora da janela de 2 h e os itens de [pix-estados-e-erros.md](pix-estados-e-erros.md#depende-da-api-real).
4. [Rever o limite por pedido](preparacao-operacional.md#8-limite-por-pedido), hoje de R$ 2,50.
5. Confirmar o R2 ligado. Os termos da Cloudflare permitem limitar contas que servem vídeo pela CDN sem um serviço próprio para isso, como o R2. A entrega de reserva, pelo servidor, também passa pela Cloudflare; **falta confirmar como a regra se aplica ao túnel**.
6. Concluir o [checklist de liberação](site-release.md) e autorizar as cobranças.
7. Abrir o site, mantendo o painel privado, e ligar o [monitoramento externo](preparacao-operacional.md#3-monitoramento-externo).

### 6. Depois da abertura

Trocar as suposições da [estimativa de consumo](r2-consumo-e-limites.md#volume-considerado) pelos números do primeiro mês. As [proteções que faltam no código](r2-consumo-e-limites.md#proteções-que-faltam-no-código) do R2 só devem ser feitas se o sinal descrito aparecer.

Sem urgência: remover `pydantic-settings`, dependência sem uso, e avaliar as propostas abertas do Dependabot, uma por vez e com testes.

Intenções de Pix em revisão não devem ser apagadas nem liberadas sem confirmação do provedor.

## Revisão final

Diagnóstico de 02/01/2027 sobre `430d9b2`, aprovado pelo responsável. Foi leitura de código, documentos e resultados anteriores, **sem acesso ao servidor e sem novos testes**. Nenhum problema crítico comprovado. Pagamentos, retomada após reinício, retenção e isolamento do painel não tiveram ressalva relevante no código; o comportamento com câmeras, disco, energia e Pix reais ainda depende da homologação.
