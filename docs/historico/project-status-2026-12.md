# Estado do projeto — 30/12/2026

Piloto privado de uma arena com quatro quadras, ainda não liberado comercialmente.

## Implementado e evidências

- Catálogo móvel 48h, agenda 17h–00h úteis / 15h–00h fins de semana, originais sete dias. Editor virtual com recorte inicial 30s, preço proporcional R$5/min e hora completa R$50. Exportação original/social, marca-d'água, recuperação sem conta, prazo de entrega de duas horas.
- R2 real privado e cache móvel 24h homologados com relógio virtual e objetos sintéticos; acesso do dia anterior sob demanda. Playwright 4/4 nos cenários de editor mobile, compras desktop/mobile, admin em ambiente de teste.
- Benchmark sintético em Dell: 4/8/16 clientes, quatro main streams e quatro substreams simulados. Perfil equilibrado 16/4 concluiu 28 compras, média 3,03s após Pix, 3,96s de prévias, 3 erros 503 e 0/28 primeiros downloads de compras no R2. Status review_required. Não declarar que todos os testes de carga finais passaram.
- Integração Mercado Pago Orders real: credenciais, webhook protegido, simulação pelo provedor, primeira compra real de R$2,50 e arquivo de 30s íntegro confirmados. O operador realizou a devolução; consulta local confirmou `refund_state=confirmed`, pedido `failed` e `pix_accept_new=false`. O estado auxiliar `approved` é histórico e não autoriza novos links. Uma tentativa anterior permanece em revisão (`payment_hold=1`). O reembolso automático por falha foi testado com provedor simulado, não por falha real induzida.

## Robustez (fases 1 e 2, 30/12/2026)

- Sessões de gravação danificadas isoladas por sessão, com retenção própria; pedidos sem Pix expiram em 30 minutos; pedido criado somente em "Pagar com Pix"; resultados incertos de cobrança conciliados sem reinício; pagamentos notificados consultados primeiro; reembolsos pendentes escalados e visíveis no painel; cache de prévias com liberação segura; parada correta no fim do recorte. Ver pending-payment-expiry.md, maintenance.md e admin-dashboard.md.
- Resultados em 30/12/2026, em ambiente isolado: 525 testes Python e 120 testes JavaScript aprovados, build concluído, Playwright 4/4 (`mobile-player`, `desktop-compra`, `mobile-compra`, `desktop-admin`) e cenário adicional de compra com Pix em um toque (`checkout_pix.py`) aprovado. O total JavaScript era 128 e diminuiu com a remoção de testes de funções sem uso.
- Validado apenas com testes automatizados, provedor simulado, mídia sintética e codificação por CPU. Não substitui a homologação física nem um novo teste com Pix real.
- **Bloqueio comercial:** a compra da hora completa (R$ 50) permanece disponível no código, mas exige homologação antes do lançamento: gravação real de uma hora, exportação nas duas qualidades via VAAPI, tempo de preparo, tamanho do arquivo diante da cota de pedidos no R2, download em celular pela rede da arena dentro das duas horas e reembolso em caso de falha.

## Interface (fases 3, 4 e 5, 30/12/2026)

- Celular em três etapas (Encontrar, Cortar, Pagar), com o gesto de voltar do sistema; tela escura para vídeo e corte, clara para compra. Alças com área de toque de 44 px, horário ampliado durante o arraste e barra fina para percorrer a hora. No celular, nenhum vídeo é pedido antes da escolha do horário; trocar de etapa não baixa nada de novo.
- Compra com opções de entrega recolhidas (padrões inalterados), "Copiar código Pix" como ação principal, QR Code aberto no desktop e recolhido no celular. Download com um botão "Salvar vídeo"; alternativas em "Problemas para baixar?"; links temporários renovados automaticamente com a página visível. "Meus vídeos" tem tela própria.
- Sugestão da hora completa quando os cortes ultrapassam R$ 50 e cabem na mesma hora gravada; nunca aplicada sem toque do cliente. Preços inalterados.
- Desktop com editor amplo, compra fixa à direita e atalhos: espaço (reproduzir), setas (navegar), I e O (início e fim).
- Painel: "Precisa de atenção" primeiro, quadras, vendas de hoje (consulta existente, no máximo uma por minuto na atualização automática), métricas técnicas recolhidas. Gravador desligado fora do horário não aparece como falha.
- Backend, contrato da API e CSP não foram alterados. Pausar logo após reproduzir deixou de exibir um erro falso de prévia.
- Resultados em ambiente isolado: 525 testes Python, 122 testes JavaScript, build, Playwright 4/4, `checkout_pix.py` e `interface.py` aprovados. `multiplas.py` aprovado em celular e desktop: três recortes por pedido, três formas de entrega, duas qualidades e 16 arquivos conferidos; mesmas 5 prévias da versão anterior (`a2ffd55`) para as mesmas ações. Safari/iPhone, Android, compartilhamento nativo e vibração físicos não foram testados.

