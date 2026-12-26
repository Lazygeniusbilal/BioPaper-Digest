# BioPaper Digest

Single-page Streamlit app for clinicians and genetic counselors. It finds papers on PubMed or reads uploaded PDFs, then uses an LLM to extract structured clinical/statistical summaries, exported as Markdown or CSV. The original client brief is `context.md` (gitignored).

## Commands

```bash
uv run streamlit run app.py          # start the app
uv run pytest                        # all tests; no network or API keys needed
uv run pytest tests/test_digest.py   # one file
uvx ruff check --select E,F,I --line-length 100 --ignore E501 .
uv export --no-dev --no-hashes --no-emit-project -o requirements.txt   # after changing dependencies
```

Add dependencies with `uv add`. Streamlit Community Cloud users install from `requirements.txt`, so never edit it by hand.

## Where things go

- `app.py`: UI only. Logic belongs in `biopaper/`, which must not import Streamlit.
- `.streamlit/config.toml`: theme (light and dark). Change the look here first; `assets/style.css` is only for what the theme cannot do.
- `biopaper/constants.py`: model names, key links, PubMed URLs, preset topics.
- `biopaper/prompts.py`: all prompt text.
- `biopaper/models.py`: `Paper` and the output schema. Field descriptions are sent to the LLM, so treat them as prompt text.
- `biopaper/llm.py`: `generate()` is the only entry point to any provider.
- `biopaper/digest.py`: query building, reranking, summarizing, quote check.
- `evals/`: golden dataset and `evaluate.py`, which calls real PubMed and LLMs. Keep it out of `pytest`; do not edit `golden.jsonl` between runs you want to compare.

To add a provider: add its models and key link to `constants.py`, a `_call_*` function and `PROVIDERS` entry in `llm.py`, a case in `tests/test_providers.py`, and a row in the README table (a test compares the table with `constants.py`).

## Rules that are easy to break

**Accuracy**
- Never fill in, calculate or estimate a missing value. Unreported means `null`, shown as "Not reported".
- Every metric, sample size and follow-up figure carries a verbatim quote. `is_verified()` checks it against the paper; failures must stay visibly marked "unverified" in the UI and exports.
- Never silently truncate paper text. If it is too long, show an error.

**Schema**
- One schema serves all providers. `strict_schema()` makes every field required, so express optional values as `X | None`.
- Enforce list lengths with Pydantic validators, not JSON schema keywords.
- Groq models outside `GROQ_STRICT_MODELS` (including Llama) only get JSON mode.

**Privacy and safety**
- API keys and uploads stay in `st.session_state`. Do not log them, write them to disk, or use `st.cache_data`/`st.cache_resource`, which are shared between visitors.
- Text from papers, filenames and the LLM is untrusted. Pass it through `escape_md()` before `st.markdown` or Markdown export, and `_safe_cell()` for CSV.
- Typed questions are untrusted too. The query call also returns `in_scope`; if false, show `OUT_OF_SCOPE` and never search PubMed. Presets skip this check.
- Keep `store=False` on OpenAI calls: manuscripts may be unpublished.

**PubMed**
- Keep the request throttle: NCBI allows 3 requests/second without a key.
- Do not put raw `requests` errors in messages; use `PubMedError`.
- Preset topics must work without an LLM key. Any other question goes through the LLM.
- Only "Best match" is reranked, by the LLM over `RERANK_CANDIDATES` abstracts. If a search finds more (up to `SEARCH_CANDIDATES`), the LLM first shortlists them by title; "Most recent" stays in date order. If ranking fails, show PubMed's order with a visible warning.

**PDF**
- `pdf.py` reads words in the file's own order with a font-relative gap. `page.extract_text()` scrambles two-column pages, and the default gap runs words together. Check changes against real journal PDFs, not only generated ones.
- Do not switch to PyMuPDF: its AGPL license is a problem for client delivery.

## Conventions

- User-facing failures raise `LLMError`, `PubMedError` or `PDFError` with a plain-language message. One failed paper must not stop the batch.
- Tests never call real services: `test_app.py` replaces `digest.generate`, `pubmed.search` and `pubmed.find_candidates`; `test_providers.py` runs the real SDKs against a local server.
- Check provider docs before changing SDK calls or model IDs; they change often.
- Update `README.md` when behaviour, setup or file layout changes.
- Out of scope unless asked: accounts, saved history, OCR, automatic full-text download.
