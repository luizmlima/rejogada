# Estado do projeto — 01/01/2027

Piloto privado de uma arena com quatro quadras, ainda **não liberado comercialmente**. Desenvolvimento concluído; faltam a instalação desta versão e os testes com equipamentos reais. Histórico das etapas: [project-status-2026-12](historico/project-status-2026-12.md).

| | Situação |
|---|---|
| Produção | `12f6a5e`; esta versão ainda não foi instalada |
| Última medição física | `a1faca1`, 01/01/2027 ([resultados](desempenho.md)). Depois dela mudaram só a página após o pagamento, a limpeza e a instalação |
| Novas cobranças | bloqueadas |
| Compra real | uma, de R$ 2,50, em 29/12/2026, estornada pelo operador e confirmada no banco |

## Falta, em ordem

1. [Instalação](implantacao.md#atualizar-deploy), com reversão automática em caso de falha.
2. [Aprovação visual e funcional](homologacao.md#aprovação-visual-e-funcional); depois, merge na `main`.
3. O que depende de equipamento ou serviço real, no [roteiro](homologacao.md#equipamentos-e-serviços-reais):

| Depende de | O que confirmar |
|---|---|
| Câmeras | instalação, relógios, gravação por 72 h, HD externo, quedas de energia e rede; só depois, o [substream](configuracao.md#substream-desligado-até-a-homologação-com-câmeras) |
| Internet da arena | envio medido por cabo em horário de movimento, e a coluna correspondente em [configuracao.md](configuracao.md#banda-de-envio) |
| R2 | envio e leitura em uso normal, consumo da franquia depois de uma semana |
| Mercado Pago | itens listados em [pix-estados-e-erros.md](pix-estados-e-erros.md), bloqueio de downloads do pedido estornado, e estorno fora da janela ativa |
| Celulares | iPhone com Safari e Android: corte, reprodução, download e compartilhamento |
| Hora completa (R$ 50) | gravação real de uma hora, exportação nas duas qualidades, tamanho e download dentro de 2 h |

4. Decisões do responsável: termos, privacidade e uso de imagem, atendimento, licença do código e liberação comercial ([checklist](site-release.md)).

Intenções de Pix em revisão não devem ser apagadas nem liberadas sem confirmação do provedor.
