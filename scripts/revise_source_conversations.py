#!/usr/bin/env python3
"""Render individually reviewed conversations from immutable WordPress snapshots.

The fixed Git revision supplies site chrome only. Each configuration contains
explicit, source-addressed edits and page-specific review decisions.
"""
import argparse
import copy
import hashlib
import json
import re
import subprocess
from collections import Counter
from pathlib import Path

from bs4 import BeautifulSoup, Comment

from prose_punctuation import display_html, display_node, prompt_text, prose
from quiz_formatting import format_quizzes
from response_headings import format_block, format_response_headings
from dialogue_speakers import CASTS, format_speakers, verify_and_remove_speaker_formatting

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'quality/original-source-revisions'
TAGS = ['p', 'li', 'h3', 'h4']


def text(node):
    return node.get_text(' ', strip=True)


def own_text(node):
    """Exclude nested tracked blocks when counting unchanged source blocks."""
    clone = copy.deepcopy(node)
    for child in clone.find_all(TAGS):
        child.decompose()
    # BeautifulSoup inserts a separator before a colon after </strong>.
    return re.sub(r'^((?:Question|Answer) \d+) :', r'\1:', text(clone))


def sections(source, config=None):
    result = []
    prose = (config or {}).get('proseSectionHeadingIndexes', [])
    pairs = (config or {}).get('pairedResponseHeadingIndexes', {})
    headings = source.select('h2')
    for index, h in enumerate(source.select('h2')):
        if index in pairs.values():
            continue
        sibling = h.find_next_sibling()
        cols = sibling.select(':scope > .wp-block-column') if sibling else []
        embedded_heading = (config or {}).get('headingWithinFirstResponseColumn', {}).get(str(index))
        if embedded_heading:
            group = h.parent.parent
            assert 'wp-block-column' in h.parent.get('class', [])
            assert hashlib.sha256(str(group).encode()).hexdigest() == embedded_heading['groupSha256']
            source_cols = group.select(':scope > .wp-block-column')
            assert source_cols and h.parent is source_cols[0]
            assert not any(getattr(node, 'get_text', lambda **kwargs: str(node))().strip()
                           for node in h.previous_siblings)
            cols = [copy.deepcopy(col) for col in source_cols]
            assert len(cols[0].select('h2')) == 1
            cols[0].h2.decompose()
            cols[0] = BeautifulSoup(str(cols[0]), 'html.parser').find()
            assert all(not col.select('h2, .wp-block-column') for col in cols)
        if index in (config or {}).get('siblingColumnHeadingIndexes', []):
            cols = []
            for sibling in h.find_next_siblings():
                if sibling.name == 'h2':
                    break
                cols.extend(sibling.select(':scope > .wp-block-column'))
        if str(index) in pairs:
            response_index = pairs[str(index)]
            assert response_index == index + 1
            response_heading = headings[response_index]
            assert response_heading.get_text().strip() == 'ChatGPT Response:'
            col = source.new_tag('div')
            for sibling in response_heading.find_next_siblings():
                if sibling.name == 'h2':
                    break
                col.append(copy.deepcopy(sibling))
            cols = [col]
        if (index in (config or {}).get('preambleHeadingIndexes', []) and str(index) not in pairs
                and index not in (config or {}).get('siblingColumnHeadingIndexes', [])):
            for sibling in h.find_next_siblings():
                if sibling.name == 'h2':
                    break
                cols = sibling.select(':scope > .wp-block-column')
                if cols:
                    break
        if str(index) in (config or {}).get('sourceColumnGroupIndexes', {}):
            groups = []
            for sibling in h.find_next_siblings():
                if sibling.name == 'h2':
                    break
                group = sibling.select(':scope > .wp-block-column')
                if group:
                    groups.append(group)
            cols = groups[config['sourceColumnGroupIndexes'][str(index)]]
        if index in prose:
            assert not cols
            col = source.new_tag('div')
            skip = (config or {}).get('prosePreambleCounts', {}).get(str(index + 1), 0)
            for position, sibling in enumerate(h.find_next_siblings()):
                if sibling.name == 'h2':
                    break
                limit = (config or {}).get('proseSiblingLimits', {}).get(str(index))
                if limit is not None and position >= limit:
                    break
                if position < skip:
                    continue
                col.append(copy.deepcopy(sibling))
            cols = [col]
        if str(index) in (config or {}).get('explicitSourceColumnIndexes', {}):
            # Some WordPress exports leave a layout wrapper around later prompts.
            # Only reviewed, explicitly selected leaf columns are responses.
            cols = [source.select('.wp-block-column')[i]
                    for i in config['explicitSourceColumnIndexes'][str(index)]]
            assert all(not col.select('h2, .wp-block-column') for col in cols)
        if index in (config or {}).get('splitNestedColumnHeadingIndexes', []):
            assert len(cols) == 1
            outer = cols[0]
            nested = outer.select('.wp-block-column')
            assert len(nested) == 1 and not nested[0].select('h2, .wp-block-column')
            first = copy.deepcopy(outer)
            first.select_one('.wp-block-column').decompose()
            first = BeautifulSoup(str(first), 'html.parser').find()
            cols = [first, nested[0]]
            # Only unwrap a trailing response; never reorder source prose or tables.
            assert [str(node) for node in outer.find_all(TAGS + ['table'])] == [
                str(node) for col in cols for node in col.find_all(TAGS + ['table'])]
        for extra in (config or {}).get('trailingResponseSiblingRanges', {}).get(str(index), []):
            siblings = list(h.find_next_siblings())
            nodes = siblings[extra['start']:extra['endExclusive']]
            assert nodes and not any(node.name == 'h2' or node.select('.wp-block-column') for node in nodes)
            assert hashlib.sha256(''.join(map(str, nodes)).encode()).hexdigest() == extra['sha256']
            col = source.new_tag('div')
            for node in nodes:
                col.append(copy.deepcopy(node))
            cols.append(col)
        if cols:
            result.append((h, cols))
    return result


