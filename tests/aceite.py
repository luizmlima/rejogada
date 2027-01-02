"""What the checkout sends after the box is ticked, and a copy of the documents as if already approved."""
import re
import tempfile
from pathlib import Path

from backend.legal import KINDS, Legal


def accepted(legal=None):
    return {kind: (legal or Legal()).current()[kind] for kind in KINDS}


def approved():
    """Synthetic approval, only for the tests of real Pix. Nobody approved the repository's texts."""
    with tempfile.TemporaryDirectory() as folder:
        for kind, document in Legal().documents.items():
            text = re.sub(r'\[A (?:PREENCHER|REVISAR)[^\]]*\]', 'exemplo', document.text)
            (Path(folder) / f'{kind}.md').write_text(text.replace('situacao: preliminar', 'situacao: definitivo'))
        return Legal(Path(folder))


ACCEPTED = {'accepted': accepted()}
