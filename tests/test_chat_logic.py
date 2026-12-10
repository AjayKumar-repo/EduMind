"""Checks for the parts of chat that must not depend on the language model. Run: python -m unittest discover tests"""
import unittest
from datetime import date
from unittest.mock import patch

import numpy as np

from scripts import chatbot, evidence, grading, learner, passages, tutor, web_search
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


class StrictSources(unittest.TestCase):
    PASSAGES = [("notes.pdf, p. 1", "The Normans settled in northern France."), ("notes.pdf, p. 4", "Rollo was the first ruler of Normandy, from 911.")]

    def check(self, reply, passages=None):
        with patch.object(evidence, "llm_chat", return_value=reply):
            return evidence.find_evidence("Who first ruled Normandy?", self.PASSAGES if passages is None else passages)

    def test_a_real_quote_is_needed(self):
        reply = '{"a_asked": "", "b_quote": "%s", "c_difference": "none", "verdict": "%s"}'
        self.assertEqual(self.check(reply % ("Rollo was the first ruler of Normandy", "SUPPORTED")).tag, "notes.pdf, p. 4")
        self.assertIsNone(self.check(reply % ("Duke Robert ruled the whole of England in 1050", "SUPPORTED")))
        self.assertIsNone(self.check(reply % ("Rollo was the first ruler of Normandy", "UNSUPPORTED")))
        self.assertIsNone(self.check(reply % ("", "SUPPORTED")))

    def test_quotes_survive_pdf_line_breaks(self):
        page = [("a.pdf, p. 2", "We use domain-\nspeciﬁc pre-\ntraining on Reddit posts.")]
        self.assertTrue(evidence.locate("We use domain-specific pretraining on Reddit posts.", page))
        self.assertIn("pretraining", passages._words(page[0][1]))

    def test_declines_when_nothing_can_be_checked(self):
        self.assertIsNone(self.check("not json"))
        self.assertIsNone(self.check("{}", []))

    def events(self, intent, found, question="Who first ruled Normandy?"):
        plan = tutor.Plan(intent, "web", question, "facts", True)
        with patch.object(tutor, "plan", return_value=plan), patch.object(chatbot, "get_vectorstore"), \
                patch.object(chatbot, "_openings", return_value=[]), patch.object(passages, "search", return_value=self.PASSAGES), \
                patch.object(evidence, "find_evidence", return_value=found) as check, patch.object(chatbot, "_remember"), \
                patch.object(chatbot, "_recent_history", return_value=[]), patch.object(web_search, "search") as search, \
                patch.object(chatbot, "llm_stream", return_value=iter(["Rollo."])) as write:
            events = list(chatbot.chat_events(question, ["notes.pdf"], strict=True))
        self.assertFalse(search.called)
        return events[-1], check.called, write.called

    def test_neighbouring_chunks_are_joined_within_a_page(self):
        texts = ["Rollo was a Viking who", "a Viking who ruled Normandy.", "Steam engines use pistons."]
        self.assertEqual(passages.windows(texts, [1, 1, 2]), [((0, 1), "Rollo was a Viking who ruled Normandy."), ((2,), texts[2])])
        best = passages.rank("Who ruled Normandy?", texts, [1, 1, 2], np.array([0.2, 0.6, 0.1]))
        self.assertEqual(best[0][0], (0, 1))
        self.assertEqual(passages.rank("Who?", [], [], np.array([])), [])

    def test_no_evidence_means_no_answer_is_written(self):
        done, checked, written = self.events("answer", None)
        self.assertTrue(checked and done["declined"] and not written)
        self.assertEqual((done["text"], len(done["document_sources"])), (evidence.REFUSAL, 2))

    def test_evidence_is_shown_first(self):
        done, _, written = self.events("answer", evidence.Evidence("notes.pdf, p. 4", "Rollo was the first ruler"))
        self.assertTrue(written and not done["declined"])
        self.assertEqual(done["document_sources"][0], {"name": "notes.pdf", "page": 4, "excerpt": "Rollo was the first ruler"})

    def test_whole_document_tasks_say_they_are_unchecked(self):
        done, checked, _ = self.events("quiz", None)
        self.assertFalse(checked or done["declined"])
        self.assertIn("not evidence-checked", done["notice"])


class Grading(unittest.TestCase):
    def rubric(self, *status, contradicts=False):
        return {"ideas": [{"idea": f"idea {i}", "status": s} for i, s in enumerate(status)], "contradicts": contradicts}

    def test_verdict_comes_from_the_rubric(self):
        self.assertEqual(grading.verdict(self.rubric("covered", "covered")), "correct")
        self.assertEqual(grading.verdict(self.rubric("covered", "missing")), "partial")
        self.assertEqual(grading.verdict(self.rubric("missing", "missing")), "misunderstood")
        self.assertEqual(grading.verdict(self.rubric("covered", "covered", contradicts=True)), "misunderstood")

    def test_partial_credit_boundaries(self):
        mostly = self.rubric("covered", "covered", "partly")
        self.assertEqual([grading.verdict(mostly, r) for r in ("R1", "R2", "R3")], ["partial", "correct", "correct"])
        vague = self.rubric("partly", "partly")
        self.assertEqual([grading.verdict(vague, r) for r in ("R1", "R2", "R3")], ["partial", "partial", "partial"])

    def test_the_app_records_the_rubric_verdict(self):
        reply = '{"a_ideas": [{"idea": "base case", "status": "covered"}, {"idea": "stops calls", "status": "partly"}], "b_contradicts": "no"}'
        notes = '{"comment": "Right: the base case stops it.", "gap": "anything"}'
        with patch.object(grading, "llm_chat", side_effect=[reply, notes]), patch.object(learner, "record") as record, patch.object(learner, "view", return_value={}):
            out = learner.check_understanding(learner.CheckAnswer(topic="recursion", ask="What stops recursion?", good_answer="A base case.", answer="The base case."))
        self.assertEqual((out["verdict"], out["gap"]), ("correct", None))
        record.assert_called_once_with(1.0, "recursion", None)

    def test_feedback_cannot_change_the_verdict(self):
        with patch.object(grading, "llm_chat", return_value='{"comment": "Good, but add more detail.", "gap": "more detail"}'):
            out = grading.feedback("Q", "Ref", "Ans", "correct", self.rubric("covered"))
        self.assertEqual(out["gap"], "")


class Level(unittest.TestCase):
    def test_one_answer_is_not_enough_to_change_level(self):
        self.assertEqual(learner._level(0.1, 1), "intermediate")
        self.assertEqual(learner._level(0.1, learner.MIN_EVIDENCE), "beginner")
        self.assertEqual(learner._level(0.9, learner.MIN_EVIDENCE), "advanced")


if __name__ == "__main__":
    unittest.main()
