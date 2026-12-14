import json
from pathlib import Path
from app import recover_catalog

if __name__ == '__main__':
    rows = recover_catalog(json.loads(Path('data/verified.json').read_text(encoding='utf8')))['offers']
    Path('rows.json').write_text(json.dumps(rows),encoding='utf8')
