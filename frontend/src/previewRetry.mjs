// Only preview creation and media reads use this helper. Never retry payments or ambiguous network failures.
/** @param {number} ms @param {AbortSignal|null|undefined} signal */
export function abortableDelay(ms, signal) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) { reject(signal.reason); return; }
    const cancel = () => { clearTimeout(timer); reject(signal?.reason); };
    const timer = setTimeout(() => { signal?.removeEventListener('abort', cancel); resolve(undefined); }, ms);
    signal?.addEventListener('abort', cancel, {once:true});
  });
}
/** @param {string} path @param {RequestInit} init @param {typeof fetch} fetcher @param {typeof abortableDelay} wait @param {()=>number} random
 * @param {(waiting:boolean)=>void} onBusy tells the page that the server asked to wait */
export async function fetchPreviewWithRetry(path, init, fetcher=fetch, wait=abortableDelay, random=Math.random, onBusy=()=>{}) {
  const signal=init.signal;
  // Enough for a full queue ahead (one encode at a time); the player gives up at 150 s.
  let budget=120000;
  for (let attempt=1;;attempt++) {
    signal?.throwIfAborted();
    const response=await fetcher(path, init);
    if (attempt>=12 || ![429,503].includes(response.status)) return response;
    const header=response.headers.get('Retry-After');
    // Only an explicit admission throttle is retryable; a processing/storage failure is not.
    if (header===null || !/^\d{1,3}$/.test(header)) return response;
    // Never earlier than asked; each new try waits longer, up to 12 s, and visitors spread out.
    const delay=Math.max(1000,Number(header)*1000,Math.min(12000,3000+attempt*2000))+Math.floor(random()*2000);
    if (delay>budget) return response;
    budget-=delay;
    await response.body?.cancel();
    onBusy(true);
    await wait(delay,signal);
  }
}