def preamble_nodes(heading, config, n):
    if str(n) in config.get('prosePreambleCounts', {}):
        nodes = list(heading.find_next_siblings())[:config['prosePreambleCounts'][str(n)]]
        assert all(node.name != 'h2' for node in nodes)
        return nodes
    if n - 1 not in config.get('preambleHeadingIndexes', []):
        return []
    result = []
    for sibling in heading.find_next_siblings():
        if sibling.name == 'h2' or sibling.select(':scope > .wp-block-column'):
            break
        result.append(sibling)
    return result


def original_prompt(heading, config, n):
    if str(n) in config.get('promptContinuationPreambleIndexes', {}):
        continuation = preamble_nodes(heading, config, n)[config['promptContinuationPreambleIndexes'][str(n)]]
        assert continuation.name == 'p'
        return prompt_text(heading) + '\n' + prompt_text(continuation)
    if str(n) in config.get('promptPreambleIndexes', {}):
        p = preamble_nodes(heading, config, n)[config['promptPreambleIndexes'][str(n)]]
        value = prompt_text(p)
        assert value.startswith('Prompt: ')
        return value[len('Prompt: '):]
    return prompt_text(heading)


def labels_for(config, n):
    return config.get('sectionModelLabels', {}).get(str(n), config['modelLabels'])


def section_afterword(source, heading, config, n):
    """Locate an explicitly reviewed curator note after its source responses."""
    note = config.get('sourceSectionAfterwords', {}).get(str(n))
    if not note:
        return None
    matches = source.find_all(id=note['sourceId'])
    assert len(matches) == 1
    original = matches[0]
    assert original.name in ('p', 'h3', 'h4')
    assert original.get_text() == note['text']
    siblings = []
    for sibling in heading.find_next_siblings():
        if sibling.name == 'h2':
            break
        siblings.append(sibling)
    assert original in siblings, 'Curator note must follow its own source section'
    assert any(x.select(':scope > .wp-block-column')
               for x in siblings[:siblings.index(original)]), 'Note must follow responses'
    return note


def source_attachments(heading, config, n):
    result = []
    siblings = list(heading.find_next_siblings())
    for item in config.get('sourceSectionAttachments', {}).get(str(n), []):
        original = siblings[item['siblingIndex']]
        assert not any(x.name == 'h2' for x in siblings[:item['siblingIndex']+1])
        assert hashlib.sha256(str(original).encode()).hexdigest() == item['sha256']
        clone = copy.deepcopy(original)
        for el in [clone, *clone.find_all(True)]:
            el.attrs = {k: v for k, v in el.attrs.items() if k in ('href', 'src', 'alt', 'colspan', 'rowspan')}
        for index, im in enumerate(clone.select('img')):
            override = item.get('imageOverrides', {}).get(str(index))
            if override:
                assert im['src'] == override['sourceUrl']
                im['src'] = override['url']
                im['alt'] = override['alt']
            im['style'] = 'max-width:100%;height:auto'
        clone['data-source-attachment'] = f"{n}.{item['siblingIndex']}"
        result.append(clone)
    return result


def outer_source_nodes(source, config, position):
    """Preserve explicitly selected source framing outside prompt responses."""
    result = []
    for i, item in enumerate(config.get('sourceOuterNodes', {}).get(position, [])):
        matches = source.select(item['selector'])
        assert len(matches) == 1
        original = matches[0]
        assert hashlib.sha256(str(original).encode()).hexdigest() == item['sha256']
        assert not original.select('h2, .wp-block-column'), 'Framing cannot swallow responses'
        clone = copy.deepcopy(original)
        for el in [clone, *clone.find_all(True)]:
            el.attrs = {k: v for k, v in el.attrs.items() if k in ('href', 'src', 'alt')}
        for im in clone.select('img'):
            im['alt'] = item['alt']
            im['style'] = 'max-width:100%;height:auto'
        clone['data-source-outer'] = f'{position}.{i}'
        result.append(clone)
    return result


def tag(soup, name, value=None, **attrs):
    node = soup.new_tag(name, attrs=attrs)
    if value is not None:
        node.string = value
    return node


def readable_math(original, config):
    """Explicitly transcribe legacy equation images without changing block order."""
    col = copy.deepcopy(original)
    mapping = config.get('mathImageText', {})
    if mapping:
        for image in col.select('img.latex'):
            alt = image.get('alt', '')
            assert alt in mapping, ('Unreviewed formula', alt)
            span = BeautifulSoup('<span class="source-math"></span>', 'html.parser').span
            span.string = mapping[alt]
            image.replace_with(span)
    return col


