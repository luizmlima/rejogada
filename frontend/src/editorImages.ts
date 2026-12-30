import {imageStore} from './imageStore.mjs';
/** Kept for the visit and shared by every recording opened in it. */
export const strips=imageStore(40,{priority:'low'});
export const frames=imageStore(24,{priority:'high'});
