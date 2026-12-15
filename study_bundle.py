"""Backward compatible study backup with an optional FocusFlow section."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import tempfile

from storage import StudyStore
from focusflow import SessionStore


def _encode(value):
    return json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)


def validate_bundle(text):
    if not isinstance(text, str) or len(text.encode('utf-8')) > 5_000_000:
        raise ValueError('備份需小於 5 MB。')
    def reject(value):
        raise ValueError('備份不能包含 NaN 或 Infinity。')
    data = json.loads(text, parse_constant=reject)
    if not isinstance(data, dict):
        raise ValueError('備份必須是 JSON 物件。')
    study = copy.deepcopy(data)
    focus = study.pop('focusflow', None)
    if 'focusflow' in data and not isinstance(focus, dict):
        raise ValueError('FocusFlow 備份需為物件，不能是 null。')
    # Validate both halves before changing either destination file.
    with tempfile.TemporaryDirectory(prefix='circuit-bundle-check-') as directory:
        StudyStore(Path(directory) / 'study.json').import_json(_encode(study), merge=False)
        if focus is not None:
            SessionStore(Path(directory) / 'focus.json').import_json(_encode(focus), merge=False)
    return study, focus


def export_bundle(study_store, focus_store):
    data = study_store.load()
    focus = focus_store.load()
    if focus['sessions']:
        data['focusflow'] = focus
    text = _encode(data)
    if len(text.encode('utf-8')) > 5_000_000:
        raise ValueError('合併備份超過 5 MB，請先另存個別資料。')
    return text


def import_bundle(study_store, focus_store, text, merge=True):
    study, focus = validate_bundle(text)
    study_store.load()
    focus_store.load()
    result = study_store.import_json(_encode(study), merge=merge)
    if focus is not None:
        result['focusflow'] = focus_store.import_json(_encode(focus), merge=merge)
    return result


def merge_snapshot(existing_text, incoming_text):
    """Private explicit save: keep old IDs, replace records changed this session."""
    old_study, old_focus = validate_bundle(existing_text)
    new_study, new_focus = validate_bundle(incoming_text)
    for collection in ('wrong_answers', 'reports'):
        union = {r['id']: r for r in old_study[collection]}
        union.update({r['id']: r for r in new_study[collection]})
        old_study[collection] = list(union.values())
    if old_focus is not None or new_focus is not None:
        union = {r['id']: r for r in (old_focus or {}).get('sessions', [])}
        union.update({r['id']: r for r in (new_focus or {}).get('sessions', [])})
        old_study['focusflow'] = {'version': 1, 'sessions': list(union.values())}
    text = _encode(old_study)
    validate_bundle(text)
    return text
