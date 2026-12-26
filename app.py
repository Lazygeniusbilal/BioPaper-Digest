"""BioPaper Digest: Streamlit interface. All logic lives in the `biopaper` package."""

from __future__ import annotations

import hashlib
from datetime import date, timedelta
from pathlib import Path

import streamlit as st

from biopaper import digest, pubmed
from biopaper.constants import PRESETS, RERANK_CANDIDATES, SEARCH_CANDIDATES
from biopaper.export import (
    DISCLAIMER,
    UNVERIFIED,
    Result,
    escape_md,
    export_file,
    summary_markdown,
)
from biopaper.llm import PROVIDERS, LLMError
from biopaper.models import Paper
from biopaper.pdf import PDFError, read_pdf

CUSTOM_RANGE = "Custom range"
RANGES = {"Last 30 days": 30, "Last 90 days": 90, CUSTOM_RANGE: None}
BEST_MATCH = "Best match"
SORTS = {"Most recent": "pub_date", BEST_MATCH: "relevance"}
STYLE = Path(__file__).parent / "assets" / "style.css"

st.set_page_config(page_title="BioPaper Digest", page_icon="🧬", layout="wide")
st.html(STYLE)
state = st.session_state
state.setdefault("question", "")
state.setdefault("queries", {})  # (question, provider, model, ranked) -> PubMed queries
state.setdefault("rankings", {})  # (question, provider, model, limit, PMIDs) -> ranked papers
state.setdefault("search", None)  # last pubmed.SearchResult
state.setdefault("search_note", "")  # how the last results were ranked
state.setdefault("search_warning", "")  # why the last results could not be ranked
state.setdefault("pdfs", {})  # file hash -> Paper, or an error message
state.setdefault("summaries", {})  # (content id, provider, model) -> Result
state.setdefault("shown", [])  # keys into summaries, in display order
state.setdefault("errors", [])  # (paper title, message) from the last run


# --- Sidebar ---------------------------------------------------------------


def use_preset() -> None:
    if state.preset:
        state.question = state.preset


with st.sidebar:
    st.header("Language model")
    provider = st.selectbox("Provider", list(PROVIDERS))
    model = st.selectbox(
        "Model",
        PROVIDERS[provider].models,
        key=f"model_{provider}",
        accept_new_options=True,
        help="Pick a suggestion or type any model ID your key can use.",
    )
    api_key = st.text_input(
        f"{provider} API key",
        type="password",
        key=f"key_{provider}",
        help=f"Create one at {PROVIDERS[provider].key_url}. It is kept only for this session.",
    )
    st.caption(f"Your questions and the papers you summarize are sent to {provider}.")

    st.header("PubMed search")
    st.selectbox(
        "Preset topic",
        list(PRESETS),
        index=None,
        key="preset",
        on_change=use_preset,
        placeholder="Choose a topic",
        help="Fills in the question box with a ready-made search that needs no API key.",
    )
    range_name = st.radio("Publication date", list(RANGES))
    end = date.today()
    start = end - timedelta(days=RANGES[range_name] or 365)
    if range_name == CUSTOM_RANGE:
        start = st.date_input("From", start, min_value=date(1900, 1, 1), max_value=end)
        end = st.date_input("To", end, min_value=date(1900, 1, 1), max_value=end)
    sort = st.selectbox(
        "Sort by",
        list(SORTS),
        help=f"Best match reads up to {RERANK_CANDIDATES} abstracts with your language model and "
        "puts the most relevant first. If a long date range finds more, it picks those abstracts "
        f"by title from up to {SEARCH_CANDIDATES} papers. It uses more tokens than Most recent. "
        "Without an API key, preset topics use PubMed's own ranking.",
    )
    max_results = st.slider("Maximum results", 5, 100, 20, step=5)


# --- Finding papers --------------------------------------------------------


def queries_for(question: str, ranked: bool) -> list[str]:
    """The query for a preset topic, or the LLM's: several if the results will be ranked."""
    if question in PRESETS:
        return [PRESETS[question]]
    key = (question, provider, model, ranked)
    if key not in state.queries:  # changing only the dates should not cost another LLM call
        llm = digest.make_generator(provider, model or "", api_key)
        state.queries[key] = (
            digest.build_queries(question, llm) if ranked else [digest.build_query(question, llm)]
        )
    return state.queries[key]


