"""Regression checks for speaker markup in the preserved WordPress dialogues."""
import unittest

from bs4 import BeautifulSoup

from dialogue_speakers import format_speakers, remove_speaker_formatting


class SpeakerFormattingTests(unittest.TestCase):
    def test_grouped_turns_preserve_source_markup_and_spoken_emphasis(self):
        html = ('<ol class="source-dialogue"><li><p><strong>Student</strong>: Why?</p>'
                '<p>Professor: Consider <em>both</em> outcomes.</p></li></ol>')
        soup = BeautifulSoup(html, 'html.parser')
        format_speakers(soup, 'new-dialogue')
        self.assertEqual([b.get_text() for b in soup.select('b.speaker-tag')], [':', 'Professor:'])
        self.assertEqual(soup.em.get_text(), 'both')
        remove_speaker_formatting(soup)
        self.assertEqual(str(soup), html)

    def test_line_breaks_inline_exchanges_and_unrelated_colons(self):
        html = ('<section id="prompt-4"><div class="original-response"><p>Setting: Classroom.</p>'
                '<p>Student 1: Why? Professor A: First consider this: an example.<br/>'
                '<em>Student 2</em>: Why again? <strong>Professor B:</strong> More evidence.</p>'
                '</div></section><p>Professor A: Unrelated text.</p>')
        soup = BeautifulSoup(html, 'html.parser')
        format_speakers(soup, 'political-philosophy-basics')
        self.assertEqual([b.get_text() for b in soup.select('b.speaker-tag')],
                         ['Student 1:', 'Professor A:', 'Student 2', ':'])
        formatted = str(soup)
        format_speakers(soup, 'political-philosophy-basics')
        self.assertEqual(str(soup), formatted)
        remove_speaker_formatting(soup)
        self.assertEqual(str(soup), html)


if __name__ == '__main__':
    unittest.main()
