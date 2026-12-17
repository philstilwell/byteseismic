"""Regression tests for editorial markup in source responses."""
import unittest

from bs4 import BeautifulSoup

from revise_source_conversations import ROOT, edited_column


class ResponseAppendixTests(unittest.TestCase):
    def test_single_fragment_and_ordered_fragments(self):
        note = '<aside class="source-editorial-note"><p><strong>Note:</strong> A &amp; B</p></aside>'
        for value in (note, [note, '<p>Next</p>']):
            with self.subTest(value=value):
                original = BeautifulSoup('<div><p>Original</p></div>', 'html.parser').div
                config = {'replacements': {}, 'responseAppendices': {'1.1': value}}
                col = edited_column(original, 1, 1, config)
                self.assertEqual([str(n) for n in col.contents[1:]],
                                 [note] if isinstance(value, str) else value)
                self.assertEqual(col.aside.get_text(), 'Note: A & B')

    def test_leading_markup_preserves_nested_list(self):
        original = BeautifulSoup('<div><ul><li>Old<ul><li>Nested</li></ul></li></ul></div>',
                                 'html.parser').div
        config = {'replacements': {}, 'leadingTextReplacements': {
            '1.2.0': '<strong>Monism:</strong> One basis.'}}
        col = edited_column(original, 1, 2, config)
        self.assertEqual(col.li.strong.get_text(), 'Monism:')
        self.assertEqual(col.li.get_text(), 'Monism: One basis.\nNested')
        self.assertEqual(col.li.ul.li['data-source-node'], '1.2.1')

    def test_published_notes_are_elements(self):
        for page, section, label in [
            ('epistemology/what-is-faith', 'prompt-1', 'Editorial reading of the images:'),
            ('ethics/trolley-problems', 'prompt-4', 'Checked outputs:'),
        ]:
            with self.subTest(page=page):
                soup = BeautifulSoup((ROOT / page / 'index.html').read_text(), 'html.parser')
                notes = soup.select(f'#{section} .original-response > aside.source-editorial-note > p > strong')
                self.assertEqual([node.get_text() for node in notes], [label])
                self.assertNotIn('<aside', soup.get_text())


if __name__ == '__main__':
    unittest.main()