## Refinamento visual final (30/12/2026)

- Abertura sem nada selecionado: o editor abria com um recorte de 30 s (R$ 2,50) já marcado e o carrinho ficava salvo no aparelho entre visitas. Agora o recorte de 30 s começa em "Começar recorte" e só entra na compra em "Adicionar jogada". O carrinho vale para a sessão da aba e resiste a recarregar; seleções antigas salvas são descartadas. Pedidos, links e códigos de recuperação continuam no aparelho.
- Sem recorte ativo, cada toque em reproduzir avançava no máximo 30 s. Comportamento corrigido na etapa seguinte.
- Marca, tipografia de títulos (recorte da Archivo, licença SIL OFL, 7,8 KB servidos pelo próprio site), cards das quadras, régua e alças do editor, compra, download, estados vazios e de carregamento e painel. No desktop a partir de 1280 px, quadras e horários ocupam uma coluna própria.
- Backend Python, API, preços, Pix e CSP não foram alterados. No painel, somente HTML da marca e CSS.
- Resultados em ambiente isolado: 525 testes Python, 125 testes JavaScript, build, Playwright 4/4, `checkout_pix.py`, `interface.py` (inclui sessão nova) e `multiplas.py` em celular e desktop. Mesmas 5 prévias de antes para as mesmas ações de carrinho. Aparelhos físicos e VAAPI não foram testados.

## Painel administrativo e reprodução contínua (30/12/2026)

- **Correção:** o refinamento anterior parava o vídeo a cada 30 s quando não havia recorte ativo. Agora um único toque reproduz a gravação, e os próximos blocos carregam sozinhos. Continuam valendo os 30 s iniciais, o buffer de 60 a 90 s à frente, a pausa sem novas buscas e a reprodução restrita ao recorte quando ele existe. Quem deixar o vídeo tocando consome banda enquanto assiste, como antes daquele refinamento.
- Painel em seis seções: Visão geral, Vendas, Pedidos, Operação, Nuvem R2 e Configurações. Dados, origem e limites de cada indicador em admin-dashboard.md.
- Dois endpoints novos, protegidos pela mesma sessão: `sales` e `monitoring`, consultados no máximo uma vez por minuto na atualização automática e só com a seção aberta. Nenhuma consulta nova ao R2 ou ao Mercado Pago.
- A API passou a gravar contadores diários agregados (`storage/.usage.json`) e o serviço de manutenção, um sinal de vida (`storage/.maintenance-health.json`). Codificação, filas, limites, R2, Pix, preços, CSP e autenticação não mudaram de comportamento.
- Não disponíveis, e assim indicados no painel: tarifas e receita líquida, recusas como estado próprio, volume baixado diretamente do R2.
- Resultados em ambiente isolado, com dados sintéticos e codificação por CPU: 541 testes Python, 125 testes JavaScript, build, Playwright 4/4, `checkout_pix.py`, `interface.py` (um toque cruza quatro limites de 30 s), `painel.py` e `multiplas.py` em celular e desktop. Temperatura, VAAPI, câmeras e R2 reais precisam ser conferidos no servidor da arena.

## Alças, miniaturas e gravações antigas (31/12/2026)

- Mover uma alça mostra o ponto no próprio player, pausado. Dentro do trecho carregado nada é pedido; fora dele, um bloco de 30 s somente ao soltar a alça. A extração de quadros individuais, testada antes, foi removida.
- Miniaturas estáticas na faixa de corte: uma tira WebP de 5 a 11 KB para cada 2 minutos, gerada uma vez com prioridade mínima, guardada no servidor por 48 h e fora do R2. O editor funciona sem elas.
- **Correção de defeito anterior:** a hora que completava 48 h tinha divisão de blocos própria para cada visitante e podia abrir com erro. Ver gravacoes-24-48h.md.
- Aviso discreto em gravações com mais de 24 h e nas duas últimas horas antes das 48 h.
- Preços, Pix, retenção, limites de concorrência, 3 Mbps por fluxo e CSP não mudaram.
- Tolerância de 15 minutos após as 48 h para quem já editava, validada no servidor e não renovável (gravacoes-24-48h.md).
- Sobrecarga: fila de prévias por ordem de chegada, desistência libera o lugar, e a página espera até 2 minutos avisando o cliente (capacidade-e-limites.md).
- Prévias locais guardadas por 48 h, aprovadas em 31/12/2026. O R2 continua com 24 h (gravacoes-24-48h.md).
- Medições e roteiro para o servidor físico em benchmarks/editor-alcas/README.md. Resultados de nuvem são preliminares.
- **Ajustes posteriores a `61915a3`** (cache de 48 h, carga só ao soltar a alça, descarte de pedidos obsoletos e prazo do benchmark): somente revisão estática. Testes, Playwright e benchmarks serão executados pelo responsável no servidor físico, conforme homologacao-fisica.md.
- Resultados do commit `61915a3`, em 31/12/2026, em ambiente isolado: 586 testes Python (18 deles simulam falhas do script do servidor físico), 145 testes JavaScript, build, 11 execuções Playwright e `antigas.py` aprovados. Metas de exportação e de CPU **não** atingidas na nuvem; dependem do servidor físico.

