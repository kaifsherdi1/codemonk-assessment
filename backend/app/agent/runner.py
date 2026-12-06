"""LangGraph agent: [agent] --tool calls--> [tools] --results--> [agent] ... --> answer.

The chat history comes from SQLite (not from RAM), so memory survives a backend restart and
each chat only ever sees its own messages.
"""
import asyncio
import re
from typing import Annotated, AsyncIterator, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.errors import GraphRecursionError
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from .. import config, db
from ..llm import ToolCallingLLM, candidates, is_rate_limit
from .context import RequestContext
from .prompts import build_system_prompt
from .tools import make_tools


class AgentState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]


def text_of(msg: BaseMessage) -> str:
    """Message text for both plain-string and content-block (list) formats."""
    c = msg.content
    if isinstance(c, str):
        return c
    parts = []
    for block in c or []:
        if isinstance(block, str):
            parts.append(block)
        elif isinstance(block, dict) and block.get("type") == "text":
            parts.append(block.get("text", ""))
    return "".join(parts)


def build_graph(ctx: RequestContext):
    tools = make_tools(ctx)
    by_name = {t.name: t for t in tools}
    llm = ToolCallingLLM(tools)

    async def agent_node(state: AgentState):
        ctx.emit({"type": "status", "text": "Thinking..."})
        reply = await llm.ainvoke(state["messages"])
        return {"messages": [reply]}

    async def tools_node(state: AgentState):
        last = state["messages"][-1]
        results = []
        for call in last.tool_calls:
            t = by_name.get(call["name"])
            if t is None:
                out = f"ERROR: unknown tool {call['name']}"
            else:
                try:
                    out = await asyncio.to_thread(t.invoke, call["args"])
                except Exception as e:               # noqa: BLE001 - report back to the model
                    out = f"TOOL ERROR: {e}"
            results.append(ToolMessage(content=str(out), tool_call_id=call["id"], name=call["name"]))
        return {"messages": results}

    def route(state: AgentState):
        last = state["messages"][-1]
        return "tools" if isinstance(last, AIMessage) and last.tool_calls else END

    g = StateGraph(AgentState)
    g.add_node("agent", agent_node)
    g.add_node("tools", tools_node)
    g.add_edge(START, "agent")
    g.add_conditional_edges("agent", route, {"tools": "tools", END: END})
    g.add_edge("tools", "agent")
    return g.compile()


# Some models write citations as 【T1】 or 【T1†L3】 instead of [T1].
FULLWIDTH_CITE = re.compile(r"【([^】†]*)[^】]*】")
# Rupee amounts written with western grouping (₹5,839,148.75) or none (₹5839148.75).
CHART_REQUEST = re.compile(r"\b(chart|graph|plot|visuali[sz]e)\b", re.I)
# The app shows charts itself; an image link written by the model would only be a broken image.
MD_IMAGE = re.compile(r"!\[[^\]\n]*\]\([^)\n]*\)\s*")
ODD_CHARS = str.maketrans({"‐": "-", "‑": "-", " ": " ", " ": " ", " ": " ", "​": ""})
WHOLE_BOLD = re.compile(r"(?m)^\*\*([^*\n]{80,})\*\*((?:\s*\[[^\]\n]+\])*[.!]?)\s*$")
RUPEES = re.compile(r"(₹\s?|\bRs\.?\s?|\bINR\s?)(\d{1,3}(?:,\d{3})+|\d{4,})(\.\d+)?")


def indian_grouping(digits: str) -> str:
    """'5839148' -> '58,39,148' (last 3 digits, then groups of 2)."""
    if len(digits) <= 3:
        return digits
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return ",".join([head, *groups, tail])


CITE_GROUP = re.compile(r"\[([^\[\]\n]{1,60})\]")
CITE_ID = re.compile(r"[TDW]\d+")


def _clean_cite(m: re.Match) -> str:
    """[**T6**], [`T6`], [D49-D52] or [T1 D2] -> [T6] / [D49, D52] / [T1, D2], so the UI can turn
    them into source badges. Anything that is not only ids (e.g. a link text) is left alone."""
    inner = re.sub(r"[*_`]", "", m.group(1)).strip()
    ids = [t for t in re.split(r"[\s,;\-‐‑–]+", inner) if t]
    return f"[{', '.join(ids)}]" if ids and all(CITE_ID.fullmatch(t) for t in ids) else m.group(0)


def _close_bold(line: str) -> str:
    """A line with an unmatched ** would show literal asterisks: drop the stray marker."""
    if line.count("**") % 2 == 0:
        return line
    if line.lstrip().startswith("**"):
        return line.replace("**", "", 1)
    i = line.rfind("**")
    return line[:i] + line[i + 2:]


def tidy_answer(text: str) -> str:
    text = FULLWIDTH_CITE.sub(r"[\1]", text)
    text = MD_IMAGE.sub("", text)
    text = CITE_GROUP.sub(_clean_cite, text)
    # Non-breaking hyphens/spaces some models emit: they render as boxes in many fonts (PDF export).
    text = text.translate(ODD_CHARS)
    # A sentence that is bold from start to end reads as shouting: unbold it.
    text = "\n".join(_close_bold(line) for line in text.split("\n"))
    text = WHOLE_BOLD.sub(r"\1\2", text)
    text = RUPEES.sub(lambda m: m.group(1) + indian_grouping(m.group(2).replace(",", "")) + (m.group(3) or ""), text)
    return text.strip()


