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

## Falta, em ordem

1. Encerrar o modo temporário de teste no servidor, antes da abertura.
2. O que depende de equipamento ou serviço real, no [roteiro](homologacao.md#equipamentos-e-serviços-reais):

| Depende de | O que confirmar |
|---|---|
| Câmeras | [qualidade e tamanho](homologacao.md#qualidade-e-tamanho) das prévias e dos vídeos comprados; instalação, relógios, gravação por 72 h, HD externo, quedas de energia e rede; só depois, o [substream](configuracao.md#substream-desligado-até-a-homologação-com-câmeras) |
| Internet da arena | envio medido por cabo em horário de movimento, e a coluna correspondente em [configuracao.md](configuracao.md#banda-de-envio) |
| R2 | envio e leitura em uso normal, consumo da franquia depois de uma semana |
| Mercado Pago | itens listados em [pix-estados-e-erros.md](pix-estados-e-erros.md), bloqueio de downloads do pedido estornado, e estorno fora da janela ativa |
| Celulares | iPhone com Safari e Android: corte, reprodução, download e compartilhamento |
| Hora completa (R$ 50) | gravação real de uma hora, exportação nas duas qualidades, tamanho e download dentro de 2 h |

3. Decisões do responsável: serviço de envio da [recuperação por e-mail](recuperacao-por-email.md) e seus registros DNS, endereço do Instagram, [termos, privacidade](termos-e-atendimento.md), identificação do fornecedor e uso de imagem e liberação comercial ([checklist](site-release.md)).

Intenções de Pix em revisão não devem ser apagadas nem liberadas sem confirmação do provedor.