## Benchmark físico rápido (31/12/2026)

- `cf07a7f` contra `12f6a5e` no servidor da arena: exportação, abertura, CPU e gravação dentro das metas. Análise, auditoria da GPU e correções em [benchmarks/fisico-2026-12-31](../benchmarks/fisico-2026-12-31/README.md).
- Correção no player: pausar não descarta mais o bloco que já está chegando.
- Correção de regressão do `cf07a7f`: ajustar a alça pelo teclado pedia um bloco a cada toque. Agora só quando os toques param por 0,3 s.
- Etapa A aprovada no servidor físico, conforme o operador. Falta a bateria condensada de [homologacao-fisica.md](homologacao-fisica.md), que reúne as etapas B e C.

## Pagamentos e painel: estados e erros completos (31/12/2026)

- Todos os estados e erros documentados pelo Mercado Pago têm tratamento definido, com pausas e intervalos progressivos. Ver [pix-estados-e-erros.md](../pix-estados-e-erros.md).
- Painel: "Consultar pagamento", situação do pagamento em cada pedido e alerta de credencial, limite ou queda do provedor.
- Cliente: um Pix recusado ou não criado informa que nada foi cobrado.
- Resultados em ambiente isolado, com provedor simulado: 372 testes Python ligados a pagamento, painel, pedidos e manutenção; 145 testes JavaScript; `painel.py` e `checkout_pix.py` aprovados. Nenhuma cobrança ou reembolso real.
- Falta confirmar com a API real os itens listados naquele documento. Sem mudanças em player, miniaturas, vídeo, cache, limites ou scripts do benchmark.

## Desempenho após a bateria condensada (31/12/2026)

- Com 4 e 8 pessoas não há regressão. Com 16, a versão atual concluiu mais visitas que a referência, mas a fila de vídeo ainda causa esperas longas. Ver [desempenho-2026-12-31.md](desempenho-2026-12-31.md).
- Correções: fila por bloco, espera por vaga de transferência, bloco comum nos saltos. Decisões do responsável em 31/12: preparo das 48 h aprovado; par de blocos, prioridade, segunda prévia e teto de 28 + 8 Mbps em homologação, por opção ([otimizacoes-experimentais.md](otimizacoes-experimentais.md)). Nada instalado no servidor.
- Os ganhos ainda não foram medidos no servidor físico: rodar as etapas curtas de [homologacao-fisica.md](homologacao-fisica.md).

## Pendências

- Confirmar bloqueio HTTP de novos downloads do pedido estornado, e configuração efetiva de duas lanes. Gate de novas cobranças e conciliação local confirmados. Intenções de Pix falhas/ambíguas em revisão não devem ser apagadas nem liberadas sem confirmação do provedor.
- Diagnóstico dos três HTTP 503 (instrumentação do benchmark, causa não recuperável dos registros antigos). Medir WAN e revisar necessidade de aumentar upload na arena; não prometer 90% dos primeiros downloads via R2 no perfil de 5 Mbps de compras.
- Homologar câmeras e substream, HD externo, Android/iPhone físicos, teste de 72h, falhas de rede/disco/reboot e compra de hora completa. Validar recuperação real e operação administrativa de estornos, inclusive fora da janela ativa.
- Privacidade/LGPD, imagem e menores, termos, informação ao cliente, suporte, custos e política de acesso público. Manter Cloudflare Access e admin privado até aprovação explícita. Documentação e refinamento visual não substituem os gates comerciais.

Ver ARCHITECTURE.md, CLAUDE.md, docs/site-release.md, docs/homologacao-2026-12-29.md e docs/benchmarks/README.md.
