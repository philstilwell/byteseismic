"""Format short introductory labels in archived responses, without rewriting prose."""
import re

from bs4 import NavigableString, Tag

# Keep labels separate from sentences introducing quotations, lists or equations.
LABEL = re.compile(r'^(.{1,109}?):(?=\s|$)')
DASH = re.compile(r'\s[—–]\s')
NUMBER = re.compile(r'^(?:#?\d{1,2}|(?:Step|Case|Example|Premise|Definition|Question|Answer|Scenario|Phase|Stage) \d+|P\d+)$')
NUMBERED = re.compile(r'^(?:\d{1,2}[.)]|[ivx]+\.|[A-Z] —)\s')
# Initials, abbreviations and dates are common in names of thinkers and theories.
ABBREVIATION = re.compile(r'\b(?:(?:[A-Z]\.)+|(?:vs|al|c|Jr|Sr)\.)(?= )')
SENTENCE = re.compile(r'\b(?:misread|makes|combines|presents|survives|remains|differ|'
                      r'applies|points out|poses?|gave|distinguishes|extends|'
                      r'describes|separates|help|matters|names|mixed|removed|becomes)\b')

LEAD_IN = re.compile(
    r"^(?:Here(?:’s|'s)?|There|Where|Let|Using|Given|For example|For instance|"
    r"Consider the following|Now|However|Thus|Indeed|Therefore|Of course|To summarize|"
    r"To illustrate|Suppose|We|You|I|It|It’s|This|These|They|If|While|When|As|Which|"
    r"Yes|No(?=$|,)|Correct|Right(?!-)|Sure|Certainly|Absolutely|Below|In other words|"
    r"To answer|To clarify|To address|The following|According to)\b")
CLAUSE = re.compile(
    r"\b(?:is|are|was|were|be|been|being|can|cannot|could|would|should|might|"
    r"has|have|had|must|will|does|do|did|requires|means|suggests|includes|"
    r"depends|involves|refers|shows|says|leads|like|following)\b")
TITLE_PARTS = {'a', 'an', 'the', 'and', 'or', 'of', 'for', 'with', 'on', 'to', 'in',
               'as', 'by', 'from', 'at', 'vs.', 'vs', 'into', 'and/or', 'between', '&'}


def title_case(phrase):
    return all(w in TITLE_PARTS or not w[0].islower() for w in phrase.split())


def source_heading(original):
    if original is None:
        return ''
    first = next((item for item in original.contents if str(item).strip()), None)
    if getattr(first, 'name', None) in ('b', 'strong'):
        return first.get_text().strip().rstrip(':')
    return ''


def label_length(line, old='', *, item=False, standalone=False):
    """Identify only the header span. Preserve the rest, including its whitespace."""
    if not line or line.startswith(('http:', 'https:', 'www.')):
        return 0
    # Ignore punctuation inside parenthetical qualifications, e.g. a score.
    line = re.sub(r'\([^()]*\)', lambda m: m[0].replace(':', '·'), line)
    matched = LABEL.match(line)
    # Look at the first separator outside parentheses. A colon later in
    # the explanation should never cause us to bold the whole explanation.
    for sep in DASH.finditer(line):
        head = line[:sep.start()]
        bare = NUMBERED.sub('', head)
        if bare.count('(') != bare.count(')'):
            continue
        if matched and (matched.end() <= sep.start() or NUMBERED.match(line) and len(head) == 1):
            break
        if item and re.fullmatch(r'[A-E]', head):
            return len(head)
        if not (item or old or NUMBERED.match(head) or title_case(head) or len(head.split()) <= 3):
            return 0
        if (len(head.split()) <= 11 and head[:1].isalnum() and len(head) > 1
                and not re.search(r'[?!=]|\.$', ABBREVIATION.sub('', head + ' ').strip())
                and not LEAD_IN.match(head) and not SENTENCE.search(head)
                and not head.startswith(('The pace of', 'Consider the concept'))
                and (old or title_case(head) or NUMBERED.match(head) or not CLAUSE.search(head))):
            return len(head)
        return 0
    if matched:
        head = matched[1]
        if head == old or NUMBER.fullmatch(head):
            return matched.end()
        bare = NUMBERED.sub('', head)
        if head.rstrip() != head or bare.count('(') != bare.count(')'):
            return 0
        if head.startswith(('“', '‘', '"', '(', '∀', '∃')) or head.count('“') != head.count('”'):
            return 0
        if re.search(r'[?!;=]|\. ', ABBREVIATION.sub('', NUMBERED.sub('', head))):
            return 0
        words = head.split()
        if not words or len(words) > 11 or LEAD_IN.match(head):
            return 0
        title = title_case(head)
        if (not title and not head.startswith('Free will')
                and (CLAUSE.search(head) or SENTENCE.search(head))
                and not (standalone and item and len(words) <= 2)):
            return 0
        if head.startswith(('The original ', 'The explanation ', 'The first statement ', 'And by ', 'He ', 'She ')):
            return 0
        if old or NUMBERED.match(head) or (item and not standalone and (len(words) <= 8 or head.endswith(")"))):
            return matched.end()
        if (title or (not standalone and len(words) <= 3) or (item and len(words) <= 4)
                or (standalone and len(words) <= 2 and head[:1].isupper())):
            return matched.end()
    if old and line.startswith(old + ' ') and len(old.split()) <= 7 and len(old) > 1:
        return len(old)
    return 0


