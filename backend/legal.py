"""Terms and privacy documents: their pages, and the proof of what each purchase accepted.

A document is known by the digest of its text, so an edited text is another document
and nobody is ever taken to have accepted words that were not on the page.
"""
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from html import escape
from pathlib import Path
import re

FOLDER = Path(__file__).parent / 'legal_texts'
KINDS = ('termos', 'privacidade')
STATES = ('preliminar', 'definitivo')
IDENTIFIER = re.compile(r'[0-9a-f]{24}')
CSP = ("default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; "
       "frame-ancestors 'none'")
SCHEMA = (
    '''CREATE TABLE IF NOT EXISTS legal_documents (
        id TEXT PRIMARY KEY, kind TEXT NOT NULL, text TEXT NOT NULL)''',
    '''CREATE TABLE IF NOT EXISTS order_acceptances (
        order_id TEXT PRIMARY KEY, terms TEXT NOT NULL, terms_version TEXT NOT NULL,
        privacy TEXT NOT NULL, privacy_version TEXT NOT NULL, accepted_at TEXT NOT NULL)''')


class TermsRequired(ValueError):
    """No charge without the acceptance of the documents in force."""


@dataclass(frozen=True)
class Document:
    kind: str
    text: str

    def __post_init__(self):
        if self.kind not in KINDS or self.state not in STATES or not self.version or not self.title:
            raise ValueError('Invalid legal document')
        if self.state == 'definitivo' and '[A PREENCHER' in self.text:
            raise ValueError('A definitive document still has blanks')

    def _field(self, name):
        found = re.search(rf'^{name}: (.+)$', self.text.partition('\n\n')[0], re.M)
        return found[1].strip() if found else ''

    @property
    def id(self):
        return sha256(self.text.encode()).hexdigest()[:24]

    version = property(lambda self: self._field('versao'))
    state = property(lambda self: self._field('situacao'))
    title = property(lambda self: self._field('titulo'))

    def page(self, *, saved=False):
        return render(self, saved=saved)


def inline(text):
    return re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', escape(text))


STYLE = '''body{margin:0;background:#f5f6f3;color:#0b1712;font:17px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:680px;margin:auto;padding:28px 20px 64px;overflow-wrap:anywhere}h1{font-size:30px;line-height:1.15;margin:0 0 6px}
h2{font-size:20px;line-height:1.3;margin:34px 0 6px}p,ul{margin:8px 0}ul{padding-left:22px}li{margin:5px 0}
.meta{color:#58645d;font-size:15px}.draft{margin:18px 0;padding:12px 14px;border-radius:12px;background:#fcedea;color:#a3301f}
a{color:inherit;text-underline-offset:3px}nav a{display:inline-block;padding:10px 18px 10px 0;font-weight:600}
:focus-visible{outline:3px solid #5f8a12;outline-offset:2px}@media print{nav{display:none}body{background:#fff}main{padding:0}}'''


def render(document, *, saved=False):
    body, items = [], []

    def flush():
        if items:
            body.append('<ul>' + ''.join(f'<li>{inline(i)}</li>' for i in items) + '</ul>')
            items.clear()
    for line in document.text.partition('\n\n')[2].splitlines():
        if line.startswith('- '):
            items.append(line[2:])
            continue
        flush()
        if line.startswith('## '):
            body.append(f'<h2>{inline(line[3:])}</h2>')
        elif line.strip():
            body.append(f'<p>{inline(line)}</p>')
    flush()
    draft = ('<p class="draft"><strong>Versão preliminar.</strong> Texto em revisão, ainda não aprovado como documento definitivo.</p>'
             if document.state == 'preliminar' else '')
    nav = '' if saved else (f'<nav><a href="/{document.kind}/{document.id}?salvar=1" download>Salvar uma cópia</a>'
                            '<a href="/atendimento">Atendimento</a><a href="/">Ir para o site</a></nav>')
    return (f'<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{escape(document.title)} | Rejogada</title><style>{STYLE}</style></head><body><main><h1>{escape(document.title)}</h1>'
            f'<p class="meta">Rejogada · versão {escape(document.version)} · código {document.id}</p>{draft}{nav}{"".join(body)}</main></body></html>')


class Legal:
    def __init__(self, folder: Path | None = None):
        # Read once: the page, the acceptance and the record are the same text.
        self.documents = {kind: Document(kind, ((folder or FOLDER) / f'{kind}.md').read_text(encoding='utf-8')) for kind in KINDS}

    @property
    def draft(self):
        return any(d.state != 'definitivo' for d in self.documents.values())

    def current(self):
        """What the checkout must show and send back."""
        return {kind: document.id for kind, document in self.documents.items()} | {'preliminar': self.draft}

    def binder(self, accepted: dict | None, *, real: bool):
        """Records the acceptance inside the payment's own transaction, or stops it."""
        def bind(db, identifier):
            if real and self.draft:
                raise TermsRequired('Novos pagamentos dependem da aprovação dos Termos de Uso e Compra.')
            if accepted != {kind: d.id for kind, d in self.documents.items()}:
                raise TermsRequired('Para pagar, leia e aceite os Termos de Uso e Compra. Nada foi cobrado.')
            for statement in SCHEMA:
                db.execute(statement)
            for kind, document in self.documents.items():
                db.execute('INSERT OR IGNORE INTO legal_documents VALUES (?,?,?)', (document.id, kind, document.text))
            terms, privacy = (self.documents[kind] for kind in KINDS)
            db.execute('INSERT INTO order_acceptances VALUES (?,?,?,?,?,?)',
                       (identifier, terms.id, terms.version, privacy.id, privacy.version, datetime.now(UTC).isoformat()))
        return bind

    def find(self, db, kind, identifier) -> Document | None:
        """The text in force, or an earlier one somebody accepted."""
        if (document := self.documents[kind]).id == identifier:
            return document
        if not recorded(db):
            return None
        row = db.execute('SELECT text FROM legal_documents WHERE id=? AND kind=?', (identifier, kind)).fetchone()
        return Document(kind, row['text']) if row else None


def recorded(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='order_acceptances'").fetchone() is not None


def acceptance(db, identifier) -> dict | None:
    """Older purchases, made before the documents existed, have none."""
    if not recorded(db):
        return None
    row = db.execute('SELECT terms,terms_version,privacy,privacy_version,accepted_at FROM order_acceptances WHERE order_id=?',
                     (str(identifier),)).fetchone()
    return dict(row) if row else None