def friendly_error(e: Exception) -> str:
    """Readable text for the chat instead of a raw provider error dump."""
    if is_rate_limit(e):
        w = re.search(r"(?:try again|retry) in (?:(\d+)h)?(?:(\d+)m)?(?:([\d.]+)s)?", str(e))
        h, m, s = (int(float(x)) if x else 0 for x in (w.groups() if w else (None, None, None)))
        if h or m or s:
            when = f" Try again in about {f'{h} h {m} min' if h else f'{max(m, 1)} min'}."
        else:
            when = " Try again later."
        models = [m for _, m in candidates()]
        if len(models) > 1:
            tip = (f" All configured models ({', '.join(models)}) have reached their free limit. "
                   "You can add more model names, comma separated, to GEMINI_MODEL / GROQ_MODEL in backend/.env.")
        else:
            tip = (" Adding a second provider key (GOOGLE_API_KEY / GROQ_API_KEY) or more model names in "
                   "backend/.env lets the app switch automatically.")
        return ("The AI's free usage limit has been reached, so this question could not be answered."
                + when + tip)
    return f"{type(e).__name__}: {e}"


def _history_note(m: dict) -> str:
    """Compact record of what an earlier answer was based on, so follow-ups can reuse it."""
    notes = []
    for c in m.get("citations") or []:
        if c["type"] == "table":
            notes.append(f"[{c['id']}] SQL: {c['sql'][:600]}")
        elif c["type"] == "document":
            notes.append(f"[{c['id']}] {c['filename']} (dated {c.get('doc_date')}), "
                         f"section \"{c.get('section')}\"")
        elif c["type"] == "web":
            notes.append(f"[{c['id']}] {c.get('title')} {c.get('url')}")
    if m.get("chart"):
        notes.append(f"(A {m['chart']['type']} chart titled \"{m['chart']['title']}\" was shown.)")
    return ("\n\n<sources used>\n" + "\n".join(notes) + "\n</sources used>") if notes else ""


def build_history(chat_id: str) -> tuple[list[BaseMessage], dict[str, dict]]:
    """Earlier turns of THIS chat (the new question is already saved as the last message)."""
    msgs = db.list_messages(chat_id)[:-1][-config.HISTORY_MESSAGES:]
    history: list[BaseMessage] = []
    prior: dict[str, dict] = {}
    for m in msgs:
        if m["role"] == "user":
            history.append(HumanMessage(content=m["content"]))
        else:
            history.append(AIMessage(content=m["content"] + _history_note(m)))
            for c in m.get("citations") or []:
                prior[c["id"]] = c
    # Ids of all earlier citations in the chat (even beyond the window) keep numbering unique.
    for m in db.list_messages(chat_id):
        for c in m.get("citations") or []:
            prior.setdefault(c["id"], c)
    return history, prior


async def answer(chat_id: str, question: str, web_search: bool) -> AsyncIterator[dict]:
    """Run the agent and yield events: status..., then done (with the saved message) or error."""
    history, prior = build_history(chat_id)
    ctx = RequestContext(web_search=web_search, prior_citations=prior)

    async def run():
        graph = build_graph(ctx)
        system = SystemMessage(content=build_system_prompt(web_search))
        limits = {"recursion_limit": config.MAX_AGENT_STEPS * 2 + 1}
        state = await graph.ainvoke(
            {"messages": [system, *history, HumanMessage(content=question)]}, limits)
        if ctx.chart is None and CHART_REQUEST.search(question):
            # The user asked for a chart but the model only described one: ask once more.
            state = await graph.ainvoke({"messages": [*state["messages"], HumanMessage(content=(
                "You did not call make_chart, so no chart is shown to the user. Call make_chart now "
                "with the SQL for the requested chart, then give the short description again."))]}, limits)
        text = tidy_answer(re.sub(r"(?s)<sources used>.*?(</sources used>|$)", "", text_of(state["messages"][-1])))

        # Citing an id that no tool produced means the facts were not looked up (made up). Ask once
        # to redo it with the tools; if it still happens, refuse rather than show invented numbers.
        bad = ctx.unknown_citations(text)
        if bad:
            state = await graph.ainvoke({"messages": [*state["messages"], HumanMessage(content=(
                f"Your answer cites {', '.join(bad)}, but no tool returned those ids. Never invent data "
                "or sources: call the tools now to get the facts, then answer again citing only the ids "
                "the tools return."))]}, limits)
            text = tidy_answer(re.sub(r"(?s)<sources used>.*?(</sources used>|$)", "", text_of(state["messages"][-1])))
            if ctx.unknown_citations(text):
                text = ("I could not produce an answer that is backed by the uploaded sources for this "
                        "question, so I am not showing one. Please try again.")
        return text

    task = asyncio.create_task(run())
    while not task.done():
        try:
            event = await asyncio.wait_for(ctx.events.get(), timeout=0.25)
            yield event
        except asyncio.TimeoutError:
            continue
    while not ctx.events.empty():
        yield ctx.events.get_nowait()

    try:
        text = task.result()
        if not text:
            text = "I could not produce an answer for this question."
    except GraphRecursionError:
        text = ("I could not finish this question within the step limit. "
                "Please try rephrasing it or splitting it into smaller questions.")
    except Exception as e:                           # noqa: BLE001
        yield {"type": "error", "text": friendly_error(e)}
        return

    citations = ctx.used_citations(text)
    yield {"type": "final", "content": text, "citations": citations, "chart": ctx.chart}