def format_line(nodes, old, item):
    """Wrap only whole inline elements or text, never part of a link."""
    if not nodes or nodes[0].name in ('strong', 'b'):
        return
    # A title inside a link may have a subtitle of its own. Only separators
    # outside the link can introduce the explanation.
    parts = []
    for node in nodes:
        value = str(node) if type(node) is NavigableString else node.get_text()
        if node.name == 'a':
            value = value.replace(':', '·').replace(' — ', ' · ').replace(' – ', ' · ')
        parts.append(value)
    text = ''.join(parts)
    line = text.lstrip()
    length = label_length(line, old, item=item,
                          standalone=line.rstrip().endswith(':') and line.count(':') == 1)
    if not length:
        return
    end = len(text) - len(line) + length
    prefix = []
    for node in nodes:
        size = len(node) if type(node) is NavigableString else len(node.get_text())
        if end < size:
            if type(node) is not NavigableString:
                return
            node.insert_after(node[end:])
            fragment = NavigableString(node[:end])
            node.replace_with(fragment)
            node = fragment
        prefix.append(node)
        end -= size
        if end <= 0:
            break
    first = prefix[0]
    if any(node.name in ('strong', 'b') or isinstance(node, Tag) and node.find(['strong', 'b'])
           for node in prefix):
        # A plain manually typed number before an already-bold title is a
        # list marker. Retain it, and avoid nesting emphasis in partial titles.
        if type(first) is NavigableString and not NUMBERED.fullmatch(first.lstrip()):
            first.wrap(Tag(name='strong'))
        return
    if type(first) is NavigableString:
        space = len(first) - len(first.lstrip())
        if space:
            first.insert_before(first[:space])
            prefix[0] = NavigableString(first[space:])
            first.replace_with(prefix[0])
    strong = Tag(name='strong')
    prefix[0].insert_before(strong)
    for node in prefix:
        strong.append(node.extract())


def format_block(block, old=''):
    """Apply the rule independently on either side of line breaks and nested lists."""
    nodes = []
    for child in list(block.contents):
        if child.name == 'br':
            format_line(nodes, old, block.name == 'li')
            nodes = []
            old = ''
        elif type(child) is NavigableString:
            if nodes or child.strip():
                nodes.append(child)
        elif child.name in ('a', 'em', 'i', 'strong', 'b'):
            nodes.append(child)
        else:
            break
    format_line(nodes, old, block.name == 'li')


def format_response_headings(column, original, tags, turns, speakers):
    # Source addresses refer to the order before editorial replacements.
    originals = original.find_all(tags)
    for block in column.find_all(['li', 'p']):
        key = block.get('data-source-node')
        if not key and not block.has_attr('data-source-addition'):
            continue
        # Dialogue markup is applied separately after assembling the columns.
        index = int(key.rsplit('.', 1)[1]) if key else None
        if index in turns or block.find_parent(['code', 'pre']):
            continue
        if speakers and re.match(rf'^(?:{speakers}|Student \d+)(?: \([^()]*\))?:', block.get_text(strip=True)):
            continue
        source = originals[index] if key else None
        format_block(block, source_heading(source))
