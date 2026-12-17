"""Regression coverage for reader-facing punctuation and archived prompts."""
import unittest
from pathlib import Path

from bs4 import BeautifulSoup

from prose_punctuation import display_html, prompt_text


class ProsePunctuationTests(unittest.TestCase):
    def test_breaks_separate_sentences_without_splitting_inline_text(self):
        heading = BeautifulSoup(
            '<h2>Is <em>this</em> coherent?<br><br>Does <b>it</b> matter?<br> Yes.</h2>',
            'html.parser',
        ).h2
        original = str(heading)
        self.assertEqual(prompt_text(heading), 'Is this coherent? Does it matter? Yes.')
        self.assertEqual(str(heading), original)

    def test_article_ledger_prompt_and_heading_agree(self):
        page = Path(__file__).resolve().parents[1] / 'epistemology/what-is-faith/index.html'
        soup = BeautifulSoup(page.read_text(), 'html.parser')
        selectors = ['.prompt-ledger__link[href="#prompt-2"] .prompt-ledger__text',
                     '#prompt-2 .original-prompt-text', '#prompt-2 > h2']
        copies = [soup.select_one(selector).get_text() for selector in selectors]
        self.assertIn('coherent. Is a degree of belief', copies[0])
        self.assertEqual(copies, [copies[0]] * 3)

    def test_display_repairs_are_idempotent(self):
        source = ('<p>coherent.Is <em>this</em> so ?</p>'
                  '<p><strong>Examples:</strong>One, two.</p>'
                  '<li><strong>Which of these threads matters most right now:</strong> <a>First</a>., Second (1950s).?</li>'
                  '<p>What is faith?. The links explain.</p>')
        expected = ('<p>coherent. Is <em>this</em> so?</p>'
                    '<p><strong>Examples:</strong> One, two.</p>'
                    '<li><strong>Which of these threads matters most right now:</strong> <a>First</a>, Second (1950s)?</li>'
                    '<p>What is faith? The links explain.</p>')
        self.assertEqual(display_html(source), expected)
        self.assertEqual(display_html(expected), expected)

    def test_protected_content_and_notation(self):
        raw = ('<!-- coherent.Is --><script>let a = "coherent.Is"</script>'
               '<style>.coherent.Is { color: red }</style><code>coherent.Is</code>'
               '<pre>one  two</pre><math>1.2</math><p>3.14, U.S., e.g., P(A|B)</p>'
               '<a title="x > y" href="/coherent.Is">https://example.org/coherent.Is</a>')
        self.assertEqual(display_html(raw), raw)


if __name__ == '__main__':
    unittest.main()