def find_papers(question: str) -> None:
    """Search PubMed and, for Best match, let the LLM rank a wider set of candidates."""
    ranked = sort == BEST_MATCH and bool(api_key.strip() and model)
    queries = queries_for(question, ranked)
    if not ranked:
        state.search = pubmed.search(queries[0], start, end, max_results, SORTS[sort])
        return

    papers = pubmed.find_candidates(queries, start, end, SEARCH_CANDIDATES)
    key = (question, provider, model, max_results, tuple(paper.pmid for paper in papers))
    try:
        if key not in state.rankings:  # do not pay twice for the same ranking
            llm = digest.make_generator(provider, model, api_key)
            state.rankings[key] = digest.best_matches(question, papers, max_results, llm)
        best = state.rankings[key]
        state.search_note = f"Ranked by {model} from {len(papers)} candidate papers."
        if len(papers) > RERANK_CANDIDATES:
            state.search_note += f" The {RERANK_CANDIDATES} most promising titles were ranked by abstract."
    except LLMError as error:
        best = papers[:max_results]
        state.search_warning = f"Could not rank by relevance, so this is PubMed's order. {error}"
    state.search = pubmed.SearchResult(len(papers), best)


def describe(paper: Paper) -> str:
    authors = ", ".join(paper.authors[:3]) + (" et al." if len(paper.authors) > 3 else "")
    return escape_md(" · ".join(filter(None, [authors, paper.journal, paper.published])))


def paper_title(paper: Paper) -> str:
    title = escape_md(paper.title)
    return f"[{title}]({paper.url})" if paper.url else title


def checkbox_row(label: str, key: str, disabled: bool = False):
    """A checkbox beside a container for its content, side by side on phones too."""
    row = st.container(horizontal=True, wrap=False)
    chosen = row.checkbox(
        label, key=key, disabled=disabled, label_visibility="collapsed", width="content"
    )
    return chosen, row.container(gap="xsmall")


def search_tab() -> list[Paper]:
    st.text_area(
        "Your question",
        key="question",
        placeholder="How accurate is cell-free DNA testing for fetal RhD in unselected pregnancies?",
        height=80,
        help="Questions need an API key. Preset topics from the sidebar do not.",
    )
    if st.button("Search PubMed", type="primary", icon=":material/search:"):
        state.search, state.search_note, state.search_warning = None, "", ""
        question = state.question.strip()
        if not question:
            st.error("Type a question or choose a preset topic first.")
        elif question not in PRESETS and not (api_key.strip() and model):
            st.error(
                f"To search with your own question, choose a model and enter your {provider} "
                "API key in the sidebar. Preset topics work without a key."
            )
        else:
            try:
                with st.spinner("Searching PubMed..."):
                    find_papers(question)
            except (LLMError, pubmed.PubMedError) as error:
                st.error(escape_md(str(error)))

    found = state.search
    if found is None:
        return []
    if not found.papers:
        st.info("No papers found. Try rewording your question or choosing a wider date range.")
        return []

    bar = st.container(
        horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"
    )
    bar.markdown(f"**Showing {len(found.papers)} of {found.total:,} papers**", width="content")
    select_all = bar.button("Select all", icon=":material/done_all:")
    if state.search_note:
        st.caption(escape_md(state.search_note))
    if state.search_warning:
        st.warning(escape_md(state.search_warning))
    if select_all:
        for paper in found.papers:
            state[f"pick_{paper.pmid}"] = bool(paper.text)
    picked = []
    for paper in found.papers:
        with st.container(border=True):
            chosen, body = checkbox_row(
                f"Select {paper.title}", f"pick_{paper.pmid}", disabled=not paper.text
            )
            body.markdown(f"##### {paper_title(paper)}", anchors=False)
            body.caption(describe(paper))
            if paper.text:
                body.expander("Abstract", type="compact").markdown(
                    "\n\n".join(escape_md(part) for part in paper.text.split("\n\n"))
                )
                if chosen:
                    picked.append(paper)
            else:
                body.caption("PubMed has no abstract. Upload the PDF to summarize this paper.")
    return picked


def upload_tab() -> list[Paper]:
    files = st.file_uploader("PDF manuscripts", type="pdf", accept_multiple_files=True)
    papers: dict[str, Paper] = {}
    parsed = {}
    for file in files:
        data = file.getvalue()
        file_id = hashlib.sha256(file.name.encode() + b"\0" + data).hexdigest()
        if file_id not in state.pdfs:
            with st.spinner(f"Reading {file.name}..."):
                try:
                    state.pdfs[file_id] = read_pdf(data, file.name)
                except PDFError as error:
                    state.pdfs[file_id] = str(error)
        entry = parsed[file_id] = state.pdfs[file_id]
        if isinstance(entry, str):
            st.error(f"{escape_md(file.name)}: {entry}")
        elif entry.content_id not in papers:
            papers[entry.content_id] = entry
            st.success(f"{escape_md(file.name)}: {len(entry.text.split()):,} words read.")
            if entry.note:
                st.warning(entry.note)
    state.pdfs = parsed  # forget files the user removed
    return list(papers.values())