def edited_column(original, n, c, config):
    col = readable_math(original, config)
    if config.get('removeDecorativeImages'):
        for figure in col.select('figure:has(img)'):
            assert not figure.get_text(strip=True)
            figure.decompose()
        for blank in col.find_all(string=lambda value: not value.strip()):
            blank.extract()
    for el in [col, *col.find_all(True)]:
        el.attrs = {k: v for k, v in el.attrs.items()
                    if k in ('href', 'colspan', 'rowspan', 'start')}
    col['class'] = ['original-response']
    col['data-source-column'] = str(c)
    for i, (old_frame, new_frame) in enumerate(zip(original.find_all('iframe'), col.find_all('iframe'))):
        key = f'{n}.{c}.video{i}'
        item = config.get('sourceVideoLinks', {}).get(key)
        if item:
            assert old_frame['src'] == item['sourceUrl']
            assert item['url'].startswith('https://www.youtube.com/watch?v=')
            assert old_frame['src'].split('/embed/')[1].split('?')[0] == item['url'].split('watch?v=')[1]
            link = BeautifulSoup('<a></a>', 'html.parser').a
            link['href'] = item['url']
            link['data-source-video'] = key
            link.string = item['label']
            new_frame.replace_with(link)
    source_images = [(i, im) for i, im in enumerate(original.find_all('img'))
                     if not (config.get('mathImageText') and 'latex' in im.get('class', []))]
    for (i, old_image), new_image in zip(source_images, col.find_all('img')):
        key = f'{n}.{c}.img{i}'
        if key in config.get('sourceImageDescriptions', {}):
            override = config.get('sourceImageReplacements', {}).get(key)
            if override:
                assert override['sourceUrl'] == old_image['src']
            new_image['src'] = override['url'] if override else old_image['src']
            new_image['alt'] = config['sourceImageDescriptions'][key]
            new_image['style'] = 'max-width:100%;height:auto'
    for item in config.get('bareTextReplacements', {}).get(f'{n}.{c}', []):
        matches = col.find_all(string=lambda value: str(value) == item['before'])
        assert len(matches) == 1, 'Bare source text must match exactly once'
        node = matches[0]
        assert not any(parent.name in TAGS or parent.name == 'details' for parent in node.parents)
        node.replace_with(item['after'])
    nodes = col.find_all(TAGS)
    for k, node in enumerate(nodes):
        node['data-source-node'] = f'{n}.{c}.{k}'
    for k, node in enumerate(nodes):
        key = f'{n}.{c}.{k}'
        if key in config.get('leadingTextReplacements', {}):
            # A question can contain a nested list of options. Edit only its
            # leading text, preserving every original option and its address.
            children = list(node.contents)
            boundary = next(i for i, child in enumerate(children)
                            if getattr(child, 'name', None) in ('ul', 'ol'))
            assert all(not getattr(child, 'find_all', lambda *a: [])(TAGS)
                       for child in children[:boundary])
            for child in children[:boundary]:
                child.extract()
            # Like whole-block edits, a reviewed lead can contain inline markup.
            lead = BeautifulSoup(config['leadingTextReplacements'][key] + '\n', 'html.parser')
            for index, child in enumerate(list(lead.contents)):
                node.insert(index, child)
        if key in config.get('trailingTextReplacements', {}):
            # Some source examples place their explanation after a nested
            # dialogue list. Revise that explanation without losing the turns.
            item = config['trailingTextReplacements'][key]
            children = list(node.contents)
            boundary = max(i for i, child in enumerate(children)
                           if getattr(child, 'name', None) in ('ul', 'ol'))
            tail = children[boundary + 1:]
            assert all(getattr(child, 'name', None) not in TAGS
                       and not getattr(child, 'find_all', lambda *a: [])(TAGS)
                       for child in tail), ('Trailing edit would remove source descendants', key)
            before = ''.join(child.get_text() if hasattr(child, 'get_text') else str(child)
                             for child in tail).strip()
            assert before == item['before'], ('Trailing source text mismatch', key)
            for child in tail:
                child.extract()
            node.append('\n' + item['after'])
        if key in config['replacements']:
            assert not node.find_all(TAGS), ('Replacement would remove source descendants', key)
            node.clear()
            for child in list(BeautifulSoup(config['replacements'][key], 'html.parser').contents):
                node.append(child)
    for key, value in config.get('curatorPromptNodes', {}).items():
        if key.startswith(f'{n}.{c}.'):
            node = col.select_one(f'[data-source-node="{key}"]')
            assert node is not None and node.get_text() == value
            assert key not in config['replacements'] and key not in config.get('leadingTextReplacements', {})
            assert key not in config.get('trailingTextReplacements', {})
            node['class'] = ['original-curator-prompt']
            label = BeautifulSoup('<h4>Curator follow-up · original wording</h4>', 'html.parser').h4
            node.insert_before(label)
    for i, answer in enumerate(col.find_all('details')):
        key = f'{n}.{c}.answer{i}'
        if key in config.get('bareAnswerReplacements', {}):
            assert not answer.find_all(TAGS)
            assert not any(parent.name in TAGS for parent in answer.parents)
            summary = answer.summary.extract()
            answer.clear()
            answer.append(summary)
            answer.append(config['bareAnswerReplacements'][key])
    for key in config.get('hiddenEmptySourceListNodes', []):
        if key.startswith(f'{n}.{c}.'):
            node = col.select_one(f'[data-source-node="{key}"]')
            assert node is not None and node.name == 'li' and not node.get_text(strip=True)
            assert not node.find(True), 'An empty source item cannot contain an image or other element'
            assert node.parent.name in ('ol', 'ul') and not node.parent.get_text(strip=True)
            assert node.parent.find_all('li', recursive=False) == [node]
            # Keep the source address for verification, without displaying an empty number.
            node.parent['hidden'] = ''
    cell_edits = config.get('tableCellReplacements', {})
    for t, table in enumerate(col.find_all('table')):
        for r, row in enumerate(table.find_all('tr')):
            for cell_index, cell in enumerate(row.find_all(['th', 'td'], recursive=False)):
                key = f'{n}.{c}.table{t}.{r}.{cell_index}'
                if key in cell_edits:
                    assert not cell.find_all(TAGS)
                    cell.clear()
                    for child in list(BeautifulSoup(cell_edits[key], 'html.parser').contents):
                        cell.append(child)
    for key, value in config.get('listItemContinuations', {}).items():
        if key.startswith(f'{n}.{c}.'):
            node = col.select_one(f'[data-source-node="{key}"]')
            assert node is not None and node.name == 'li'
            addition = BeautifulSoup('<li></li>', 'html.parser').li
            addition['data-source-addition'] = key
            for child in list(BeautifulSoup(value, 'html.parser').contents):
                addition.append(child)
            node.insert_after(addition)
    for key in config.get('splitNestedAnswerItems', []):
        if key.startswith(f'{n}.{c}.'):
            node = col.select_one(f'[data-source-node="{key}"]')
            nested = node.find('ul', recursive=False)
            assert node.name == 'li' and nested is not None
            addition = BeautifulSoup('<li></li>', 'html.parser').li
            addition['data-source-addition'] = key
            addition.append(nested.extract())
            node.insert_after(addition)
    appendices = config.get('responseAppendices', {}).get(f'{n}.{c}', [])
    # A single HTML fragment must be parsed whole, never character by character.
    if isinstance(appendices, str):
        appendices = [appendices]
    for value in appendices:
        for child in list(BeautifulSoup(value, 'html.parser').contents):
            col.append(child)
    if config.get('disclosureParagraphsAsDiv'):
        for p in col.select('p:has(> details)'):
            p.name = 'div'
    for h in col.find_all('h4'):
        h.name = 'h5'
    for h in col.find_all('h3'):
        h.name = 'h4'
    if f'{n}.{c}' in config.get('emptyEmbeddedHeadings', []):
        empty = [h for h in col.select('h2') if not h.get_text(strip=True)]
        assert len(empty) == 1 and not empty[0].find(['img', 'iframe'])
        previous = empty[0].previous_sibling
        if isinstance(previous, str) and not previous.strip():
            previous.extract()
        empty[0].decompose()
    embedded = config.get('embeddedPrompts', {}).get(f'{n}.{c}', [])
    if embedded:
        headings = col.find_all('h2')
        assert [h.get_text() for h in headings] == embedded
        for index, h in enumerate(headings, 1):
            h.name = 'h4'
            h['class'] = ['original-embedded-prompt']
            h['id'] = f'follow-up-{n}-{c}-{index}'
    supplementary = config.get('supplementarySourceTerm')
    if supplementary and supplementary.startswith(f'{n}.{c}.'):
        node = col.select_one(f'[data-source-node="{supplementary}"]')
        assert node is not None and node.name == 'li'
        listing = node.parent
        assert listing.name == 'ol' and listing.find_all('li', recursive=False)[-1] is node
        spacing = node.previous_sibling
        if isinstance(spacing, str) and not spacing.strip():
            spacing.extract()
        node.extract()
        node.name = 'p'
        node['class'] = ['supplementary-source-term']
        listing.insert_after(node)
    starts = config.get('orderedListStarts', {}).get(f'{n}.{c}')
    if starts is not None:
        lists = col.find_all('ol')
        assert len(lists) == len(starts)
        for ol, start in zip(lists, starts):
            ol['start'] = str(start)
    for index in config.get('manuallyNumberedLists', {}).get(f'{n}.{c}', []):
        ol = col.find_all('ol')[index]
        for number, li in enumerate(ol.find_all('li', recursive=False), 1):
            assert text(li).startswith(f'{number}. ')
        ol['style'] = 'list-style:none;padding-left:0'
    for group in config.get('joinedParagraphs', {}).get(f'{n}.{c}', []):
        # Keep each source address while honoring a prompt for one paragraph.
        paragraphs = [col.select_one(f'[data-source-node="{n}.{c}.{k}"]') for k in group]
        assert len(paragraphs) > 1 and all(p is not None and p.name == 'p' for p in paragraphs)
        assert all(p.parent is col and not p.find_all(TAGS) for p in paragraphs)
        assert list(paragraphs[0].find_next_siblings('p', limit=len(group)-1)) == paragraphs[1:]
        for paragraph in paragraphs[1:]:
            gap = paragraph.previous_sibling
            if isinstance(gap, str) and not gap.strip():
                gap.extract()
            paragraph.name = 'span'
            paragraphs[0].append(' ')
            paragraphs[0].append(paragraph.extract())
    if f'{n}.{c}' in config.get('compactResponseParagraphs', {}):
        # Explicit exception for an original answer that ignored a short-paragraph prompt.
        # Preserve every source address and its order while changing only the wrappers.
        indexes = config['compactResponseParagraphs'][f'{n}.{c}']
        blocks = col.select('[data-source-node]')
        assert [x['data-source-node'] for x in blocks] == [f'{n}.{c}.{k}' for k in indexes]
        assert all(not x.select('[data-source-node]') for x in blocks)
        assert all(x.name in ('p', 'li') for x in blocks)
        paragraph = BeautifulSoup('<p></p>', 'html.parser').p
        for i, block in enumerate(blocks):
            if i:
                paragraph.append(' ')
            block.name = 'span'
            paragraph.append(block.extract())
        assert not col.get_text(strip=True), 'Compaction would discard untracked source text'
        col.clear()
        col.append(paragraph)
    format_quizzes(col)
    turns = config.get('dialogues', {}).get(f'{n}.{c}', {}).get('sourceTurnNodes', [])
    speakers = CASTS.get(Path(config.get('pageFile', '')).parent.name, {}).get(n)
    format_response_headings(col, original, TAGS, turns, speakers)
    return col


