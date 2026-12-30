import {abortableDelay} from './previewRetry.mjs';
// Keep memory bounded on mobile; large downloads go to the browser or a disk writer.
export const MAX_BUFFER_BYTES = 32 * 1024 * 1024;
/** @param {number|undefined} size */
export const canBuffer = size => typeof size === 'number' && Number.isSafeInteger(size) && size > 0 && size <= MAX_BUFFER_BYTES;
/** @param {number} bytes */
export function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes < 0) return '—';
  const [value, unit] = bytes >= 1e9 ? [bytes / 1e9, 'GB'] : bytes >= 1e6 ? [bytes / 1e6, 'MB'] : bytes >= 1e3 ? [bytes / 1e3, 'KB'] : [bytes, 'B'];
  return `${new Intl.NumberFormat('pt-BR', {maximumFractionDigits: unit === 'B' ? 0 : 1}).format(value)} ${unit}`;
}
/** @param {number} seconds */
export function formatRemaining(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return 'Calculando…';
  const s = Math.ceil(seconds);
  return s < 60 ? `${s} s` : s < 3600 ? `${Math.floor(s / 60)} min ${s % 60} s` : `${Math.floor(s / 3600)} h ${Math.floor(s % 3600 / 60)} min`;
}
/** Read a complete response with backpressure. The sink owns persistence.
 * @param {string} url @param {number} size @param {AbortSignal} signal
 * @param {(chunk:Uint8Array)=>Promise<void>} write @param {(p:{received:number,total:number,rate:number,remaining:number})=>void} progress
 * @param {typeof fetch} fetcher
 * @param {typeof abortableDelay} wait
 * @param {null|(()=>Promise<string>)} renew
 */
export async function transfer(url, size, signal, write, progress, fetcher = fetch, wait = abortableDelay, renew = null) {
  if (!Number.isSafeInteger(size) || size <= 0) throw new Error('Tamanho do arquivo indisponível.');
  let received = 0, last = performance.now(), retries = 0, busyRetries = 0, renewals = 0, networkRetries = 0;
  const start = last;
  /** @type {string|null} */
  let validator = null;
  while (received < size) {
    signal.throwIfAborted();
    const offset = received;
    let response;
    try {
      response = await fetcher(url, {signal, cache:'no-store', referrerPolicy:'no-referrer',
        ...(offset && validator ? {headers:{Range:`bytes=${offset}-`, 'If-Range':validator}} : {})});
    } catch (error) {
      signal.throwIfAborted();
      // A failed GET before headers cannot have written anything to the sink.
      // Retry a transient network failure, retaining any previously validated offset.
      const networkError = error instanceof TypeError || (error instanceof DOMException && error.name === 'NetworkError');
      if (!networkError || (offset && !validator) || networkRetries >= 2) throw error;
      networkRetries++;
      await wait(networkRetries * 1000, signal);
      continue;
    }
    /** @param {string} message */
    async function reject(message){await response.body?.cancel().catch(()=>{});throw new Error(message);}
    // Retry only explicit temporary admission failures, never unboundedly.
    if (response.status === 503) {
      const retryAfter = response.headers.get('Retry-After');
      if (retryAfter !== null && /^\d{1,2}$/.test(retryAfter) && Number(retryAfter) <= 10 && busyRetries < 3) {
        busyRetries++;
        await response.body?.cancel().catch(()=>{});
        await wait(Math.max(1000, Number(retryAfter)*1000), signal);
        continue;
      }
      await reject('Servidor ocupado. Tente baixar novamente em instantes.');
    }
    if (response.status === 404 && renew && renewals < 2) {
      renewals++;await response.body?.cancel().catch(()=>{});signal.throwIfAborted();url=await renew();signal.throwIfAborted();continue;
    }
    if (response.status === 404) await reject('Link indisponível ou expirado. Renove os links e tente novamente.');
    if (response.status !== (offset ? 206 : 200) || !response.ok) await reject(offset ? 'Não foi possível retomar com segurança. Tente novamente.' : 'Não foi possível iniciar o download. Tente novamente.');
    if (!(response.headers.get('content-type')||'').toLowerCase().startsWith('video/mp4')) await reject('Resposta de vídeo inválida.');
    const length = response.headers.get('content-length');
    if (length !== null && Number(length) !== size-offset) await reject('O tamanho do vídeo mudou. Renove os links.');
    const tag = response.headers.get('etag');
    const encoding = response.headers.get('content-encoding');
    const identity = !encoding || encoding.toLowerCase()==='identity';
    if(offset){
      // Never append a full response, a changed file, or bytes from another interval.
      if(!identity || tag!==validator || response.headers.get('content-range')!==`bytes ${offset}-${size-1}/${size}`) await reject('Não foi possível retomar com segurança. Tente novamente.');
    }else if(identity && tag && /^"[^"\r\n]+"$/.test(tag)) validator=tag;
    if (!response.body) throw new Error('Este navegador não oferece transferência incremental. Use o download do navegador.');
    const reader = response.body.getReader();
    let interrupted = false;
    try {
      while (true) {
        signal.throwIfAborted();
        let result;
        try { result = await reader.read(); }
        catch (error) { signal.throwIfAborted(); interrupted=true; break; }
        signal.throwIfAborted();
        if (result.done) break;
        const value=result.value;
        if (received + value.byteLength > size) throw new Error('Arquivo maior que o informado pelo servidor.');
        // Sink errors are not network errors: never replay a possibly written chunk.
        await write(value);
        received += value.byteLength;
        const now = performance.now();
        if (now - last >= 250 || received === size) {
          const rate = received / Math.max((now - start) / 1000, .001);
          progress({received,total:size,rate,remaining:(size-received)/rate});
          last = now;
        }
      }
      signal.throwIfAborted();
    } finally { await reader.cancel().catch(()=>{});reader.releaseLock(); }
    if (received === size && !interrupted) return;
    // A bounded in-session retry only after actual progress and with an immutable validator.
    if (!validator || received <= offset || received >= size || retries >= 2) throw new Error('Transferência incompleta. Tente novamente.');
    retries++;
  }
}
