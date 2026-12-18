"""讀取 textbooks/科目/章節/ 的重點與題庫，並由算式算出每個選項。"""
import json
from pathlib import Path

from ai_quiz import compute, show

ROOT = Path(__file__).parent / 'textbooks'


def load(root=ROOT):
    read = lambda p: json.loads(p.read_text(encoding='utf-8'))
    books = []
    for folder in sorted((p for p in Path(root).iterdir() if p.is_dir()), key=lambda p: int(p.name.split('_')[0])):
        book = read(folder / '科目.json'); pre = book.pop('prefix'); book['volumes'] = []
        for i, chapter in enumerate(sorted(p for p in folder.iterdir() if p.is_dir()), 1):
            volume = dict(read(chapter / '重點.json'), no=i)
            volume['questions'] = [dict(id=f'{pre}{i}-{n}', ch=str(i), kind=volume['title'], level=q['level'], prompt=q['prompt'],
                options=q.get('options') or [show(compute(x), q['unit']) for x in [q['calc'], *q['wrong']]], answer=0, fig='', hint=q['hint'], **{k: q[k] for k in ('art', 'why', 'time') if q.get(k)})
                for n, q in enumerate(read(chapter / '題庫.json'), 1)]
            book['volumes'].append(volume)
        books.append(book)
    return books
