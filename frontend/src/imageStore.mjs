// Small images reused for the whole visit. Object URLs are revoked on eviction,
// so memory stays bounded however long the editor is open.
import {fetchPreviewWithRetry} from './previewRetry.mjs';
const FAILURE_REST_MS=30000;
/** @param {number} limit @param {{fetcher?:typeof fetchPreviewWithRetry,create?:(b:Blob)=>string,revoke?:(u:string)=>void,now?:()=>number,priority?:string}} [options] */
export function imageStore(limit,{fetcher=fetchPreviewWithRetry,create=b=>URL.createObjectURL(b),revoke=u=>URL.revokeObjectURL(u),now=()=>Date.now(),priority='auto'}={}){
  const images=new Map(),pending=new Map(),failed=new Map();
  return {
    /** An image already here, marked as recently used. @param {string} path @returns {string|undefined} */
    peek(path){
      const url=images.get(path);
      if(url!==undefined){images.delete(path);images.set(path,url);}
      return url;
    },
    /** Equal requests share one download; a recent failure is not repeated.
     * @param {string} path @returns {Promise<string>} */
    load(path){
      const ready=this.peek(path);if(ready!==undefined)return Promise.resolve(ready);
      const active=pending.get(path);if(active)return active.promise;
      if(now()-(failed.get(path)??-Infinity)<FAILURE_REST_MS)return Promise.reject(new Error('Imagem indisponível.'));
      const controller=new AbortController();
      const promise=(async()=>{
        try{
          const response=await fetcher(path,/** @type {RequestInit} */({signal:controller.signal,priority,referrerPolicy:'no-referrer'}));
          if(!response.ok)throw new Error(`HTTP ${response.status}`);
          const blob=await response.blob();
          controller.signal.throwIfAborted();
          const url=create(blob);images.set(path,url);failed.delete(path);
          while(images.size>limit){const [old,stale]=images.entries().next().value;images.delete(old);revoke(stale);}
          return url;
        }catch(error){
          if(!controller.signal.aborted){failed.set(path,now());if(failed.size>200)failed.delete(failed.keys().next().value);}
          throw error;
        }finally{if(pending.get(path)?.controller===controller)pending.delete(path);}
      })();
      pending.set(path,{promise,controller});
      return promise;
    },
    /** Stop a download nobody is waiting for any more. @param {string} path */
    cancel(path){const active=pending.get(path);if(active){pending.delete(path);active.controller.abort();}},
    get size(){return images.size;},
  };
}
