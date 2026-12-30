"""Shared, atomic operational configuration (local wall-clock times)."""
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
import json
import os
import re
from tempfile import NamedTemporaryFile


def minutes(value: str) -> int:
    if not isinstance(value, str) or not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]', value):
        raise ValueError('Horário inválido: use HH:MM.')
    h, m = map(int, value.split(':'))
    return 60*h+m


@dataclass(frozen=True)
class Settings:
    start: str = '17:00'
    end: str = '00:00'
    maintenance: str = '04:00'
    weekend_start: str | None = None

    def __post_init__(self):
        end, maintenance = map(minutes, (self.end, self.maintenance))
        for value in (self.start, self.start if self.weekend_start is None else self.weekend_start):
            start = minutes(value)
            if start == end:
                raise ValueError('Início e fim da gravação devem ser diferentes.')
            closed = (start-end)%1440
            offset = (maintenance-end)%1440
            if not 0 <= offset < closed-15:
                raise ValueError('A manutenção deve ocorrer fora da gravação e pelo menos 16 minutos antes da próxima abertura.')

    def start_for(self, day):
        return self.weekend_start if day.weekday() >= 5 and self.weekend_start is not None else self.start

    def includes(self, now: datetime) -> bool:
        if now.utcoffset() is None:
            raise ValueError('Aware datetime required')
        local = now.astimezone(ZoneInfo('America/Fortaleza'))
        current = local.hour*60 + local.minute
        start = minutes(self.start_for(local.date()))
        previous = minutes(self.start_for(local.date()-timedelta(days=1)))
        end = minutes(self.end)
        return (current >= start and (start > end or current < end)) or (previous > end and current < end)

    @property
    def retention_days(self):
        return 7

    def payload(self):
        return asdict(self) | {'retention_days': self.retention_days}


def settings_path(storage: Path) -> Path:
    return storage / 'config' / 'operations.json'


def load_settings(storage: Path) -> Settings:
    path = settings_path(storage)
    if path.is_symlink():
        raise ValueError('Invalid settings path')
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return Settings(weekend_start='15:00')
    if not isinstance(data, dict) or set(data) not in ({'start','end','maintenance'}, {'start','end','maintenance','weekend_start'}):
        raise ValueError('Invalid settings file')
    return Settings(**data)


def save_settings(storage: Path, settings: Settings):
    path = settings_path(storage)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError('Invalid settings path')
    with NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            json.dump(asdict(settings), f)
            f.flush(); os.fsync(f.fileno())
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
