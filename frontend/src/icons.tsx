import type {ReactNode} from 'react';

/** The brand mark: a replay arrow around the play triangle. */
export const Mark=()=><svg className="mark" viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="7" fill="#d6f56d"/><path d="M9.2 9.6A9.4 9.4 0 1 1 6.7 17" fill="none" stroke="#0c1a16" strokeWidth="2.8" strokeLinecap="round"/><path d="M5.6 6.2l.7 6.6 6.2-1.9z" fill="#0c1a16"/><path d="M13.4 11.9v8.2l7-4.1z" fill="#0c1a16"/></svg>;
const shapes:Record<string,ReactNode>={
 play:<path d="M8 5.5v13l10.5-6.5z" fill="currentColor" stroke="none"/>,
 pause:<path d="M7 5.5h3.6v13H7zM13.4 5.5H17v13h-3.6z" fill="currentColor" stroke="none"/>,
 refresh:<path d="M19.5 12a7.5 7.5 0 1 1-2.3-5.4M19.5 4v4h-4"/>,
 videos:<><rect x="3.5" y="6" width="17" height="12.5" rx="2"/><path d="M10.5 9.8v5l4.2-2.5zM6.5 3.2h11"/></>,
 close:<path d="M6 6l12 12M18 6L6 18"/>,
 trash:<path d="M4.5 7h15M9.5 7V4.5h5V7M6.5 7l.8 12.5h9.4L17.5 7"/>,
 check:<path d="M5 12.5l4.5 4.5L19 7.5"/>,
 download:<path d="M12 4v11M7.5 11l4.5 4.5 4.5-4.5M5 19.5h14"/>,
 share:<path d="M12 15V4M8 7.5L12 3.5l4 4M6 11H5v9h14v-9h-1"/>,
 copy:<><rect x="8.5" y="8.5" width="11" height="11" rx="2"/><path d="M15.5 5.5v-1h-11v11h1"/></>,
 next:<path d="M9.5 5.5L16 12l-6.5 6.5"/>,
};
export function Icon({name}:{name:keyof typeof shapes}){return <svg className="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{shapes[name]}</svg>;}
