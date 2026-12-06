"""Per-request state shared by the tools: citations, chart, and live status events."""
import asyncio
import re

PREFIX = {"table": "T", "document": "D", "web": "W"}
MARKER = re.compile(r"\b([TDW]\d+)\b")
# Matches the wording the system prompt asks for when the sources lack the answer.
NOT_FOUND = re.compile(r"could not find|couldn't find|not (?:found |available )?in the uploaded", re.I)


class RequestContext:
    def __init__(self, web_search: bool, prior_citations: dict[str, dict] | None = None):
        self.web_search = web_search
        self.citations: dict[str, dict] = {}
        self.prior = prior_citations or {}
        self.chart: dict | None = None
        self.loop = asyncio.get_running_loop()
        self.events: asyncio.Queue = asyncio.Queue()
        # Continue numbering after ids already used in this chat, so ids stay unique per chat.
        self._next = {p: 1 for p in PREFIX.values()}
        for cid in self.prior:
            p, n = cid[0], int(cid[1:])
            self._next[p] = max(self._next[p], n + 1)

    def add_citation(self, kind: str, data: dict) -> str:
        p = PREFIX[kind]
        cid = f"{p}{self._next[p]}"
        self._next[p] += 1
        self.citations[cid] = {"id": cid, "type": kind, **data}
        return cid

    def emit(self, event: dict) -> None:
        """Thread-safe: tools run in worker threads."""
        self.loop.call_soon_threadsafe(self.events.put_nowait, event)

    def unknown_citations(self, answer: str) -> list[str]:
        """Citation ids in the answer that no tool produced (in this request or earlier in the chat)."""
        ids = {cid for m in re.finditer(r"\[([^\[\]]{1,60})\]", answer) for cid in MARKER.findall(m.group(1))}
        return sorted(i for i in ids if i not in self.citations and i not in self.prior)

    def used_citations(self, answer: str) -> list[dict]:
        """Citations referenced in the answer, in order of first use.
        Safety net: if the model cited nothing but tools produced sources, keep them all."""
        out, seen = [], set()
        for m in re.finditer(r"\[([^\[\]]{1,60})\]", answer):
            for cid in MARKER.findall(m.group(1)):
                if cid in seen:
                    continue
                c = self.citations.get(cid) or self.prior.get(cid)
                if c:
                    seen.add(cid)
                    out.append(c)
        # A "not found" answer states that nothing relevant exists, so it must not show sources.
        if not out and self.citations and not NOT_FOUND.search(answer):
            out = [c for c in self.citations.values() if c["type"] != "document"] or \
                  list(self.citations.values())[:3]
        if self.chart and self.chart.get("citation_id") and self.chart["citation_id"] not in seen:
            c = self.citations.get(self.chart["citation_id"])
            if c:
                out.append(c)
        return out