def render(config):
    source = BeautifulSoup((DATA / config['snapshot']).read_text(), 'html.parser')
    original = sections(source, config)
    assert len(original) == len(config['headings'])
    assert all(len(cols) == len(labels_for(config, n))
               for n, (_, cols) in enumerate(original, 1))
    appendices = config.get('sourceAppendices', [])
    all_headings = source.select('h2')
    embedded_count = sum(len(values) for values in config.get('embeddedPrompts', {}).values())
    response_headings = config.get('embeddedResponseHeadings', {})
    for address, values in response_headings.items():
        n, c = map(int, address.split('.'))
        assert [h.get_text() for h in original[n-1][1][c-1].select('h2')] == values
    response_heading_count = sum(len(values) for values in response_headings.values())
    assert len(original) + len(appendices) + len(config.get('pairedResponseHeadingIndexes', {})) + embedded_count + response_heading_count + len(config.get('emptyEmbeddedHeadings', [])) == len(all_headings)
    for appendix in appendices:
        assert all_headings[appendix['headingIndex']].get_text() == appendix['heading']
    shell = subprocess.check_output(['git', 'show', f"{config['shellRevision']}:{config['pageFile']}"], cwd=ROOT, text=True)
    soup = BeautifulSoup(shell, 'html.parser')
    for node in soup.find_all(string=lambda n: isinstance(n, Comment)):
        if ('AUTO-GENERATED BY scripts/build_archive.py' in node
                or 'EDITORIALLY MAINTAINED:' in node):
            node.replace_with(Comment(f" EDITORIALLY MAINTAINED: original-preserving cycle 8; WordPress post {config['wordpressId']} "))
    body = soup.select_one('.article-body')
    # Navigation is site chrome, never a source for responses.
    route = body.select_one('#reader-route').extract()
    # Older shell revisions predate the current reading-path heading.
    old_heading = route.find('h2', string='If the page clicked, continue here')
    if old_heading:
        old_heading.string = 'If the page resonated, continue here'
    future = body.select_one('#future-branches').extract()
    body.clear()
    intro = tag(soup, 'section', **{'class': 'article-section', 'id': 'source-texture'})
    intro.append(tag(soup, 'h2', config['introHeading']))
    intro.append(tag(soup, 'p', config['intro']))
    p = tag(soup, 'p')
    p.append(tag(soup, 'a', config['sourceLabel'], href=config['sourceUrl']))
    intro.append(p)
    if config.get('highlights'):
        intro.append(tag(soup, 'h3', 'Highlights · edited summary'))
        highlights = tag(soup, 'ul', **{'class': 'source-highlights'})
        for value in config['highlights']:
            highlights.append(tag(soup, 'li', value))
        intro.append(highlights)
    body.append(intro)
    body.append(route)
    for node in outer_source_nodes(source, config, 'before'):
        body.append(node)
    ledger = soup.select_one('.prompt-ledger ol')
    ledger.clear()
    for n, (heading, cols) in enumerate(original, 1):
        prompt = original_prompt(heading, config, n)
        li = tag(soup, 'li')
        a = tag(soup, 'a', **{'class': 'prompt-ledger__link', 'href': f'#prompt-{n}'})
        a.append(tag(soup, 'span', str(n), **{'class': 'prompt-number', 'aria-hidden': 'true'}))
        a.append(tag(soup, 'span', prompt, **{'class': 'prompt-ledger__text'}))
        li.append(a)
        ledger.append(li)
        section = tag(soup, 'section', **{'class': 'article-section article-section--prompt', 'id': f'prompt-{n}'})
        meta = tag(soup, 'div', **{'class': 'article-section__meta'})
        meta.append(tag(soup, 'span', str(n), **{'class': 'prompt-number article-section__number', 'aria-hidden': 'true'}))
        is_heading = n in config.get('nonPromptSections', [])
        meta.append(tag(soup, 'span', 'Original response heading' if is_heading else 'Original prompt · edited responses'))
        section.append(meta)
        p = tag(soup, 'p', **{'class': 'article-section__prompt'})
        p.append(tag(soup, 'span', 'Response heading:' if is_heading else f'Prompt {n}:'))
        p.append(' ')
        p.append(tag(soup, 'span', prompt, **{'class': 'original-prompt-text'}))
        section.append(p)
        title = config['headings'][n-1]
        # A copied source heading should retain the same boundaries as the prompt.
        if title == heading.get_text():
            title = prompt_text(heading)
        section.append(tag(soup, 'h2', title))
        for k, original_preamble in enumerate(preamble_nodes(heading, config, n)):
            if k == config.get('promptContinuationPreambleIndexes', {}).get(str(n)):
                continue
            preamble = copy.deepcopy(original_preamble)
            image_origin = config.get('preambleImageOrigins', {}).get(f'{n}.{k}')
            kept_attributes = ('href', 'src', 'alt', 'width', 'height') if image_origin else ('href',)
            for el in [preamble, *preamble.find_all(True)]:
                el.attrs = {key: value for key, value in el.attrs.items() if key in kept_attributes}
            if image_origin:
                assert original_preamble.img[image_origin['sourceAttribute']] == image_origin['url']
                rendered_url = image_origin.get('recoveredUrl', image_origin['url'])
                if 'recoveredUrl' in image_origin:
                    assert image_origin['url'].startswith('https://byteseismic.com/wp-content/uploads/')
                    assert rendered_url == image_origin['url'].replace('https://byteseismic.com/', 'https://byteseismic.wordpress.com/', 1)
                preamble.img['src'] = rendered_url
                preamble.img['alt'] = image_origin['alt']
                max_width = image_origin.get('maxWidth', '189px')
                assert max_width in ('189px', '100%')
                preamble.img['style'] = f'max-width:{max_width};height:auto'
            iframe_url = config.get('preambleIframeOrigins', {}).get(f'{n}.{k}')
            if iframe_url:
                assert len(original_preamble.find_all('iframe')) == 1
                assert original_preamble.iframe['src'] == iframe_url
                assert iframe_url.startswith('https://www.youtube.com/embed/')
                preamble.iframe.attrs = dict(original_preamble.iframe.attrs)
                preamble.iframe['title'] = 'Video included in the original WordPress post'
                preamble.iframe['style'] = 'border:0;max-width:100%'
            preamble['data-source-preamble'] = f'{n}.{k}'
            if preamble.name == 'p' and n not in CASTS.get(Path(config['pageFile']).parent.name, {}):
                format_block(preamble)
            if preamble.name in ('ul', 'ol'):
                for item in preamble.find_all('li'):
                    format_block(item)
            section.append(preamble)
        for c, col in enumerate(cols, 1):
            edited = edited_column(col, n, c, config)
            dialogue = config.get('dialogues', {}).get(f'{n}.{c}')
            if dialogue:
                turns = [edited.select_one(f'[data-source-node="{n}.{c}.{k}"]')
                         for k in dialogue['sourceTurnNodes']]
                lines = tag(soup, 'ol', **{'class': 'source-dialogue'})
                groups = dialogue.get('sourceTurnGroups', [[k] for k in dialogue['sourceTurnNodes']])
                assert [k for group in groups for k in group] == dialogue['sourceTurnNodes']
                turn_map = dict(zip(dialogue['sourceTurnNodes'], turns))
                for group in groups:
                    li = tag(soup, 'li')
                    for k in group:
                        li.append(turn_map[k].extract())
                    lines.append(li)
                for value in dialogue.get('continuation', []):
                    li = tag(soup, 'li')
                    li.append(tag(soup, 'p', value))
                    lines.append(li)
                edited.append(lines)
            label = labels_for(config, n)[c-1]
            display = config.get('sectionResponseLabels', {}).get(f'{n}.{c}', label + ' response · editorial edition')
            edited.insert(0, tag(soup, 'h3', display))
            section.append(edited)
        afterword = section_afterword(source, heading, config, n)
        if afterword:
            note = tag(soup, 'aside', **{'class': 'original-curator-afterword',
                                       'data-source-id': afterword['sourceId']})
            note.append(tag(soup, 'p', afterword['editorialContext']))
            note.append(tag(soup, 'p', afterword['text'],
                            **{'class': 'original-curator-text'}))
            section.append(note)
        for attachment in source_attachments(heading, config, n):
            section.append(attachment)
        body.append(section)
    bonus = config.get('sourceBonusExchange')
    if bonus:
        heading = source.find(id=bonus['sourceHeadingId'])
        assert heading is not None and heading.name == 'h4'
        assert heading.get_text() == bonus['prompt']
        figure = heading.find_next_sibling()
        comment = figure.find_next_sibling()
        assert figure.name == 'figure' and comment.name == 'p'
        assert comment.get_text() == bonus['curatorComment']
        n = len(original) + 1
        li = tag(soup, 'li')
        a = tag(soup, 'a', **{'class': 'prompt-ledger__link', 'href': f'#prompt-{n}'})
        a.append(tag(soup, 'span', str(n), **{'class': 'prompt-number', 'aria-hidden': 'true'}))
        a.append(tag(soup, 'span', heading.get_text(), **{'class': 'prompt-ledger__text'}))
        li.append(a)
        ledger.append(li)
        section = tag(soup, 'section', **{'class': 'article-section article-section--prompt', 'id': f'prompt-{n}'})
        p = tag(soup, 'p', **{'class': 'article-section__prompt'})
        p.append(tag(soup, 'span', f'Prompt {n}:'))
        p.append(' ')
        p.append(tag(soup, 'span', heading.get_text(), **{'class': 'original-prompt-text'}))
        section.append(p)
        section.append(tag(soup, 'h2', 'Original image response and curator comment'))
        image = copy.deepcopy(figure)
        for el in [image, *image.find_all(True)]:
            el.attrs = {k: v for k, v in el.attrs.items() if k in ('src', 'srcset', 'sizes', 'width', 'height', 'alt', 'loading')}
        image.img['alt'] = bonus['alt']
        if bonus.get('useSourceImageOrigin'):
            # WordPress records its working media origin beside the expired custom-domain URL.
            image.img['src'] = figure.img['data-large-file']
            image.img.attrs.pop('srcset', None)
        image.img['style'] = 'max-width:100%;height:auto'
        image.append(tag(soup, 'figcaption', 'Original 2024 image response; retained as part of the conversation.'))
        section.append(image)
        section.append(tag(soup, 'p', comment.get_text(), **{'class': 'curator-comment'}))
        body.append(section)
    for appendix in appendices:
        section = tag(soup, 'section', **{'class': 'article-section', 'id': appendix['id']})
        section.append(tag(soup, 'h2', appendix['heading']))
        figure = copy.deepcopy(all_headings[appendix['headingIndex']].find_next_sibling())
        assert figure.name == 'figure'
        for el in [figure, *figure.find_all(True)]:
            el.attrs = {k: v for k, v in el.attrs.items()
                        if k in ('src', 'srcset', 'sizes', 'width', 'height', 'alt', 'loading')}
        figure.img['alt'] = appendix['alt']
        figure.img['style'] = 'max-width:100%;height:auto'
        figure.append(tag(soup, 'figcaption', appendix['caption']))
        section.append(figure)
        body.append(section)
    for node in outer_source_nodes(source, config, 'after'):
        body.append(node)
    body.append(future)
    for label, value in config.get('pageSignals', {}).items():
        matches = [item for item in soup.select('.page-signals__item')
                   if text(item.select_one('.page-signals__label')) == label]
        assert len(matches) == 1, label
        matches[0].select_one('.page-signals__value').string = value
    description = config['description']
    soup.select_one('.article-standfirst').string = description
    for name in ['description', 'og:description', 'twitter:description']:
        node = soup.find('meta', attrs={'name': name}) or soup.find('meta', attrs={'property': name})
        if node:
            node['content'] = description
    for node in soup.select('meta[property="article:modified_time"]'):
        node['content'] = config['date']
    for node in soup.select('script[type="application/ld+json"]'):
        data = json.loads(node.string or '{}')
        if data.get('@type') == 'Article':
            data.update(dateModified=config['date'], description=description)
            node.string = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
    format_speakers(soup, Path(config['pageFile']).parent.name)
    return display_html('\n'.join(line.rstrip() for line in str(soup).splitlines()) + '\n')


