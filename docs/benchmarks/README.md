# Medições de desempenho

Leitura rápida: [docs/desempenho.md](../desempenho.md). Aqui ficam o roteiro atual e os dados de todas as medições, inclusive as que deram errado. Tudo é sintético; nada disso é medição comercial com câmeras reais.

## Medir

Somente no servidor da arena, em um clone separado. Preparo do clone e do notebook em [implantacao.md](../implantacao.md#validação-física-curta).

| Modo | Duração | Quando usar |
|---|---|---|
| `rapido` | cerca de 30 min | depois de uma mudança em vídeo, filas ou banda |
| `cenario NOME` | de 5 a 20 min | uma dúvida específica |
| `completo` | 2 h ou mais | troca de computador ou de arquitetura |

```bash
bash infrastructure/benchmarks/benchmark.sh rapido --allow-interrupt --navegador ws://127.0.0.1:3333/
```

Cenários: `compras`, `banda`, `recuperacao`, `preparo`, `capacidade`, `8-frio`, `16-frio`, `16-parcial`, `16-preparado`, `16-extremo` e `r2`. O último usa o R2 real, só no bucket de homologação vazio.

- Recusa iniciar com câmera gravando, pedido aberto ou download no prazo de 2 horas.
- Um vigia independente religa os serviços ao terminar, falhar, ser interrompido ou chegar ao prazo (14:00, ou `--devolver-ate HH:MM`).
- Fora da janela de 00:15 a 13:30, só com a arena fechada: `--manutencao-excepcional AAAA-MM-DD --arena-fechada --devolver-ate HH:MM`. **Nada é gravado durante o teste.**
- Se parar no meio, o relatório sai com o que terminou e diz o que não foi medido.
- Compara sempre com a versão homologada em 31/12 (`0296e77`), exportada do Git.

O resultado é `relatorio-final.md`, dentro do `.tar.gz` indicado no fim.

## Dados guardados

| Diretório | Arquivo de origem (`rejogada-benchmark-*.tar.gz`) | Finalidade |
|---|---|---|
| 01-local-referencia | integrado | Referência inicial CPU, quatro clientes |
| 02-local-vaapi | otimizado | VAAPI e geração antecipada |
| 03-pix-antecipado-termico | pix-8-2 | Rodada interrompida por limite térmico; preservar como evidência |
| 04-r2-4-clientes | r2-cargas | Carga 4/1 aprovada |
| 05-r2-8-clientes | r2-cargas | Carga 8/2 aprovada |
| 06-r2-16-regressao | r2-cargas | Falhas de admissão antes da correção |
| 07-r2-16-corrigido | r2-16 | 16/4 sem falhas definitivas |
| 08-filas-paralelas | r2-export-final | Ganho de espera após Pix e regressão de distribuição |
| 09-upload-equilibrado | r2-equilibrado | Último perfil de carga; três 503 e nenhum primeiro download de compra via R2 |
| [editor-alcas](editor-alcas/README.md) | medido em nuvem, 31/12/2026 | Alças, miniaturas e gravações antigas contra `12f6a5e`; preliminar, com roteiro para o servidor físico |
| [fisico-2026-12-31](fisico-2026-12-31/README.md) | benchmark rápido | `cf07a7f` contra `12f6a5e` e auditoria da GPU |
| [fisico-condensado-2026-12-31](fisico-condensado-2026-12-31/README.md) | comparativo-lyuHb0Wa | 4, 8 e 16 pessoas no servidor físico; metas não atingidas com 16 e a análise das causas |
| [fisico-ampliado-2026-12-31](fisico-ampliado-2026-12-31/README.md) | comparativo-qRm1E3Zg | Bateria ampliada: base das decisões atuais |
| [fisico-final-2027-01-01](fisico-final-2027-01-01/README.md) | medicao-ZBaDeu9N | Validação final de `a1faca1` contra `0296e77` |
| [andamento-2027-01-02](andamento-2027-01-02/resultados.json) | medido em nuvem | Custo de acompanhar uma partida em gravação, 1 a 20 clientes; preliminar ([leitura](../partida-em-andamento.md#consumo-antes-e-depois)) |
| [qualidade-2027-01-02](qualidade-2027-01-02/README.md) | medido em nuvem, sem GPU | Tamanho e semelhança com QP 24, 26, 28 e 30 e a reserva por CPU; preliminar, com comando para a GPU |

`cache-r2.json`: 34 verificações com R2 real e relógio injetado. `playwright-r2/`: resultados funcionais da rodada equilibrada, sem capturas nem logs de rede.

Os diretórios 01 a 09 vieram dos relatórios `rejogada-benchmark-*.tar.gz` enviados pelo operador em 28 e 29/12/2026, sem logs brutos, vídeos, credenciais ou URLs assinadas. `summary.json` tem jobs, erros e métricas; `metrics.csv`, a evolução da máquina; `exit.json`, a saída do processo. Calcule percentis por solicitação, não pela soma dos blocos de cada cliente. `review_required` não é aprovação.

Os JSON estão compactos, com um registro por linha; os valores são os originais. Os CSV tiveram só os finais de linha normalizados. Os roteiros que produziram os dados antigos estão em `infrastructure/historico/`.
