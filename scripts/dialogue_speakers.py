"""Format speaker labels in the archive's original conversation layouts."""
import copy
import re

from bs4 import NavigableString


# These WordPress exchanges have no dialogue container. Scope their casts to
# the relevant prompt so that, for example, A and B in a payoff table stay plain.
CASTS = {
    "accounting-for-x": {3: "CA|NC|Christian Apologist|Non-Christian Philosopher"},
    "ai-censorship-case": {1: "Phil|Claude|Phil’s Response"},
    "appreciating-our-insignificance": {4: "Elijah|Alex|Zedekiah|Elara|Ideologue|Grounded Individual"},
    "avoiding-single-cause-dogmatism": {1: "Tom|Randy"},
    "charitable-engagement": {2: "Alex|Jordan|Sarah|Michael|Alice|Bob"},
    "christian-apologetics": {3: "Apologist|Philosopher"},
    "collapsing-epistemological-terms": {4: "Epistemologist A|Epistemologist B|Epistemologist 1|Epistemologist 2|Emi|Nadia|A|B"},
    "complexity-theory": {4: "Expert|Novice"},
    "conspiracies-misunderstanding-human-nature": {4: "Alex|Sam"},
    "cromwells-rule": {3: "Epistemologist|Student"},
    "dangers-unnuanced-conclusions": {3: "Alice|Bob|Maya|Alex|Dogmatic Dan|Nuanced Nora|Dan|Nora"},
    "dualismvsmaterialism": {1: "D|M|Daniel|Maya"},
    "emergence": {4: "Moderator|Dr. Emily Harris|Dr. Michael Roberts|Dr. Harris|Dr. Roberts|Dr. Moore|Dr. Nguyen|Dr. Elizabeth Wilkins|Dr. Michael Chang|Dr. Wilkins|Dr. Chang"},
    "establishing-cognitive-reliability-1": {5: "Phil’s Comments"},
    "factual-disagreements-vs-semantic-misunderstandings": {
        1: "Person A|Person B|Layperson|Scientist|Employee|Manager|Politician A|Politician B|AI Researcher|Philosopher",
        3: "Alex|Dr. Smith|Ms. Jones|Sarah|Teacher|Student A|Student B|Student C",
    },
    "fictional-meta-ethics-debate": {n: "Stilwell|Yudkowsky" for n in range(1, 6)},
    "functionalism-subjectivity": {4: "Dr. Emily|Dr. Mark|Anya|Ben|Dualist|Functionalist"},
    "induction-cold-reading": {4: "PHIL|GEMINI RESPONSE"},
    "moral-black-boxes": {4: "Alex|Theo|Nate|Tara"},
    "nomological-density-of-grammar": {1: "Speaker|Other speaker"},
    "non-scientific-ways-of-knowing": {3: "GEMINI", 4: "GEMINI", 5: "Phil’s Rebuttal"},
    "philosophy-of-mind-basics": {4: "Moderator|Professor Sharma|Dr. Jones|Professor Chen|Professor A|Professor B|Professor C|Professor D"},
    "political-philosophy-basics": {4: "Moderator|Professor Jones|Professor Ramirez|Professor Patel|Professor A|Professor B|Professor C"},
    "preponderance-of-evidence": {3: "Gradient Belief Proponent|Binary Belief Proponent|GBP|BBP"},
    "self-evident-morality": {7: "Moralist|Moral Non-Realist|M|NR"},
    "shades-of-certainty": {3: "Author|Binary Advocate|BA|Opponent|Believer"},
    "subjective-objective-free-will": {4: "Cognitive Scientist|Criminal Justice Advocate|CS|CJA|Determinist 1|Determinist 2"},
    "training-data-bias": {2: "Human Pushback"},
    "the-inductive-paradox": {3: "Theist|Non-Theist|T|NT"},
}

STRUCTURED_LABEL = re.compile(r"^\s*([\w][\w .’'()\[\]/–-]*?:)", re.MULTILINE)
BLOCKS = ("p", "li", "td", "th", "summary", "h4", "h5", "h6")


def style_block(soup, block, pattern):
    # Match the visible line across inline markup. Only wrap characters that
    # lack bold, leaving links, emphasis, line breaks and spoken words intact.
    pieces = []
    offset = 0
    lines = []
    for node in block.descendants:
        if type(node) is NavigableString:
            pieces.append((offset, node))
            lines.append(str(node))
            offset += len(node)
        elif node.name == "br":
            lines.append("\n")
            offset += 1
    labels = [match.span(1) for match in pattern.finditer("".join(lines))]
    for offset, node in pieces:
        if node.find_parent(["strong", "b"]):
            continue
        cursor = 0
        for start, end in labels:
            left, right = max(0, start - offset), min(len(node), end - offset)
            if left >= right:
                continue
            if cursor < left:
                node.insert_before(node[cursor:left])
            bold = soup.new_tag("b", attrs={"class": "speaker-tag"})
            bold.string = node[left:right]
            node.insert_before(bold)
            cursor = right
        if cursor:
            if cursor < len(node):
                node.insert_before(node[cursor:])
            node.extract()


def format_speakers(soup, slug):
    for turn in soup.select(".source-dialogue > li"):
        for block in turn.find_all("p") or [turn]:
            style_block(soup, block, STRUCTURED_LABEL)
    for number, names in CASTS.get(slug, {}).items():
        names = "|".join(re.escape(name) for name in names.split("|"))
        if slug in ("philosophy-of-mind-basics", "political-philosophy-basics"):
            names += r"|Student \d+"
        pattern = re.compile(
            rf"(?:^\s*|(?<=[.!?…”’\x22])\s+)((?:{names})(?: \([^()]*\))?:)", re.MULTILINE
        )
        for preamble in soup.select(f"#prompt-{number} > p[data-source-preamble]"):
            style_block(soup, preamble, pattern)
        for response in soup.select(f"#prompt-{number} .original-response"):
            for block in response.find_all(BLOCKS):
                if not block.find(BLOCKS):
                    style_block(soup, block, pattern)


def remove_speaker_formatting(soup):
    """Recover the original inline markup for the independent source audit."""
    for tag in soup.select("b.speaker-tag"):
        parent = tag.parent
        tag.unwrap()
        parent.smooth()


def verify_and_remove_speaker_formatting(soup, slug):
    if slug not in CASTS and not soup.select_one(".source-dialogue, b.speaker-tag"):
        return
    rendered = str(soup)
    remove_speaker_formatting(soup)
    expected = copy.deepcopy(soup)
    format_speakers(expected, slug)
    assert str(expected) == rendered, f"Incorrect speaker formatting in {slug}"