def verify(config, rendered):
    raw = (DATA / config['snapshot']).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == config['sourceSha256']
    source = BeautifulSoup(raw, 'html.parser')
    original = sections(source, config)
    soup = BeautifulSoup(rendered, 'html.parser')
    verify_and_remove_speaker_formatting(soup, Path(config['pageFile']).parent.name)
    if config.get('highlights'):
        assert [x.get_text() for x in soup.select('.source-highlights > li')] == [prose(v) for v in config['highlights']]
    prompts = [original_prompt(h, config, n) for n, (h, _) in enumerate(original, 1)]
    bonus = config.get('sourceBonusExchange')
    if bonus:
        source = BeautifulSoup(raw, 'html.parser')
        heading = source.find(id=bonus['sourceHeadingId'])
        assert heading.get_text() == bonus['prompt']
        prompts.append(heading.get_text())
        actual = soup.select_one(f'#prompt-{len(prompts)}')
        figure = heading.find_next_sibling()
        expected_src = figure.img['data-large-file'] if bonus.get('useSourceImageOrigin') else figure.img['src']
        assert actual.img['src'] == expected_src
        if bonus.get('useSourceImageOrigin'):
            assert not actual.img.has_attr('srcset')
        assert actual.select_one('.curator-comment').get_text() == figure.find_next_sibling().get_text() == bonus['curatorComment']
        assert [s['id'] for s in soup.select('.article-section--prompt')] == [f'prompt-{n}' for n in range(1, len(prompts) + 1)]
    for n, (h, _) in enumerate(original, 1):
        afterword = section_afterword(source, h, config, n)
        actual_afterwords = soup.select(f'#prompt-{n} .original-curator-afterword')
        assert len(actual_afterwords) == (1 if afterword else 0)
        if afterword:
            note = actual_afterwords[0]
            assert note['data-source-id'] == afterword['sourceId']
            assert [p.get_text() for p in note.find_all('p', recursive=False)] == [
                afterword['editorialContext'], afterword['text']]
            assert note.parent is soup.select_one(f'#prompt-{n}')
            assert note.find_next_sibling() is None, 'Curator note must follow both responses'
            assert note.find_previous_sibling().get('class') == ['original-response']
        assert [str(x) for x in soup.select(f'#prompt-{n} [data-source-attachment]')] == [
            str(x) for x in source_attachments(h, config, n)]
        old_preambles = [p for k, p in enumerate(preamble_nodes(h, config, n))
                         if k != config.get('promptContinuationPreambleIndexes', {}).get(str(n))]
        new_preambles = soup.select(f'#prompt-{n} [data-source-preamble]')
        assert [display_node(x).get_text() for x in old_preambles] == [x.get_text() for x in new_preambles]
        assert [a.get('href') for p in old_preambles for a in p.find_all('a')] == [a.get('href') for p in new_preambles for a in p.find_all('a')]
        for p in new_preambles:
            iframe_url = config.get('preambleIframeOrigins', {}).get(p['data-source-preamble'])
            if iframe_url:
                old = next(x for x in old_preambles if x.find('iframe') and x.iframe.get('src') == iframe_url)
                assert p.iframe is not None and p.iframe['src'] == old.iframe['src']
                for attr in ('sandbox', 'allowfullscreen', 'width', 'height', 'loading'):
                    assert p.iframe.get(attr) == old.iframe.get(attr)
                assert p.iframe['title'] == 'Video included in the original WordPress post'
            image_origin = config.get('preambleImageOrigins', {}).get(p['data-source-preamble'])
            if image_origin:
                assert p.img is not None, 'Original preamble illustration missing'
                assert p.img['src'] == image_origin.get('recoveredUrl', image_origin['url']) and p.img['alt'] == image_origin['alt']
                assert p.img['style'] == f"max-width:{image_origin.get('maxWidth', '189px')};height:auto"
    assert prompts == [n.get_text() for n in soup.select('.original-prompt-text')]
    assert prompts == [n.get_text() for n in soup.select('.prompt-ledger__text')]
    for position in ('before', 'after'):
        expected_outer = outer_source_nodes(source, config, position)
        actual_outer = soup.select(f'[data-source-outer^="{position}."]')
        assert [str(x) for x in actual_outer] == [str(x) for x in expected_outer]
        for node in actual_outer:
            assert node.parent is soup.select_one('.article-body')
            prompts_in_body = soup.select('.article-section--prompt')
            siblings = list(node.parent.children)
            if position == 'before':
                assert siblings.index(node) < siblings.index(prompts_in_body[0])
            else:
                assert siblings.index(node) > siblings.index(prompts_in_body[-1])
    used = set()
    retained = changed = 0
    for n, (_, cols) in enumerate(original, 1):
        for c, col in enumerate(cols, 1):
            # Only normalize the independently reconstructed source. Compare the
            # published markup verbatim so missing corrections still fail.
            expected = display_node(edited_column(col, n, c, config))
            actual = soup.select_one(f'#prompt-{n} .original-response[data-source-column="{c}"]')
            embedded = config.get('embeddedPrompts', {}).get(f'{n}.{c}', [])
            if embedded:
                assert [h.get_text() for h in col.find_all('h2')
                        if h.get_text(strip=True) or f'{n}.{c}' not in config.get('emptyEmbeddedHeadings', [])] == embedded
                assert [h.get_text() for h in actual.select('.original-embedded-prompt')] == [
                    h.get_text() for h in expected.select('.original-embedded-prompt')]
            actual_nodes = actual.select('[data-source-node]')
            expected_nodes = expected.select('[data-source-node]')
            assert [x['data-source-node'] for x in actual_nodes] == [x['data-source-node'] for x in expected_nodes]
            for old, want, got in zip(display_node(readable_math(col, config)).find_all(TAGS), expected_nodes, actual_nodes):
                key = got['data-source-node']
                assert str(got) == str(want), key
                if (key in config['replacements'] or key in config.get('leadingTextReplacements', {})
                        or key in config.get('trailingTextReplacements', {})):
                    used.add(key)
                    changed += 1
                else:
                    assert own_text(old) == own_text(got), key
                    retained += 1
            assert [(x.name, len(x.find_all('li', recursive=False))) for x in expected.find_all(['ol', 'ul'])] == [(x.name, len(x.find_all('li', recursive=False))) for x in actual.find_all(['ol', 'ul']) if 'source-dialogue' not in x.get('class', [])]
            assert len(col.find_all('table')) == len(actual.find_all('table'))
            assert len(col.find_all('details')) == len(actual.find_all('details')), (n, c, 'answer disclosure count')
            for t, (old_table, new_table) in enumerate(zip(col.find_all('table'), actual.find_all('table'))):
                assert len(old_table.find_all('tr')) == len(new_table.find_all('tr'))
                for r, (old_row, new_row) in enumerate(zip(old_table.find_all('tr'), new_table.find_all('tr'))):
                    old_cells = old_row.find_all(['th', 'td'], recursive=False)
                    new_cells = new_row.find_all(['th', 'td'], recursive=False)
                    assert len(old_cells) == len(new_cells)
                    for i, (old_cell, new_cell) in enumerate(zip(old_cells, new_cells)):
                        key = f'{n}.{c}.table{t}.{r}.{i}'
                        if key in config.get('tableCellReplacements', {}):
                            used.add(key)
                        else:
                            assert text(old_cell) == text(new_cell), key
            assert [ol.get('start', '1') for ol in expected.find_all('ol')] == [
                ol.get('start', '1') for ol in actual.find_all('ol')
                if 'source-dialogue' not in ol.get('class', [])]
            for i, (old_answer, new_answer) in enumerate(zip(col.find_all('details'), actual.find_all('details'))):
                key = f'{n}.{c}.answer{i}'
                if key in config.get('bareAnswerReplacements', {}):
                    assert new_answer.summary.get_text() == old_answer.summary.get_text()
                    assert new_answer.get_text() == old_answer.summary.get_text() + config['bareAnswerReplacements'][key]
                    used.add(key)
            dialogue = config.get('dialogues', {}).get(f'{n}.{c}')
            if dialogue:
                lines = actual.select_one('.source-dialogue').find_all('li', recursive=False)
                groups = dialogue.get('sourceTurnGroups', [[k] for k in dialogue['sourceTurnNodes']])
                source_count = len(groups)
                assert [[node['data-source-node'] for node in line.select('[data-source-node]')]
                        for line in lines[:source_count]] == [
                            [f'{n}.{c}.{k}' for k in group] for group in groups]
                assert [text(line) for line in lines[source_count:]] == dialogue.get('continuation', [])
            else:
                # Also check explicitly added material, such as a missing key
                # or a split list item; source-node checks alone cannot do so.
                clone = copy.deepcopy(actual)
                clone.find('h3', recursive=False).decompose()
                assert '\n'.join(line.rstrip() for line in str(clone).splitlines()) == '\n'.join(line.rstrip() for line in str(expected).splitlines()), (n, c, 'complete response mismatch')
    edits = (set(config['replacements']) | set(config.get('leadingTextReplacements', {}))
             | set(config.get('trailingTextReplacements', {}))
             | set(config.get('tableCellReplacements', {})) | set(config.get('bareAnswerReplacements', {})))
    assert used == edits, ('Unused edits', edits - used)
    if config.get('mathImageText'):
        assert {im.get('alt', '') for _, cols in original for col in cols for im in col.select('img.latex')} == set(config['mathImageText'])
    image_keys = set()
    for n, (_, cols) in enumerate(original, 1):
        for c, col in enumerate(cols, 1):
            actual = soup.select_one(f'#prompt-{n} .original-response[data-source-column="{c}"]')
            for i, old_image in enumerate(col.find_all('img')):
                key = f'{n}.{c}.img{i}'
                if key in config.get('sourceImageDescriptions', {}):
                    visible_index = sum(1 for im in col.find_all('img')[:i]
                                        if not (config.get('mathImageText') and 'latex' in im.get('class', [])))
                    new_image = actual.find_all('img')[visible_index]
                    override = config.get('sourceImageReplacements', {}).get(key)
                    assert new_image['src'] == (override['url'] if override else old_image['src'])
                    assert new_image['alt'] == config['sourceImageDescriptions'][key]
                    image_keys.add(key)
    assert image_keys == set(config.get('sourceImageDescriptions', {}))
    for appendix in config.get('sourceAppendices', []):
        old = BeautifulSoup(raw, 'html.parser').select('h2')[appendix['headingIndex']].find_next_sibling()
        new = soup.select_one('#' + appendix['id'])
        assert new.h2.get_text() == appendix['heading']
        assert new.img['src'] == old.img['src']
    checks = {}
    for check in config['countChecks']:
        observed = [len(node.find_all(check['child'], recursive=check.get('recursive', False))) for node in soup.select(check['selector'])]
        assert observed == check['expected'], (check, observed)
        checks[check['name']] = observed
    ids = [x['id'] for x in soup.select('[id]')]
    assert all(count == 1 for count in Counter(ids).values())
    for a in soup.select('a[href^="#"]'):
        assert soup.find(id=a['href'][1:]), a['href']
    assert f"EDITORIALLY MAINTAINED: original-preserving cycle 8; WordPress post {config['wordpressId']}" in rendered
    assert 'AUTO-GENERATED BY scripts/build_archive.py' not in rendered
    for label, value in config.get('pageSignals', {}).items():
        items = [item for item in soup.select('.page-signals__item')
                 if text(item.select_one('.page-signals__label')) == label]
        assert len(items) == 1 and text(items[0].select_one('.page-signals__value')) == value
    return {'pagePath': '/' + config['pageFile'].removesuffix('index.html'),
            'sourceSha256': config['sourceSha256'], 'originalPrompts': len(config.get('curatorPromptNodes', {})) + len(prompts) - len(config.get('nonPromptSections', [])) + sum(len(values) for values in config.get('embeddedPrompts', {}).values()),
            'curatorProsePrompts': len(config.get('curatorPromptNodes', {})),
            'originalHeadings': len(prompts),
            'sourceColumns': sum(len(cols) for _, cols in original),
            'modelResponses': sum(len(cols) for _, cols in original) - len(config.get('nonResponseColumns', [])), 'blocksRetainedVerbatim': retained,
            'tableCellsExplicitlyRevised': len(config.get('tableCellReplacements', {})),
            'blocksExplicitlyRevised': changed, 'bareAnswersExplicitlyRevised': len(config.get('bareAnswerReplacements', {})), 'promptOrderExact': True,
            'sourceBlockOrderExact': True,
            'listAndTableStructuresPreserved': not bool(config.get('splitNestedAnswerItems') or config.get('listItemContinuations') or config.get('responseAppendices') or config.get('compactResponseParagraphs')),
            'explicitListItemSplits': list(config.get('listItemContinuations', {})) + config.get('splitNestedAnswerItems', []),
            'explicitResponseAppendices': list(config.get('responseAppendices', {})),
            'formatChecks': checks, 'sha256': hashlib.sha256(rendered.encode()).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('slug')
    parser.add_argument('--write', action='store_true')
    args = parser.parse_args()
    config = json.loads((DATA / f'{args.slug}-edits.json').read_text())
    rendered = render(config)
    result = verify(config, rendered)
    if args.write:
        tracker = json.loads((ROOT / 'quality/editorial-audit-tracker.json').read_text())
        assert result['pagePath'] in [p['pagePath'] for p in tracker['currentBatch']['pages']]
        (ROOT / config['pageFile']).write_text(rendered)
    else:
        assert (ROOT / config['pageFile']).read_text() == rendered
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
