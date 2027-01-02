# Checklist de liberação — Rejogada

## Base para refinamento visual

- [ ] Revisar diff, rodar todos os testes Python, `npm test`, `npm run build` e Playwright isolado. Não usar credenciais de produção no ambiente de testes.
- [ ] Confirmar serviço API, admin, cloudflared; verificar `/api/checkout/config` com `test_payments=false`, `pix_production=true`, `pix_accept_new=false`, `pix_max_cents=250` enquanto piloto.
- [x] Operador realizou estorno e consulta local confirmou `refund_state=confirmed`; API confirmou novas cobranças bloqueadas.
- [ ] Confirmar por HTTP a revogação de novos downloads do pedido estornado. Não esperar que um URL R2 emitido antes seja revogado instantaneamente; prazo máximo 600s e nunca além da janela de entrega. Arquivo já baixado não pode ser recolhido.
- [ ] Conferir ausência de segredos, banco, mídia, dados pessoais e logs sensíveis no diff antes de commit. Não adicionar arquivos de /etc. Registrar pendências reais, sem afirmar aprovação comercial.

## Antes de lançar

A ordem das etapas está no [roadmap](project-status.md#roadmap-até-a-abertura).

- [ ] Validar instalação das quatro câmeras, relógios e substream contra original, qualidade de imagem, gravação prioritária, HD e reserva de disco. Testar estabilidade de 72h e recuperação controlada de rede/disco/reboot, sem afetar clientes.
- [ ] Medir internet real da arena, desempenho de prévias e exportação, fallback local e upload R2. Diagnosticar HTTP 503 com código de motivo; preservar limite térmico. Homologar carga real e hora completa. Verificar consumo acumulado R2 e regras de limpeza.
- [ ] Validar Safari/iPhone e Android físicos: recorte preciso, continuidade, busca, pausa, preço, recuperação em outro aparelho, download e compartilhamento. Checar CSP e responsividade.
- [ ] Verificar Pix real, autenticação webhook, idempotência, conciliação tardia, estornos (inclusive fora da janela ativa) e recuperação de pedidos. Testar reembolso automático real só com autorização explícita, em piloto controlado. Não alterar manualmente estados financeiros.
- [ ] Confirmar segurança de origem loopback, admin inacessível publicamente, R2 privado e apenas webhook como exceção Access durante piloto. Revisar exposição pública de API/docs, rate limits, abuse, segredos, atualizações e recuperação.
- [ ] Concluir os nove itens da [preparação operacional](preparacao-operacional.md).
- [ ] Aprovar termos e privacidade, uso de imagem (inclusive menores), atendimento e operação comercial com responsáveis. Só então remover proteção pública, manter administração privada, ajustar limite de homologação de R$2,50 e habilitar novas cobranças mediante aprovação.

As evidências atuais estão em docs/desempenho.md. Não substituir teste real por resultado sintético. Não usar `git reset --hard` nem apagar storage para resolver falhas.
