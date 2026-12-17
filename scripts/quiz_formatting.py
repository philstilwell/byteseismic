"""Restore the line structure lost when an archived quiz is edited as plain text."""
import re

from bs4 import BeautifulSoup

LABEL = re.compile(r'(?:Question|Answer) \d+:')
CHOICE = re.compile(r'(?:^|(?<=<br/>)|(?<=\s))(\([a-fA-F]\)|[a-fA-F][.)])(?=\s)')
NUMBER = re.compile(r'(?:^|(?<=<br/>))(\d+[.)])(?=\s)')


def choice_positions(markup):
    """Require consecutive markers in the same style. Ignore initials and references."""
    expected = None
    positions = []
    for marker in CHOICE.finditer(markup):
        token = marker[1]
        letter = token.strip('.()')
        if letter.lower() == 'a' and (not positions or len(positions) >= 2):
            if positions:
                yield positions
            positions = [marker.start()]
        elif token == expected:
            positions.append(marker.start())
        else:
            continue
        expected = token.replace(letter, chr(ord(letter) + 1))
    if len(positions) >= 2:
        yield positions


def break_before(markup, positions):
    for i in reversed(positions):
        if i and markup[i - 1].isspace():
            left = markup[:i].rstrip()
            if left and not left.endswith('<br/>'):
                markup = left + '<br/>' + markup[i:]
    return markup


def answer_key(markup):
    # Keep the original answers, including explanations, in their existing order.
    if not ('Answers:' in markup or re.match(r'1\. [A-F]\) ', markup)):
        return markup
    markup = re.sub(r'^Answers:', '<strong>Answers:</strong>', markup)
    keys = list(re.finditer(r'(?:^|(?<=\s)|(?<=<br/>))(\d+)(?:[.)]\s*|-)(?=(?:[a-fA-F]|True|False)\b)', markup))
    if len(keys) >= 2 and all(int(k[1]) == i for i, k in enumerate(keys, 1)):
        markup = break_before(markup, [m.start() for m in keys])
        markup = re.sub(r'(^|<br/>)(\d+\.)(?=[A-Fa-f]\b)', r'\1\2 ', markup)
        # A note after the last answer belongs on a separate line.
        markup = re.sub(r'(<br/>\d+-[a-fA-F]) (?=Questions? \d)', r'\1<br/>', markup)
    return markup


def format_block(markup, *, list_item):
    """Return formatted inline HTML and whether this block contains a set of choices."""
    if LABEL.match(markup):
        markup = break_before(markup, [m.start() for m in LABEL.finditer(markup)])
        markup = LABEL.sub(r'<strong>\g<0></strong>', markup)
    markup = re.sub(r'^<strong>((?:Question|Answer) \d+)</strong>:', r'<strong>\1:</strong>', markup)
    markup = answer_key(markup)
    positions = []
    for group in choice_positions(markup):
        # Two-part examples in explanatory prose are not quiz options.
        if len(group) == 2:
            numbered = markup.startswith('<strong>Question ') or NUMBER.match(markup)
            if not (list_item or numbered) or not group[0]:
                continue
            if not ('?' in markup or 'True' in markup or 'Match ' in markup):
                continue
        positions.extend(group)
    if not positions:
        return markup, False
    markup = break_before(markup, positions)
    if markup.startswith('Match the term with its description:'):
        markup = re.sub(r' (?=ii?\) )', '<br/>', markup)
    # A numbered paragraph supplies its own label. An ordered list already has one.
    if not list_item:
        markup = re.sub(r'(?m)(^|<br/>)<strong>(\d+[.)]) ([^<]+)</strong>(?=<br/>)',
                        r'\1<strong>\2</strong> \3', markup)
        markup = NUMBER.sub(r'<strong>\1</strong>', markup)
    return markup, True


def mark_questions(ordered_list):
    classes = ordered_list.get('class', [])
    if 'source-quiz-questions' not in classes:
        ordered_list['class'] = [*classes, 'source-quiz-questions']


def format_quizzes(column):
    """Touch only archived quiz content, preserving nested lists and source addresses."""
    for block in column.find_all(['p', 'li']):
        if block.find(['p', 'li', 'code', 'pre', 'math', 'script', 'style', 'button', 'table']):
            continue
        raw = block.decode_contents()
        if not re.search(r'Question \d|Answer[s ]|[aA][.)]\s|^1\. [A-F]\)', raw):
            continue
        result, choices = format_block(raw, list_item=block.name == 'li')
        if raw != result:
            replacement = BeautifulSoup(result, 'html.parser')
            block.clear()
            block.extend(list(replacement.contents))
        if choices:
            if block.parent.name == 'ol':
                mark_questions(block.parent)
            elif block.name == 'p' and CHOICE.match(raw):
                # Some sources restart an ordered list above each option group.
                previous = block.find_previous_sibling()
                if previous and previous.name == 'ol':
                    mark_questions(previous)
    for options in column.select('ol > li > ul, ol > li > ol'):
        items = options.find_all('li', recursive=False)
        if len(items) >= 2 and all(re.match(r'\(?' + letter + r'[.)]\s', item.get_text(strip=True), re.I)
                                   for letter, item in zip('ab', items)):
            mark_questions(options.parent.parent)
