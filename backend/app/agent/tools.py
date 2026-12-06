"""Tools the agent can call. Each tool records a citation in the request context
and returns text that carries the citation id(s) for the model to quote."""
import json

from langchain_core.tools import tool

from .. import config
from ..ingest import documents, tables
from .context import RequestContext

MAX_ROWS_TO_MODEL = 60
CHART_TYPES = {"bar", "line", "pie"}


def _records(df, limit: int) -> list[dict]:
    return json.loads(df.head(limit).to_json(orient="records", date_format="iso"))


def _as_text(df) -> str:
    """Markdown table for the model. Money keeps 2 decimals; whole-number columns (counts, units)
    are shown without '.00' so the model does not write '23.00 units'."""
    df = df.copy()
    for col in df.select_dtypes("number").columns:
        s = df[col].dropna()
        if len(s) and (s == s.round()).all():
            df[col] = df[col].astype("Int64")
    return df.to_markdown(index=False, floatfmt=".2f")


def make_tools(ctx: RequestContext) -> list:

    @tool
    def run_sql(query: str) -> str:
        """Run ONE read-only DuckDB SQL query (SELECT or WITH ... SELECT) over the uploaded tables
        and return the result. Use this for every number, count, total, ranking or list that comes
        from the tables. Join tables on their key columns."""
        ctx.emit({"type": "status", "text": "Running SQL on the uploaded tables..."})
        try:
            q, df = tables.run_select(query)
        except Exception as e:                       # noqa: BLE001 - message goes back to the model
            return f"SQL ERROR: {e}\nFix the query and call run_sql again."
        cid = ctx.add_citation("table", {
            "tables": tables.tables_used(q), "sql": q, "row_count": len(df),
            "columns": [str(c) for c in df.columns], "preview": _records(df, 15)})
        body = _as_text(df.head(MAX_ROWS_TO_MODEL)) if len(df) else "(no rows)"
        more = f"\n... {len(df) - MAX_ROWS_TO_MODEL} more rows not shown" if len(df) > MAX_ROWS_TO_MODEL else ""
        return f"Citation id: [{cid}]  ({len(df)} rows)\n{body}{more}"

    @tool
    def search_documents(query: str) -> str:
        """Search the uploaded documents (policies, notices, job descriptions, ...). Returns the most
        relevant passages grouped by document family, with every version of that family listed newest
        first and marked LATEST or OLDER, including document dates, page/section and citation ids."""
        ctx.emit({"type": "status", "text": "Searching the documents..."})
        families = documents.search(query)
        if not families:
            return "NO RELEVANT PASSAGES FOUND (no documents are uploaded or nothing matched)."
        out = []
        for fam in families:
            out.append(f"=== Document family: {fam['family']} ({len(fam['versions'])} version(s)) ===")
            latest = fam["versions"][0] if fam["versions"] else None
            for v in fam["versions"]:
                label = "LATEST VERSION" if v["is_latest"] else (
                    f"OLDER VERSION (superseded by {latest['filename']} dated {latest['doc_date']})")
                ver = f", version {v['version']}" if v.get("version") else ""
                out.append(f"--- {label}: {v['filename']} (document date {v['doc_date'] or 'unknown'}{ver}) ---")
                if not v["passages"]:
                    out.append("(no passages)")
                for p in v["passages"]:
                    cid = ctx.add_citation("document", {
                        "filename": v["filename"], "title": v["title"], "family": fam["family"],
                        "doc_date": v["doc_date"], "version": v.get("version"),
                        "page": p["page"], "section": p["section"], "is_latest": v["is_latest"],
                        "snippet": p["text"][:600]})
                    where = f"page {p['page']}, " if p["page"] else ""
                    out.append(f"[{cid}] ({where}section \"{p['section']}\")\n{p['text']}")
        return "\n".join(out)

    @tool
    def make_chart(sql: str, chart_type: str, label_column: str, value_column: str,
                   title: str, x_label: str, y_label: str) -> str:
        """Create a chart shown inline in the chat. `sql` must be a read-only query over the uploaded
        tables that returns `label_column` (categories / dates on the x-axis) and `value_column`
        (numbers). chart_type is one of: bar, line, pie. Always give a title and axis labels."""
        ctx.emit({"type": "status", "text": "Building the chart..."})
        chart_type = chart_type.lower().strip()
        if chart_type not in CHART_TYPES:
            return f"ERROR: chart_type must be one of {sorted(CHART_TYPES)}"
        try:
            q, df = tables.run_select(sql)
        except Exception as e:                       # noqa: BLE001
            return f"SQL ERROR: {e}\nFix the query and call make_chart again."
        missing = [c for c in (label_column, value_column) if c not in df.columns]
        if missing:
            return f"ERROR: columns {missing} not in query result columns {list(df.columns)}"
        if len(df) > 200:
            return "ERROR: too many points (more than 200). Aggregate the data first."
        cid = ctx.add_citation("table", {
            "tables": tables.tables_used(q), "sql": q, "row_count": len(df),
            "columns": [str(c) for c in df.columns], "preview": _records(df, 15)})
        data = [{"label": str(r[label_column]), "value": float(r[value_column] or 0)}
                for r in _records(df, 200)]
        ctx.chart = {"type": chart_type, "title": title, "x_label": x_label, "y_label": y_label,
                     "data": data, "citation_id": cid}
        return (f"Chart created. Citation id: [{cid}]. Data points:\n"
                + _as_text(df))

    tool_list = [run_sql, search_documents, make_chart]

    if ctx.web_search:
        @tool
        def web_search(query: str) -> str:
            """Search the public web (only for facts that are not in the uploaded files).
            For current rules or prices, name the official source and the current year in the query.
            Returns results with titles, URLs, publish dates (when known) and citation ids."""
            ctx.emit({"type": "status", "text": "Searching the web..."})
            if not config.TAVILY_API_KEY:
                return "WEB SEARCH UNAVAILABLE: TAVILY_API_KEY is not configured on the server."
            from tavily import TavilyClient
            try:
                res = TavilyClient(api_key=config.TAVILY_API_KEY).search(query, max_results=5, search_depth="advanced")
            except Exception as e:                   # noqa: BLE001
                return f"WEB SEARCH ERROR: {e}"
            lines = []
            for r in res.get("results", []):
                cid = ctx.add_citation("web", {"title": r.get("title", ""), "url": r.get("url", ""),
                                               "snippet": (r.get("content") or "")[:500]})
                date = f" - published {r['published_date']}" if r.get("published_date") else ""
                lines.append(f"[{cid}] {r.get('title')} ({r.get('url')}){date}\n{(r.get('content') or '')[:1200]}")
            return "\n\n".join(lines) or "No web results."

        tool_list.append(web_search)

    return tool_list
