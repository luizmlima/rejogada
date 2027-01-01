// One automatic attempt per purchase, only on the device that waited for it. The button
// always stays: a browser may refuse a download nobody touched, and that is respected.
export const DOWNLOADS_KEY = 'arena-replay.downloads.v1';
export const MAX_AUTOMATIC_BYTES = 100 * 1024 * 1024;
const MAX_ORDERS = 50;
/** Order ids only: never a token or a signed link.
 * @param {Storage} storage @returns {Record<string,string>} */
export function downloadStates(storage) {
  try {
    const value = JSON.parse(storage.getItem(DOWNLOADS_KEY) ?? '{}');
    return value && typeof value === 'object' && !Array.isArray(value) ? value : {};
  } catch { return {}; }
}
/** @param {Storage} storage @param {string} id @param {string} state */
function write(storage, id, state) {
  const {[id]:_, ...others} = downloadStates(storage);
  storage.setItem(DOWNLOADS_KEY, JSON.stringify(Object.fromEntries([...Object.entries(others), [id, state]].slice(-MAX_ORDERS))));
}
/** The order was seen here before being ready. @param {Storage} storage @param {string} id */
export function awaitDownload(storage, id) { if (!downloadStates(storage)[id]) write(storage, id, 'waiting'); }
/** True once per order; the caller holds the lock shared by every tab. @param {Storage} storage @param {string} id */
export function claimDownload(storage, id) {
  if (downloadStates(storage)[id] !== 'waiting') return false;
  write(storage, id, 'tried');
  return true;
}
/** The customer pressed a button: nothing else to offer alone. @param {Storage} storage @param {string} id */
export function markSaved(storage, id) { write(storage, id, 'saved'); }
/** Several files make browsers ask for permission; a large one is the customer's choice of network.
 * In-app browsers may leave the page instead of downloading.
 * @template {{size_bytes?:number}} T
 * @param {T[]} files @param {{userAgent?:string,connection?:{saveData?:boolean}}} device @returns {T|null} */
export function automaticFile(files, device) {
  const [file] = files;
  if (files.length !== 1 || !file.size_bytes || file.size_bytes > MAX_AUTOMATIC_BYTES) return null;
  if (device.connection?.saveData || /FBAN|FBAV|Instagram|; wv\)/.test(device.userAgent ?? '')) return null;
  return file;
}
/** The purchase to show again when the page is opened anew: what is being prepared or
 * was not saved yet, then what waits for the payment. The server confirms it on opening.
 * @template {{id:string|null,lastStatus?:string}} T
 * @param {T[]} entries @param {Record<string,string>} states @returns {T|undefined} */
export function orderToResume(entries, states) {
  const known = entries.filter(e => e.id);
  return known.find(e => ['paid','processing'].includes(e.lastStatus ?? '') || (e.lastStatus === 'ready' && ['waiting','tried'].includes(states[e.id ?? ''])))
    ?? known.find(e => e.lastStatus === 'pending_payment');
}
/** Time left to save, or '' when this device's clock cannot be right.
 * @param {string|null|undefined} deadline @param {number} now */
export function timeLeft(deadline, now = Date.now()) {
  const minutes = Math.floor((Date.parse(deadline ?? '') - now) / 60000);
  if (!(minutes >= 0 && minutes <= 120)) return '';
  if (minutes < 1) return 'menos de 1 min';
  return minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h${minutes % 60 ? ` ${minutes % 60} min` : ''}`;
}
