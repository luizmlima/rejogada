/** @typedef {{recovery:boolean,controller:string|null,instagram:string|null,tutorial_video:string|null}} Site */
/** @type {Site} */
export const NO_SITE={recovery:false,controller:null,instagram:null,tutorial_video:null};
/** Only links of the configured network are ever shown. @param {unknown} value */
const link=value=>typeof value==='string'&&/^https:\/\/(www\.)?instagram\.com\/[A-Za-z0-9._/-]+$/.test(value)?value:null;
/** @param {typeof fetch} fetcher @returns {Promise<Site>} */
export async function siteConfig(fetcher=fetch){
 const response=await fetcher('/api/site',{cache:'no-store'});
 if(!response.ok)throw new Error('site');
 const data=await response.json();
 return {recovery:data?.recovery===true,controller:typeof data?.controller==='string'&&data.controller.length<=160?data.controller:null,instagram:link(data?.instagram),tutorial_video:link(data?.tutorial_video)};
}
/** Merely naming a blocked storage throws. @param {'localStorage'|'sessionStorage'} kind @returns {Storage|null} */
export function browserStorage(kind){try{return globalThis[kind]??null;}catch{return null;}}
