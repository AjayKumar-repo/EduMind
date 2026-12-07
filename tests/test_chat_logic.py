"""Checks for the parts of chat that must not depend on the language model. Run: python -m unittest discover tests"""
import unittest
from datetime import date

from scripts import learner, tutor, web_search
from scripts.chatbot import _cited_documents, verify_citations


def source(number, title, text):
    return web_search.WebSource(number, title, "Publisher", "https://example.com", None, "published", "2026-12-08", False, text[:50], [text])


class TimeSensitivity(unittest.TestCase):
    def test_current_facts_are_searched(self):
        for q in ("What is the current Chief Minister of Tamil Nadu?", "Who is the CEO of Google?", "latest transformer models",
                  "Who won the 2026 world cup", "the price of gold in India", "What happened this week in AI?"):
            self.assertTrue(tutor._TIME_SENSITIVE.search(q), q)

    def test_lasting_knowledge_is_not(self):
        for q in ("What is electric current?", "How does current flow in a circuit?", "Explain photosynthesis",
                  "Who was the first president of India?", "Explain the current through a resistor"):
            self.assertFalse(tutor._TIME_SENSITIVE.search(q), q)


class Citations(unittest.TestCase):
    cm = [source(1, "Chief Minister", "Incumbent C. Joseph Vijay since 10 May 2026. Preceded by M. K. Stalin"), source(2, "ISRO", "Chairman V. Narayanan")]
    question = "Who is the current Chief Minister of Tamil Nadu?"

    def test_wrong_number_is_moved_to_the_page_that_says_it(self):
        text, cited, _ = verify_citations("The Chief Minister is C. Joseph Vijay, since 10 May 2026 [2].", self.cm, self.question)
        self.assertEqual((text[-4:], cited), ("[1].", [1]))

    def test_missing_citation_is_added_and_invented_number_dropped(self):
        self.assertEqual(verify_citations("C. Joseph Vijay took office on 10 May 2026.", self.cm, self.question)[1], [1])
        self.assertNotIn("[9]", verify_citations("C. Joseph Vijay took office on 10 May 2026 [1, 9].", self.cm, self.question)[0])

    def test_unsupported_answer_gets_no_citation(self):
        pages = [source(1, "2026 FIFA World Cup", "The 2026 FIFA World Cup. Champions: Spain")]
        ask = "Who won the 2026 FIFA World Cup?"
        self.assertEqual(verify_citations("Spain won the 2026 FIFA World Cup [1].", pages, ask)[1], [1])
        self.assertEqual(verify_citations("Brazil won the 2026 FIFA World Cup [1].", pages, ask)[1], [])

    def test_code_is_left_alone(self):
        code = "```python\nprint(a[1])\n```"
        self.assertEqual(verify_citations(code, self.cm, self.question)[0], code)

    def test_document_pages(self):
        excerpts = [("Notes.pdf, p. 3", "cells"), ("Notes.pdf, p. 12", "atoms")]
        self.assertEqual([d["page"] for d in _cited_documents("Cells divide (Notes.pdf, p. 3).", excerpts, True)], [3])


class Web(unittest.TestCase):
    def test_private_addresses_are_refused(self):
        for url in ("http://127.0.0.1:8000/", "http://localhost/", "http://192.168.1.1/", "http://169.254.169.254/", "file:///c:/x", "ftp://example.com"):
            self.assertFalse(web_search._is_public(url), url)

    def test_ranking_signals(self):
        self.assertGreater(web_search.authority("https://www.tn.gov.in/x"), web_search.authority("https://en.wikipedia.org/wiki/X"))
        self.assertGreater(web_search.authority("https://en.wikipedia.org/wiki/X"), web_search.authority("https://www.quora.com/x"))
        today = date(2026, 12, 8)
        self.assertGreater(web_search.freshness("2026-12-01", "news", today), web_search.freshness("2026-06-01", "news", today))

    def test_only_declared_dates_are_used(self):
        self.assertEqual(web_search._declared_date(b'<meta property="article:published_time" content="2026-05-10T08:00:00Z">'), "2026-05-10")
        self.assertIsNone(web_search._declared_date(b"<p>Last seen on 20 November 2025</p>"))


class Level(unittest.TestCase):
    def test_one_answer_is_not_enough_to_change_level(self):
        self.assertEqual(learner._level(0.1, 1), "intermediate")
        self.assertEqual(learner._level(0.1, learner.MIN_EVIDENCE), "beginner")
        self.assertEqual(learner._level(0.9, learner.MIN_EVIDENCE), "advanced")


if __name__ == "__main__":
    unittest.main()
