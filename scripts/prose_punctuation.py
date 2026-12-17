"""Display punctuation for the archive, leaving the WordPress snapshots intact."""
import copy
import html
import re

from bs4 import BeautifulSoup


def prompt_text(node):
    """Flatten line breaks, without inserting spaces around inline emphasis."""
    if not node.find('br'):
        return prose(node.get_text())
    copy_node = copy.deepcopy(node)
    for line in copy_node.find_all('br'):
        line.replace_with('\0')
    # Leave existing separators (including em spaces) untouched.
    text = re.sub(r'(?<=[^\s\0])\0+(?=[^\s\0])', ' ', copy_node.get_text())
    return prose(text.replace('\0', ''))


# A period inside an abbreviation, filename or URL isn't a sentence boundary.
# These are the sentence joins found in archived, already flattened headings.
JOINS = re.compile(
    r'(?<=\w)([.?!]”?)'
    r'(?=Introduce\b|Is\b|How\b|Should\b|I want\b|Continue\b|Elaborate\b|'
    r'Present\b|Responding\b|ChatGPT Prompt:|This (?:quote|highlights)\b|It critiques\b)'
)


def prose(value):
    """Correct text only. Preserve decimal points, initials, domains and notation."""
    if '://' in value:
        parts = re.split(r'(\w+://[^\s<>]+)', value)
        if len(parts) > 1:
            return ''.join(part if i % 2 else prose(part) for i, part in enumerate(parts))
    value = JOINS.sub(r'\1 ', value)
    value = re.sub(r'\?\((?=ChatGPT|The terms)', '? (', value)
    value = re.sub(r'(?<=[a-zA-Z_0-9”]) +([,;:?!]|\.(?![.\-]))(?=\s|”|$)', r'\1', value)
    value = re.sub(r'(?<=\S) {2,}(?=\S)', ' ', value)
    value = re.sub(r'(?<=[\w)])\.\?', '?', value)
    value = value.replace('United States (19th, and Bandwagon', 'United States (19th Century), and Bandwagon')
    value = value.replace('?. The links', '? The links').replace('?. Those pages', '? Those pages')
    value = re.sub(r'\?:(?= |$)', '?', value)
    value = value.replace('2023;2024 publication', '2023; 2024 publication')
    value = value.replace('rural,2019', 'rural, 2019').replace('Bolivia,42.1', 'Bolivia, 42.1')
    value = value.replace(':∀', ': ∀')
    if value.endswith('traditionally scientific fields?”') and '“' not in value:
        value = value[:-1]
    value = value.replace('2 —”My dog', '2 — “My dog').replace('Cogito —”I think', 'Cogito—“I think')
    if value.startswith('[His religion] is not very palatable') and value.endswith('?”'):
        value = '“' + value
    value = re.sub(r'(?<=\w) +”', '”', value)
    value = re.sub(r'(?<=[\w.?!])“(?=[.,? ]|$)', '”', value)
    value = re.sub(r'(?<=\w) +“(?=[.,?])', '”', value)
    value = value.replace('“killing the mood “', '“killing the mood”').replace('“explanation “', '“explanation”')
    value = value.replace('free and uncoerced choice. “.', 'free and uncoerced choice.”')
    value = value.replace('free and uncoerced choice. “ Knowing', 'free and uncoerced choice.” Knowing')
    value = value.replace('empirical evidence. “ You', 'empirical evidence.” You')
    value = re.sub('“ (?=Compassion|Moving a mountain|Even if successful|actions considered)', '“', value)
    value = value.replace('guidance. ”', 'guidance.”').replace('understand. ”', 'understand.”')
    value = re.sub(r'\.; (?=[A-Z])', '. ', value)
    value = value.replace('“ self-evident', '“self-evident')
    value = value.replace('“the provisional status of our beliefs “', '“the provisional status of our beliefs”')
    value = value.replace('( Briefly explain)', '(Briefly explain)')
    value = re.sub(r'\( (H|P\(H\|E\)|x̄|n|Z|Abduction|Sittlichkeit|credences) \)', r'(\1)', value)
    value = value.replace('…” )', '…”)')
    value = value.replace('1.A 2.C 3.C 4.C 5.C 6.B 7.B', '1. A 2. C 3. C 4. C 5. C 6. B 7. B')
    return value


# Match complete code examples and scripts before looking at any prose. Tags,
# including attributes with quoted angle brackets, are copied byte for byte.
PROTECTED = re.compile(
    r'<!--.*?-->|<(?P<name>script|style|pre|code|kbd|samp|textarea|math|svg|template)\b[^>]*>.*?</(?P=name)\s*>',
    re.S | re.I,
)
TAG = re.compile(r'<(?:[^<>"\x27]|"[^"]*"|\x27[^\x27]*\x27)*>')


def _passage(source):
    # Older thread lists include linked titles, sometimes ending in a period
    # just before the list separator. Limit this rule to the generated question.
    source = re.sub(
        r'<li><strong>Which of these threads matters most right now:</strong>.*?</li>',
        lambda m: m.group().replace('., ', ', '), source, flags=re.S,
    )
    source = source.replace(
        'Beneath representation lies blind striving, and much of human suffering comes from, '
        'He reads willing from the inside, then projects it across life, Arthur Schopenhauer?',
        '“Beneath representation lies blind striving, and much of human suffering comes from '
        'being driven by desires that can never stay satisfied for long”, '
        '“He reads willing from the inside, then projects it across life”, or “Arthur Schopenhauer”?',
    )
    # These labels and quotations straddle inline tags.
    source = re.sub(r'([.:])</strong>(?=[A-Z]|<span>r_mc)', r'\1</strong> ', source)
    source = source.replace('worldview.<strong>Ontic Response:', 'worldview. <strong>Ontic Response:')
    source = source.replace('Exclusive Control</strong>When', 'Exclusive Control:</strong> When')
    source = source.replace('UBI-Study</a><a ', 'UBI-Study</a> <a ')
    source = source.replace('?</strong>: ', '?</strong> ')
    source = source.replace('?</strong>. Those pages', '?</strong> Those pages')
    source = re.sub(r'(?<=[\w.?)])(</(?:strong|em|mark|span)>)“(?=[.?,<])', r'\1”', source)
    source = source.replace('( <strong>σ</strong> )', '(<strong>σ</strong>)')
    source = source.replace('reflect the <strong><em><strong>, </strong></em></strong>, and <strong>_</strong>',
                            'reflect the <strong>_</strong>, <strong>_</strong>, and <strong>_</strong>')
    source = source.replace('Can Prices be &amp;#8220;Unfair&amp;#8221;</h2>', 'Can Prices be “Unfair”?</h2>')
    output = []
    start = 0
    previous = ''
    for tag in TAG.finditer(source):
        text = source[start:tag.start()]
        if text:
            if previous == '<h2>' and ('&amp;#82' in text or '&amp;amp;' in text):
                text = html.escape(html.unescape(html.unescape(text)), quote=False)
            output.append(prose(text))
        previous = tag.group()
        output.append(previous)
        start = tag.end()
    output.append(prose(source[start:]))
    return ''.join(output)


def display_html(source):
    parts = []
    start = 0
    for block in PROTECTED.finditer(source):
        parts.extend((_passage(source[start:block.start()]), block.group()))
        start = block.end()
    parts.append(_passage(source[start:]))
    return ''.join(parts)


def display_node(node):
    """Apply the same display rules to an independently reconstructed source block."""
    raw = str(node)
    fixed = display_html(raw)
    return node if raw == fixed else BeautifulSoup(fixed, 'html.parser').find()
