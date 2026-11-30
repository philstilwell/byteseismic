#!/usr/bin/env python3
"""Verify all reviewed renderers and guarded edits after nested source lists."""
import copy
import json
import runpy
import sys
from pathlib import Path
from bs4 import BeautifulSoup
sys.path.insert(0, 'scripts')
import revise_source_conversations as r
baseline = runpy.run_path('quality/original-source-revisions/renderer-regression-2026-11-28.py')
c = json.loads((r.DATA / 'factual-disagreements-vs-semantic-misunderstandings-edits.json').read_text())
raw = Path(c['pageFile']).read_text()
assert r.render(c) == raw
key = '1.3.21'
bad = copy.deepcopy(c)
bad['trailingTextReplacements'][key]['before'] = 'not the original source explanation'
try:
    r.render(bad)
except AssertionError:
    pass
else:
    raise AssertionError('Incorrect trailing source identity accepted')
for label in ['nested dialogue turn', 'trailing explanation']:
    damaged = BeautifulSoup(raw, 'html.parser')
    parent = damaged.select_one(f'[data-source-node="{key}"]')
    if label == 'nested dialogue turn':
        parent.select_one('li').decompose()
    else:
        parent.contents[-1].replace_with('incorrect explanation')
    try:
        r.verify(c, str(damaged))
    except AssertionError:
        pass
    else:
        raise AssertionError(label + ' damage accepted')
fixture = BeautifulSoup('<div><li>Example<ul><li>Dialogue turn</li></ul><p>Tracked conclusion</p></li></div>', 'html.parser').div
try:
    r.edited_column(fixture, 1, 1, {'replacements': {}, 'trailingTextReplacements': {'1.1.0': {'before': 'Tracked conclusion', 'after': 'Replacement'}}})
except AssertionError as exc:
    assert 'remove source descendants' in str(exc)
else:
    raise AssertionError('Trailing edit removed a tracked source block')
print(json.dumps({'trailingTextGuardChecks': 4, 'reviewedCounts': baseline['counts']}, sort_keys=True))
