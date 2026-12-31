# Evidências de desempenho selecionadas

Dados sintéticos dos relatórios enviados pelo operador em 28–29/12/2026. Os JSON e CSV foram selecionados dos arquivos originais, sem logs brutos, vídeos, capturas, credenciais ou URLs assinadas. IDs e timestamps internos dos jobs são de testes sintéticos e permitem correlacionar eventos. Não são medições comerciais com câmeras reais.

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
| [editor-alcas](editor-alcas/README.md) | medido em nuvem, 31/12/2026 | Alças, miniaturas e gravações antigas contra `12f6a5e`; preliminar, com roteiro para o servidor físico |
| [fisico-condensado-2026-12-31](fisico-condensado-2026-12-31/README.md) | comparativo-lyuHb0Wa | 4, 8 e 16 pessoas no servidor físico; metas não atingidas com 16 e a análise das causas |
| 09-upload-equilibrado | r2-equilibrado | Último perfil de carga; três 503 e nenhum primeiro download de compra via R2 |

`cache-r2.json`: 34 verificações com R2 real e relógio injetado, do relatório `r2-completo`. `playwright-r2/`: resultados funcionais e tempos da rodada equilibrada (4/4 cenários), sem capturas nem logs de rede.

Para comparar, use `summary.json` por rodada (jobs, erros, transporte e métricas), `metrics.csv` para evolução de CPU/RAM/temperatura/continuidade. `exit.json`, quando presente, contém a saída do processo. Diferencie tempo após Pix até pronto de tempo total e de transferência. Calcule percentis sobre solicitações individuais, não sobre a soma de três blocos de cada cliente. Uma rodada `review_required` não é uma aprovação integral. O teste final de carga continua pendente de revisão dos HTTP 503 e capacidade WAN real; não omitir falhas. Consulte [resumo da homologação](../homologacao-2026-12-29.md) e [estado atual](../project-status.md).

Os finais de linha CSV foram normalizados para LF, sem alterar os valores. Para liberar espaço no servidor, somente após todos os benchmarks terminarem, execute `.venv/bin/python infrastructure/scripts/clean_benchmark_media.py` para listar candidatos. Revise a lista; acrescente `--apply` apenas para apagar os dados sintéticos identificados. O script preserva relatórios, logs e a gravação de teste associada ao Pix no storage principal. Rodadas sem `summary.json` e `metrics.csv` não são removidas automaticamente.