# --- Summaries -------------------------------------------------------------


def run(papers: list[Paper]) -> None:
    llm = digest.make_generator(provider, model or "", api_key)
    state.shown, state.errors = [], []
    progress = st.progress(0.0)
    for number, paper in enumerate(papers):
        progress.progress(
            number / len(papers),
            f"Summarizing {number + 1} of {len(papers)}: {escape_md(paper.title)}",
        )
        key = (paper.content_id, provider, model)
        try:
            if key not in state.summaries:  # do not pay twice for the same paper
                state.summaries[key] = Result(paper, digest.summarize(paper, llm), model)
            state.shown.append(key)
        except LLMError as error:
            state.errors.append((paper.title, str(error)))
    progress.empty()


def highlight_unverified(markdown: str) -> str:
    """Show the flag as a coloured badge. Exports keep the plain text."""
    return markdown.replace(
        escape_md(f"[{UNVERIFIED}]"), f":orange-badge[:material/warning: {UNVERIFIED}]"
    )


def show_results() -> None:
    for title, message in state.errors:
        st.error(f"**{escape_md(title)}**: {escape_md(message)}")
    results = [state.summaries[key] for key in state.shown]
    if not results:
        return

    st.header("Summaries")
    st.caption(
        f"{DISCLAIMER} Values marked “unverified” could not be matched to a quote in the text."
    )
    ticks = ["export_" + "_".join(map(str, key)) for key in state.shown]
    for tick in ticks:
        state.setdefault(tick, True)
    panel = st.container(border=True)
    if len(results) > 1:
        buttons = panel.container(horizontal=True)
        if buttons.button("Select all summaries", icon=":material/done_all:"):
            state.update(dict.fromkeys(ticks, True))
        if buttons.button("Clear selection", icon=":material/close:"):
            state.update(dict.fromkeys(ticks, False))
    downloads = panel.container()  # filled last, once the checkboxes below are read

    picked = []
    for tick, result in zip(ticks, results):
        chosen, body = checkbox_row(f"Include {result.paper.title} in the download", tick)
        if chosen:
            picked.append(result)
        title = escape_md(result.paper.title)
        with body.expander(title, expanded=len(results) == 1, key=f"summary_{tick}"):
            details = describe(result.paper)
            origin = f"{result.paper.source_label} · {escape_md(result.model)}"
            st.caption(f"{details} · {origin}" if details else origin)
            if result.paper.url:
                st.markdown(f"[View on PubMed]({result.paper.url})")
            if result.paper.note:
                st.warning(result.paper.note)
            st.markdown(highlight_unverified(summary_markdown(result)), anchors=False)
    with downloads:
        show_downloads(picked, len(results))


def show_downloads(picked: list[Result], total: int) -> None:
    st.write(f"{len(picked)} of {total} selected for download.")
    separate = len(picked) > 1 and st.radio(
        "Download as",
        [False, True],
        format_func=lambda value: "Separate files (ZIP)" if value else "One combined file",
        key="separate",
        horizontal=True,
    )
    buttons = st.container(horizontal=True)
    for label, kind in (("Markdown", "md"), ("CSV", "csv")):
        content, name, mime = export_file(picked, kind, separate)
        buttons.download_button(
            f"Download {label}",
            content,
            name,
            mime,
            key=f"download_{kind}",
            on_click="ignore",
            disabled=not picked,
            icon=":material/download:",
        )


# --- Page ------------------------------------------------------------------

st.title("BioPaper Digest", anchor=False)
st.write("Find biomedical papers and turn them into structured clinical and statistical summaries.")

tab_search, tab_upload = st.tabs(
    [":material/search: Search PubMed", ":material/upload_file: Upload PDFs"]
)
with tab_search:
    selected = search_tab()
with tab_upload:
    uploaded = upload_tab()

queue = selected + uploaded
st.divider()
if st.button(
    f"Summarize {len(queue)} paper{'' if len(queue) == 1 else 's'}",
    type="primary",
    icon=":material/summarize:",
    disabled=not queue,
):
    if not api_key.strip():
        state.shown, state.errors = [], []
        st.error(f"Enter your {provider} API key in the sidebar.")
    elif not model:
        st.error("Choose a model in the sidebar.")
    else:
        run(queue)
show_results()
