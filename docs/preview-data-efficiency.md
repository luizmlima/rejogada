# Pacote 1 — economia de dados nas prévias

Base: snapshot do commit 4e14079. Não altera Pix, banco de dados, gravação,
retenção, exportação comprada, Cloudflare, portas ou serviços instalados.

## Implementação

- Seleção inicial da jogada: 30 s (ou menos, se a gravação for menor).
  Mantém opções de 15, 30 e 60 s e edição manual.
- Busca manual: prévia de 30 s em vez de 60 s. O ajuste de horário avança/recua
  30 s. A API continua aceitando até 60 s; a reprodução de um corte curto
  solicita apenas seu intervalo. A interface preserva a edição de cortes longos.
- A prévia já carregada é reaproveitada quando cobre o intervalo solicitado.
  O navegador pode solicitar bytes adicionais conforme o buffer disponível.
- Reutilização em memória no processo da API, limitada a 4096 entradas. Chave
  inclui quadra, intervalo e identidade dos segmentos (inode, tamanho e datas).
  Não reaproveita arquivos ausentes, expirados, vazios ou links simbólicos.
  A geração permanece serializada pelo mecanismo de admissão existente.
  O TTL local (48 h desde 31/12/2026) não é renovado por consultas. Nenhum original é publicado.
  O cache de arquivos no navegador e no CDN permanece `no-store` por privacidade.
  O cache no servidor reduz CPU e disco, não os bytes de clientes diferentes.
- H.264, 480p máximo, sem áudio, marca-d'água incorporada. CPU: alvo de 500 kbps
  em lugar de 800 kbps. O perfil VAAPI CQP original é mantido por padrão;
  VBR para prévias é opcional e ainda não homologado no Dell. Os arquivos
  comprados não têm sua qualidade reduzida por este pacote.

| Variável | Padrão | Observação |
|---|---|---|
| ARENA_PREVIEW_REUSE | 1 | 0 desativa o reaproveitamento servidor; reiniciar API |
| ARENA_PREVIEW_BITRATE_KBPS | 500 | 250–1000; afeta CPU e VAAPI VBR, não CQP |
| ARENA_VAAPI_PREVIEW_RATE_CONTROL | cqp | vbr somente após validação do driver |

Em `vaapi-strict`, falhas de codificação não usam CPU. Não alterar o ambiente
em `/etc/arena-replay/pilot.env` automaticamente. O perfil anterior de CPU
pode ser recuperado com `ARENA_PREVIEW_BITRATE_KBPS=800`.

## Validação executada no ambiente de análise

Baseline: 283 testes Python, 76 JS. Pacote: 287 Python, 78 JS. O teste de oito
pedidos concorrentes idênticos verifica uma única chamada ao codificador.
Testes de expiração e mudança de origem invalidam o cache. Teste do VBR verifica
os argumentos, não a execução em hardware. Os testes existentes verificam
marca-d'água e precisão temporal, além de byte ranges e segurança dos downloads.

Ensaio FFmpeg CPU: fonte sintética testsrc2, 960x540, 30 fps, H.264, 60 segundos.
Saídas H.264 854x480, marca-d'água. Resultados (bytes decimais):

| Duração | Alvo kbps | Bytes | Tempo de codificação observado |
|---|---:|---:|---:|
| 60 s | 800 | 6072425 | 5.84 s |
| 30 s | 800 | 3054066 | 3.04 s |
| 30 s | 500 | 1914559 | 2.87 s |
| 15 s | 500 | 953469 | 1.44 s |

Resultados não são medidas de upload, consumo real do browser, GPU ou quadra
real; não representam garantia de bitrate rígido ou qualidade visual. Um
usuário que assista a todos os intervalos sucessivos não obtém a redução de
50% de duração, somente a redução de bitrate quando aplicável. O ambiente não
possuía GPU VAAPI e `npm ci` falhou por falta do pacote Vite 7.3.8 no cache.
Build TypeScript/Vite e teste no navegador ainda não executados.

## Próximos gates, sem mudanças automáticas

1. Build frontend e validação do fluxo mobile, iOS/Android. Ensaio local isolado
   com GPU, CQP vs VBR, sem tocar em gravação ou pagamentos do piloto.
2. Miniaturas sob demanda, baixa resolução, marca-d'água e autorização; não
   baixar uma galeria inteira nem permitir acesso ao original.
3. HLS/fMP4 ou abordagem equivalente, segmentos reutilizáveis, buffer limitado
   e compatibilidade Safari/Android; MP4 fallback. Validar bytes por sessão,
   cancelamentos e seek, além de custo de playlists e segmentos.
4. Limites de bytes/segundo por transferência e globais, contabilização de
   tráfego e reserva para API, gravação e pagamentos. Não confiar em IP de
   cabeçalho arbitrário. Preservar Range e validar retomada de downloads,
   identidade do arquivo e expiração de autorização.
5. Separação da distribuição de mídia: Wi-Fi da arena ou origem HTTPS direta
   autorizada pelo ISP (IPv4 público/CGNAT, TLS, firewall, links assinados),
   ou serviço de mídia adequado. Manter armazenamento e processamento locais
   inicialmente; AWS é alternativa futura. Validar o custo antes de contratar.
6. Não usar HLS, compressão ou divisão de arquivos como forma de contornar
   políticas do Cloudflare. Rotas de hostname público Free, Pro e Business
   exigem serviço apropriado para servir vídeo e arquivos grandes:
   https://developers.cloudflare.com/tunnel/concepts/routing/
   https://developers.cloudflare.com/fundamentals/reference/policies-compliances/delivering-videos-with-cloudflare/
   Não há limiar publicado que garanta ausência de bloqueios. Zero Trust não
   transforma uma rota de hostname público em rota de rede privada.
7. Homologação física: medir tráfego agregado real, CPU/GPU/disco, perdas,
   retenção de 7 dias dos originais e 2 h após exportação dos comprados.
