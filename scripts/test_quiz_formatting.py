"""Checks for archived quiz markup, independent of the interactive quiz UI."""
import re
import unittest
from pathlib import Path

from bs4 import BeautifulSoup

from quiz_formatting import format_quizzes


class QuizFormattingTests(unittest.TestCase):
    def formatted(self, fragment):
        column = BeautifulSoup('<div>' + fragment + '</div>', 'html.parser').div
        words = column.get_text(' ', strip=True)
        format_quizzes(column)
        self.assertEqual(words, column.get_text(' ', strip=True))
        first = str(column)
        format_quizzes(column)
        self.assertEqual(first, str(column))
        return column

    def test_mixed_breaks_and_inline_emphasis(self):
        column = self.formatted('<p>Question 7: Which is <em>best</em>? A) One<br/>B) Two C) Three D) Four</p>')
        self.assertEqual(column.p.decode_contents(),
                         '<strong>Question 7:</strong> Which is <em>best</em>?'
                         '<br/>A) One<br/>B) Two<br/>C) Three<br/>D) Four')

    def test_numbering_and_initials(self):
        col = self.formatted('<ol start="6"><li>Who? (a) A. J. Ayer (b) G. E. Moore (c) Plato</li>'
                             '<li>Which? a) True b) False</li></ol>')
        self.assertEqual(col.ol['start'], '6')
        self.assertIn('source-quiz-questions', col.ol['class'])
        self.assertEqual([len(li.find_all('br')) for li in col.find_all('li')], [3, 2])
        self.assertIn('A. J. Ayer', col.li.get_text())

    def test_numeric_labels_and_answers(self):
        col = self.formatted('<p>4. Which? A. First B. Second C. Third</p>'
                             '<p>Question 1: B) Two. Question 2: A) One.</p>')
        self.assertEqual([t.get_text() for t in col.select('strong')], ['4.', 'Question 1:', 'Question 2:'])
        self.assertEqual([len(p.find_all('br')) for p in col.find_all('p')], [3, 1])
        key = self.formatted('<p>Answers: 1-b, 2-a Questions 1 and 2 share a theme.</p>')
        self.assertIn('1-b,<br/>2-a<br/>Questions 1 and 2', key.p.decode_contents())

    def test_preserve_explanations_references_and_code(self):
        raw = ('<p>Consider: A) one premise. B) a second premise.</p>'
               '<p>See Question 1: P(A | B) = P(B | A) P(A) / P(B).</p>'
               '<p><code>Question 2: A) a B) b C) c</code></p>')
        self.assertEqual(self.formatted(raw).decode_contents(), raw)
        col = self.formatted('<li>Which? (a) One (b) Two (c) Neither (d) Both (a) and (b).</li>')
        self.assertEqual(len(col.select('br')), 4)

    def test_faith_quiz_and_answer_key(self):
        page = Path(__file__).resolve().parents[1] / 'epistemology/what-is-faith/index.html'
        soup = BeautifulSoup(page.read_text(), 'html.parser')
        for n in range(1, 8):
            question = soup.select_one(f'[data-source-node="7.1.{n}"]')
            self.assertEqual(question.strong.get_text(), f'Question {n}:')
            self.assertEqual([br.next_sibling[:2] for br in question.find_all('br')], ['A)', 'B)', 'C)', 'D)'])
        key = soup.select_one('[data-source-node="7.1.9"]')
        self.assertEqual(len(key.select('br')), 6)
        self.assertEqual([tag.get_text() for tag in key.select('strong')], [f'Question {n}:' for n in range(1, 8)])

    def test_no_flattened_choices_or_unbolded_question_labels(self):
        root = Path(__file__).resolve().parents[1]
        bad_label = re.compile(r'<(?:p|li)\b[^>]*>\s*(?:Question|Answer) \d+:')
        joined = re.compile(r'\s\(?[aA][).] [^<>]*?\s\(?[bB][).] [^<>]*?\s\(?[cC][).] ')
        for page in root.glob('*/*/index.html'):
            if page.relative_to(root).parts[0] in ('quality', 'research', 'output'):
                continue
            raw = page.read_text()
            if 'class="original-response"' in raw:
                self.assertIsNone(bad_label.search(raw), str(page))
                self.assertIsNone(joined.search(raw), str(page))


if __name__ == '__main__':
    unittest.main()
