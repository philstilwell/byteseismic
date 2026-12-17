"""Regression tests for introductory labels in article content."""
from pathlib import Path
import unittest

from bs4 import BeautifulSoup

from response_headings import format_block, format_response_headings


class ResponseHeadingTests(unittest.TestCase):
    def formatted(self, markup):
        soup = BeautifulSoup(markup, 'html.parser')
        before = soup.get_text()
        for block in soup.find_all(['p', 'li']):
            format_block(block)
        self.assertEqual(before, soup.get_text())
        first = str(soup)
        for block in soup.find_all(['p', 'li']):
            format_block(block)
        self.assertEqual(first, str(soup))
        self.assertFalse(soup.select('strong strong'))
        return soup

    def test_ten_applications(self):
        root = Path(__file__).resolve().parents[1]
        page = root / 'epistemology/induction-utility-and-issues/index.html'
        soup = BeautifulSoup(page.read_text(), 'html.parser')
        first = soup.select_one('[data-source-node="5.2.1"]')
        items = first.parent.find_all('li', recursive=False)
        self.assertEqual(len(items), 10)
        for item in items:
            label, _, body = item.get_text().partition(': ')
            self.assertTrue(body)
            self.assertEqual(item.find('strong', recursive=False).get_text(), label + ':')
        self.assertEqual(items[0].strong.string, 'Learning a New Language:')
        self.assertEqual(items[8].strong.string, 'Trial by Jury:')

    def test_multiple_formats(self):
        soup = self.formatted(
            '<ul><li>  Trial by Jury: Fact-finders infer events.'
            '<ul><li>G.W.F. Hegel (1770-1831): A philosopher.</li></ul></li>'
            '<li><strong>Medical Diagnosis:</strong> Doctors observe symptoms.</li>'
            '<li>Categories – The categories are: A and B.</li></ul>'
            '<p>Quality of Life – The explanation.<br/>Example: Something else.</p>')
        self.assertEqual([s.text for s in soup.select('strong')], [
            'Trial by Jury:', 'G.W.F. Hegel (1770-1831):', 'Medical Diagnosis:',
            'Categories', 'Quality of Life', 'Example:'])

    def test_links_and_italics(self):
        soup = self.formatted('<li><a href="/read"><em>Reading</em></a>: Follow the link.</li>')
        self.assertEqual(soup.strong.text, 'Reading:')
        self.assertEqual(soup.select_one('strong a em').string, 'Reading')
        self.assertEqual(soup.a['href'], '/read')

    def test_numbered_and_linked_headings(self):
        soup = self.formatted(
            '<p>2) Laws of logic – The reasoning follows.</p>'
            '<li><a href="/book">Metaethics: An Introduction</a>: A textbook.</li>'
            '<p>1. <strong>Community:</strong> A group.</p>'
            '<li>Assessment (score: 2): An explanation.</li>')
        self.assertEqual([node.text for node in soup.find_all('strong')], [
            '2) Laws of logic', 'Metaethics: An Introduction:', 'Community:', 'Assessment (score: 2):'])

    def test_generated_paragraphs(self):
        from build_archive import render_paragraphs
        lead = 'Scope: One example.'
        paragraphs = [lead, 'We conclude: another example.']
        soup = BeautifulSoup(render_paragraphs(paragraphs, {lead: 'Scope'}), 'html.parser')
        self.assertEqual([s.string for s in soup.select('strong')], ['Scope:'])
        self.assertEqual([p.text for p in soup.find_all('p')], paragraphs)

    def test_plain_prose(self):
        for text in ('Here are the reasons: first and second.', 'See you at 10:30.',
                     'https://example.org/page', 'P(B|A)=0.5: a calculation',
                     'The result is surprising: two are missing.', 'A. An option',
                     'Black, J. (2010). A title: an explanation.', 'We can do this – today.'):
            with self.subTest(text=text):
                self.assertFalse(self.formatted(f'<li>{text}</li>').strong)

    def test_original_label_and_protected_turns(self):
        original = BeautifulSoup(
            '<div><p><b>What matters:</b> Old.</p><p>Lee: Hello.</p></div>', 'html.parser').div
        edited = BeautifulSoup(
            '<div><p data-source-node="1.1.0">What matters: Revised.</p>'
            '<p data-source-node="1.1.1">Lee: Hello.</p></div>', 'html.parser').div
        format_response_headings(edited, original, ['p', 'li'], [1], None)
        self.assertEqual([s.string for s in edited.find_all('strong')], ['What matters:'])


if __name__ == '__main__':
    unittest.main()
