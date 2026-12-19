import json
import re
from unicodedata import normalize

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

from app.agents.schemas import AdditionalInfo


REFERENCE = re.compile(r"\[(ref-[a-zA-Z0-9_-]+)\]")


def product_source_id(product: dict) -> str:
    return f"ref-{product['category']}-{product['id']}"


def product_sources(products: list[dict]) -> AdditionalInfo:
    """只展示候选产品查询返回的公开资料，和 PDF 条款原文分开标注。"""
    sources = {}
    for p in products:
        if not isinstance(p, dict) or not isinstance(p.get("id"), int):
            continue
        if not isinstance(p.get("name"), str) or not p["name"].strip() or not p.get("category"):
            continue
        lines = [f"产品名称：{p['name']}"]
        for field, label in (
            ("insurer", "保险公司"),
            ("target_group", "适用人群"),
            ("description", "产品简介"),
        ):
            if p.get(field):
                lines.append(f"{label}：{p[field]}")
        if p.get("min_premium") is not None:
            lines.append(f"最低保费：{p['min_premium']} 元")
        if isinstance(p.get("highlights"), list) and p["highlights"]:
            lines.append("产品亮点：" + "、".join(map(str, p["highlights"])))
        sources[product_source_id(p)] = {
            "product_id": p["id"],
            "product_name": p["name"],
            "document_name": f"产品资料 · {p['name']}",
            "content": "\n\n".join(lines),
        }
    return sources


def clause_prefix(messages: list[BaseMessage], call_id: str | None) -> str:
    """按本轮工具调用顺序区分多次检索，编号不受并行请求完成顺序影响。"""
    calls = []
    for message in messages:
        if isinstance(message, HumanMessage):
            calls.clear()
        elif isinstance(message, AIMessage):
            calls.extend(
                call["id"] for call in message.tool_calls if call["name"] == "query_product_clause"
            )
    index = calls.index(call_id) + 1 if call_id in calls else 1
    return "ref-" if index == 1 else f"ref-q{index}-"


def _normalize_name(text: str) -> str:
    return "".join(normalize("NFKC", text).split()).casefold()


def display_text(text: str, info: AdditionalInfo) -> str:
    """不把无法验证的模型编号当作真实引用展示。"""
    return REFERENCE.sub(lambda m: m[0] if m[1] in info else "（来源未核实）", text)


class CitationSources:
    """按会话中的实际消息顺序登记来源，避免后面的检索影响前面的回答。"""

    def __init__(self):
        self.products: AdditionalInfo = {}
        self.clauses: dict[tuple[int, str], dict | None] = {}
        self.current: AdditionalInfo | None = None
        self.question = ""

    def observe(self, message: BaseMessage) -> None:
        if isinstance(message, HumanMessage):
            self.question = message.text
            self.current = None
            return
        if not isinstance(message, ToolMessage):
            return
        if message.name not in ("query_candidate_products", "query_product_clause"):
            return
        # 即使本轮查不到条款，也不能拿上次的查询结果充当本次来源。
        if message.name == "query_product_clause" and self.current is None:
            self.current = {}
        if message.status != "success" or not isinstance(message.content, str):
            return
        try:
            data = json.loads(message.content)
        except json.JSONDecodeError:
            return
        if message.name == "query_candidate_products" and isinstance(data, list):
            self.products.update(product_sources(data))
        elif message.name == "query_product_clause" and isinstance(data, dict):
            self.add_clauses(data)

    def add_clauses(self, sources: AdditionalInfo) -> None:
        if self.current is None:
            self.current = {}
        for key, source in sources.items():
            if not isinstance(source, dict) or not isinstance(source.get("content"), str):
                continue
            # 旧数据中每次条款检索都从 ref-001 开始。重复的编号不能随意覆盖。
            self.current[key] = source if key not in self.current else None
            product_id = source.get("product_id")
            if isinstance(product_id, int):
                pair = (product_id, key)
                previous = self.clauses.get(pair, source)
                self.clauses[pair] = source if previous == source else None

    def _mentioned_product(self, answer: str) -> int | None:
        for text in (answer, self.question):
            normalized = _normalize_name(text)
            matches = {
                p["product_id"] for p in self.products.values()
                if _normalize_name(p["product_name"]) in normalized
            }
            if matches:
                return next(iter(matches)) if len(matches) == 1 else None
        return None

    def resolve(self, text: str, saved: AdditionalInfo | None = None) -> AdditionalInfo:
        """优先使用本条消息已保存的映射，追问只复用同一产品且无歧义的条款。"""
        info = dict(saved or {})
        for key in dict.fromkeys(REFERENCE.findall(text)):
            if key in info:
                continue
            source = self.products.get(key)
            if source is None and self.current is not None:
                source = self.current.get(key)
            elif source is None:
                product_id = self._mentioned_product(text)
                if product_id is not None:
                    source = self.clauses.get((product_id, key))
            if source:
                info[key] = source
        return info


class CitationStream:
    """在 SSE 分片边界保留不完整的引用，完整编号只发送一次对应的来源。"""

    def __init__(self, sources: CitationSources):
        self.sources = sources
        self.pending = ""
        self.parts: list[str] = []
        self.sent: AdditionalInfo = {}
        self.by_message: dict[str, AdditionalInfo] = {}

    def feed(self, text: str, message_id: str | None, *, final: bool) -> tuple[str, AdditionalInfo]:
        text = self.pending + text
        self.pending = ""
        if not final and "[" in text:
            start = text.rindex("[")
            tail = text[start:]
            if "[ref-".startswith(tail) or (
                tail.startswith("[ref-") and "]" not in tail and len(tail) < 80
            ):
                text, self.pending = text[:start], tail

        self.parts.append(text)
        new_sources = {}
        if "[ref-" in text:
            info = self.sources.resolve("".join(self.parts))
            if message_id and info:
                self.by_message[message_id] = info
            new_sources = {key: value for key, value in info.items() if key not in self.sent}
            self.sent.update(new_sources)
            text = display_text(text, info)
        if final:
            self.parts.clear()
        return text, new_sources
