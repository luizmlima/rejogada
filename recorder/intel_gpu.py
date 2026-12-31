"""Intel GPU readings from /sys and /proc. No subprocess, no privileges.

Whole GPU: time outside the RC6 idle state, which is not the same as being full.
Render and video engines: the per-client counters
the kernel publishes in /proc/<pid>/fdinfo, for our own processes only. Values are
None when the machine or kernel does not provide them; nothing is estimated.
"""
from pathlib import Path


class GpuSampler:
    def __init__(self, sys_root=Path('/sys/class/drm'), proc_root=Path('/proc')):
        self.proc, self.engines = proc_root, {}
        find = lambda *names: next((p for card in sorted(sys_root.glob('card[0-9]')) for n in names for p in [card / n] if p.is_file()), None)
        self.idle = find('gt/gt0/rc6_residency_ms', 'power/rc6_residency_ms')
        self.frequency = find('gt/gt0/rps_act_freq_mhz', 'gt_act_freq_mhz')
        self.limited = find('gt/gt0/throttle_reason_status')
        self.hot = find('gt/gt0/throttle_reason_thermal')

    @staticmethod
    def _number(path):
        try:
            return int(path.read_text()) if path else None
        except (OSError, ValueError):
            return None

    def _descendants(self, snapshot, roots):
        family = set(roots) & snapshot.keys()
        while new := {pid for pid, (parent, _) in snapshot.items() if parent in family} - family:
            family |= new
        return family

    def read(self, snapshot, roots):
        """Totals so far. Finished processes keep their last reading."""
        for pid in self._descendants(snapshot, roots) if self.idle else ():
            try:
                entries = list((self.proc / str(pid) / 'fdinfo').iterdir())
            except OSError:
                continue
            for entry in entries:
                try:
                    fields = dict(line.split(':', 1) for line in entry.read_text().splitlines() if ':' in line)
                except OSError:
                    continue
                if 'drm-client-id' not in fields:
                    continue
                for engine in ('video', 'render'):
                    busy = sum(int(v.split()[0]) for k, v in fields.items() if k.startswith('drm-engine-' + engine))
                    key = engine, pid, fields['drm-client-id'].strip()
                    self.engines[key] = max(busy, self.engines.get(key, 0))
        return {'idle_ms': self._number(self.idle), 'mhz': self._number(self.frequency), 'limited': self._number(self.limited), 'hot': self._number(self.hot),
                **{f'{name}_ns': sum(v for (engine, *_), v in self.engines.items() if engine == name) if self.engines else None for name in ('video', 'render')}}

    @staticmethod
    def rates(before, now, seconds):
        between = lambda name: None if before[name] is None or now[name] is None else now[name] - before[name]
        idle, video, render = between('idle_ms'), between('video_ns'), between('render_ns')
        flag = lambda name: None if now[name] is None else 100 * bool(now[name])
        return {'gpu_ocupada_pct': None if idle is None else min(100, max(0, 100 * (1 - idle / 1000 / seconds))),
                'gpu_video_pct': None if video is None else max(0, video / 1e7 / seconds), 'gpu_render_pct': None if render is None else max(0, render / 1e7 / seconds),
                'gpu_mhz': now['mhz'], 'gpu_limitada_pct': flag('limited'), 'gpu_limitada_calor_pct': flag('hot')}
