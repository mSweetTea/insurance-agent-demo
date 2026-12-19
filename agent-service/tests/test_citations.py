import json
from unittest import TestCase

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.agents.citations import CitationSources, CitationStream, clause_prefix


def catalog():
    return ToolMessage(
        json.dumps([{"category": "life", "id": 8, "name": "甲寿险", "min_premium": 1500}]),
        name="query_candidate_products",
        tool_call_id="products",
    )


class CitationTest(TestCase):
    def test_split_markers_are_sent_once_and_saved_per_message(self):
        sources = CitationSources()
        sources.observe(catalog())
        stream = CitationStream(sources)
        body = "甲寿险[ref-life-8]，再次引用[ref-life-8]。[说明](url)"
        output, events = [], []
        for char in body:
            text, info = stream.feed(char, "a1", final=False)
            output.append(text)
            if info:
                events.append(info)
        output.append(stream.feed("", "a1", final=True)[0])
        self.assertEqual("".join(output), body)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["ref-life-8"]["product_id"], 8)
        stream.feed("保存甲寿险[ref-life-8]", "a2", final=True)
        self.assertEqual(stream.by_message, {"a1": events[0], "a2": events[0]})

    def test_parallel_searches_have_distinct_keys_regardless_of_completion_order(self):
        calls = [
            {"name": "query_product_clause", "id": key, "args": {}}
            for key in ("first", "second")
        ]
        messages = [HumanMessage("比较"), AIMessage("", tool_calls=calls)]
        sources = CitationSources()
        for key, product in (("second", 9), ("first", 8)):
            ref = clause_prefix(messages, key) + "001"
            sources.add_clauses({ref: {"content": "条款", "product_id": product}})
        info = sources.resolve("甲[ref-001]，乙[ref-q2-001]")
        self.assertEqual(info["ref-001"]["product_id"], 8)
        self.assertEqual(info["ref-q2-001"]["product_id"], 9)
        messages.extend([HumanMessage("再查"), AIMessage("", tool_calls=[calls[1]])])
        self.assertEqual(clause_prefix(messages, "second"), "ref-")

    def test_followup_requires_an_unambiguous_source_and_no_empty_search(self):
        for current in (None, {}, {"ref-001": {"product_id": 8, "content": "新条款"}}):
            with self.subTest(current=current):
                sources = CitationSources()
                sources.observe(catalog())
                sources.add_clauses({"ref-001": {"product_id": 8, "content": "旧条款"}})
                sources.observe(HumanMessage("甲寿险"))
                if current is not None:
                    sources.add_clauses(current)
                text, info = CitationStream(sources).feed("说明[ref-001]", "a1", final=True)
                if current == {}:
                    self.assertFalse(info)
                    self.assertIn("来源未核实", text)
                else:
                    expected = "旧条款" if current is None else "新条款"
                    self.assertEqual(info["ref-001"]["content"], expected)
                if current:
                    sources.observe(HumanMessage("甲寿险"))
                    self.assertFalse(sources.resolve("来源不明确[ref-001]"))

    def test_unreturned_products_are_not_linked(self):
        sources = CitationSources()
        sources.observe(catalog())
        text, info = CitationStream(sources).feed(
            "未知产品[ref-life-9]，险种不匹配[ref-medical-8]", "a1", final=True
        )
        self.assertFalse(info)
        self.assertNotIn("[ref-", text)
