"""Export a chat as PDF: every message in order with timestamp, web-search state,
charts and the citations under each answer."""
import base64
import html
import io
import re
from datetime import datetime
from pathlib import Path

import markdown
from xhtml2pdf import pisa

from .. import db
from ..agent.runner import ODD_CHARS


def _font_path() -> str | None:
    """DejaVu Sans ships with matplotlib and has the Rupee sign and other Unicode glyphs."""
    try:
        import matplotlib
        p = Path(matplotlib.get_data_path()) / "fonts" / "ttf" / "DejaVuSans.ttf"
        return str(p) if p.exists() else None
    except Exception:                                # noqa: BLE001
        return None


def _font_bold_path() -> str | None:
    p = _font_path()
    if not p:
        return None
    b = Path(p).with_name("DejaVuSans-Bold.ttf")
    return str(b) if b.exists() else None


def _fmt_ts(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%d %b %Y, %H:%M:%S")
    except ValueError:
        return iso


def chart_png(chart: dict) -> bytes:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    labels = [d["label"] for d in chart["data"]]
    values = [d["value"] for d in chart["data"]]
    fig, ax = plt.subplots(figsize=(7.5, 3.8), dpi=130)
    if chart["type"] == "pie":
        ax.pie(values, labels=labels, autopct="%1.1f%%", textprops={"fontsize": 8},
               colors=["#c5ec2c", "#111111", "#9ca3af", "#e8fb9a", "#4b5563", "#d1d5db"],
               wedgeprops={"edgecolor": "white"})
        ax.axis("equal")
    else:
        if chart["type"] == "line":
            ax.plot(labels, values, marker="o", color="#111111", markerfacecolor="#c5ec2c", markeredgecolor="#111111")
        else:
            ax.bar(labels, values, color="#c5ec2c", edgecolor="#111111", linewidth=0.8)
        ax.set_xlabel(chart.get("x_label", ""))
        ax.set_ylabel(chart.get("y_label", ""))
        ax.tick_params(axis="x", labelrotation=30, labelsize=8)
        ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
        ax.grid(axis="y", alpha=0.3)
    ax.set_title(chart.get("title", ""))
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    return buf.getvalue()


def _loosen_lists(text: str) -> str:
    """Python-Markdown needs a blank line before a list (the web UI does not): add one."""
    item = re.compile(r"\s*(?:[-*+]|\d+\.)\s+")
    out = []
    for line in text.splitlines():
        if item.match(line) and out and out[-1].strip() and not item.match(out[-1]):
            out.append("")
        out.append(line)
    return "\n".join(out)


def _citation_html(c: dict) -> str:
    e = html.escape
    if c["type"] == "document":
        where = []
        if c.get("page"):
            where.append(f"page {c['page']}")
        if c.get("section"):
            where.append(f"section \"{e(str(c['section']))}\"")
        latest = "latest version" if c.get("is_latest") else "older version"
        snippet = e((c.get("snippet") or "")[:300])
        return (f"<p class='cit'><b>[{c['id']}] Document:</b> {e(c['filename'])} &middot; document date "
                f"{e(str(c.get('doc_date') or 'unknown'))} ({latest}) &middot; {', '.join(where)}<br/>"
                f"<span class='snip'>&ldquo;{snippet}&rdquo;</span></p>")
    if c["type"] == "table":
        sql = e(c.get("sql", "")).replace("\n", "<br/>")
        return (f"<p class='cit'><b>[{c['id']}] Tables:</b> {e(', '.join(c.get('tables') or []))} "
                f"&middot; {c.get('row_count', 0)} result row(s)<br/><span class='sql'>{sql}</span></p>")
    return (f"<p class='cit'><b>[{c['id']}] Web:</b> {e(c.get('title') or '')}<br/>"
            f"<a href='{e(c.get('url') or '')}'>{e(c.get('url') or '')}</a></p>")


def export_chat_pdf(chat_id: str) -> bytes:
    chat = db.get_chat(chat_id)
    if not chat:
        raise KeyError(chat_id)
    msgs = db.list_messages(chat_id)

    font, bold = _font_path(), _font_bold_path()
    font_css = ""
    if font:
        font_css = f"@font-face {{ font-family: DejaVu; src: url('{Path(font).as_uri()}'); }}\n"
        if bold:
            font_css += (f"@font-face {{ font-family: DejaVu; font-weight: bold; "
                         f"src: url('{Path(bold).as_uri()}'); }}\n")
    family = "DejaVu" if font else "Helvetica"

    css = font_css + f"""
    @page {{ size: A4; margin: 1.6cm 1.5cm; }}
    body {{ font-family: {family}; font-size: 9.5pt; color: #111111; }}
    h1 {{ font-size: 16pt; color: #111111; margin-bottom: 2px; }}
    .meta {{ color: #6b7280; font-size: 8.5pt; }}
    .msg {{ margin-top: 10px; padding: 6px 9px; border-left: 3px solid #e6e6e0; }}
    .user {{ border-left-color: #111111; background-color: #f2fcc8; }}
    .assistant {{ border-left-color: #c5ec2c; }}
    .head {{ font-size: 8.5pt; color: #4b5563; margin-bottom: 3px; }}
    table {{ border: 0.5px solid #9ca3af; margin: 4px 0; }}
    th, td {{ border: 0.5px solid #9ca3af; padding: 2px 4px; font-size: 8.5pt; }}
    th {{ background-color: #111111; color: #d8f86a; }}
    .sources {{ margin-top: 5px; padding: 4px 7px; background-color: #f9fafb; border: 0.5px solid #e5e7eb; }}
    .sources-title {{ font-size: 8.5pt; color: #374151; font-weight: bold; }}
    .cit {{ font-size: 8pt; margin: 3px 0; }}
    .snip {{ color: #6b7280; }}
    .sql {{ font-family: Courier; font-size: 7.5pt; color: #111827; }}
    code {{ font-family: Courier; }}
    """
    parts = [f"<html><head><meta charset='utf-8'><style>{css}</style></head><body>",
             f"<h1>{html.escape(chat['title'])}</h1>",
             f"<p class='meta'>Chat exported {datetime.now().strftime('%d %b %Y, %H:%M:%S')} "
             f"&middot; {len(msgs)} messages</p>"]
    for m in msgs:
        role = "You" if m["role"] == "user" else "Assistant"
        web = "Web search: ON" if m["web_search"] else "Web search: OFF"
        head = f"<b>{role}</b> &middot; {_fmt_ts(m['created_at'])}"
        if m["role"] == "user":
            head += f" &middot; {web}"
        body = markdown.markdown(_loosen_lists(m["content"].translate(ODD_CHARS)), extensions=["tables", "fenced_code", "sane_lists"])
        parts.append(f"<div class='msg {m['role']}'><div class='head'>{head}</div>{body}")
        if m.get("chart"):
            b64 = base64.b64encode(chart_png(m["chart"])).decode()
            parts.append(f"<p><img src='data:image/png;base64,{b64}' width='480'/></p>")
        if m["role"] == "assistant" and m.get("citations"):
            parts.append("<div class='sources'><div class='sources-title'>Sources</div>"
                         + "".join(_citation_html(c) for c in m["citations"]) + "</div>")
        parts.append("</div>")
    parts.append("</body></html>")

    out = io.BytesIO()
    result = pisa.CreatePDF("".join(parts), dest=out, encoding="utf-8")
    if result.err:
        raise RuntimeError("PDF generation failed")
    return out.getvalue()
