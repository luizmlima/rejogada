"""Host readings from /proc and /sys. No subprocess, no privileges."""
from pathlib import Path


def host_stats():
    values = [int(x) for x in Path('/proc/stat').read_text().splitlines()[0].split()[1:9]]
    mem = {k.rstrip(':'): int(v) for k, v, *_ in
           (line.split() for line in Path('/proc/meminfo').read_text().splitlines()) if k in ('MemTotal:', 'MemAvailable:')}
    return sum(values), values[3] + values[4], mem['MemTotal'], mem['MemAvailable'], values[4]


def cpu_temperature_c(root: Path = Path('/sys/class/hwmon')):
    """Highest Intel core/package temperature, or None if unavailable."""
    values = []
    for sensor in root.glob('hwmon*'):
        try:
            if (sensor / 'name').read_text().strip() != 'coretemp':
                continue
            for probe in sensor.glob('temp*_input'):
                try:
                    value = int(probe.read_text()) / 1000
                    if -20 <= value <= 150:
                        values.append(value)
                except (OSError, ValueError):
                    continue
        except OSError:
            continue
    return max(values, default=None)
