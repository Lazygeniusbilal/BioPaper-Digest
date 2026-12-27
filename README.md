# BioPaper Digest

A Streamlit app that finds biomedical papers on PubMed, or reads PDFs you upload, and turns them into structured clinical and statistical summaries.

**Live app:** <https://biopaper-digest-psqeeccegbdeykzyfkdhgv.streamlit.app/>

Each summary covers:

- **Study design & cohort:** sample size, selected or unselected population, follow-up/attrition
- **Key metrics:** sensitivity, specificity, PPV and NPV with confidence intervals, per condition
- **Methodological caveats:** 1–2 points on sample size or selection bias
- **Clinical takeaway:** 3 plain-language points

Summaries can be downloaded as Markdown or CSV: all or only the ones you tick, in one combined file
or as separate files in a ZIP.

## Run it locally

Requires Python 3.12 or newer.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

With [uv](https://docs.astral.sh/uv/): `uv run streamlit run app.py`.

## Run it with Docker

```bash
docker build -t biopaper-digest .
docker run --rm -p 8501:8501 biopaper-digest
```

Then open <http://localhost:8501>. Enter your API key in the sidebar as usual; none is stored in the image. After changing the code, build again.

## API keys

Enter a key for one provider in the sidebar. It is used to search with your own questions and to summarize papers. Preset topic searches need no key.

| Provider | Default model | Get a key |
|---|---|---|
| Anthropic | `claude-opus-5-6` | <https://platform.claude.com/settings/keys> |
| OpenAI | `gpt-6.3-astra` | <https://platform.openai.com/api-keys> |
| Groq | `openai/gpt-oss-120b` | <https://console.groq.com/keys> |

You can type any other model ID in the model box. On Groq, Llama models do not enforce the output format, so they fail more often than the default.

## How to use it

1. Choose a provider and enter your key.
2. In **Search PubMed**, type a question or choose a preset topic in the sidebar, then click **Search PubMed**. The app turns your question into a PubMed query behind the scenes. **Sort by** offers *Most recent* or *Best match* (see below). Tick the papers you want. If nothing is found, reword the question or widen the date range. Questions that are not about biomedical research, requests for personal medical advice, and attempts to change the app's instructions are not searched; the app asks for a relevant question instead.
3. In **Upload PDFs**, add one or more PDFs, up to 25 MB each. You can combine them with ticked papers.
4. Click **Summarize**, then tick the summaries you want and download them. With two or more ticked,
   choose one combined file or separate files (ZIP).

### How Best match works

1. The model writes 2–3 PubMed queries from your question. Preset topics use their ready-made query.
2. The app collects up to 500 papers from them, without duplicates.
3. If there are more than 100, which mostly happens with long date ranges, the model picks the 100 most promising by title.
4. The model reads the titles and abstracts of those and puts the most relevant first.

This sends up to 500 titles and 100 abstracts to your provider, so it is slower and costs more than *Most recent*. If ranking fails, for example because of a rate limit (likely on Groq's free plan), the app says so and shows PubMed's order. Without a key, preset topics also use PubMed's order. The limits are `SEARCH_CANDIDATES` and `RERANK_CANDIDATES` in `biopaper/constants.py`.

## Deploy to Streamlit Community Cloud

1. Push this folder to a GitHub repository.
2. At <https://share.streamlit.io>, create an app from that repository with `app.py` as the main file.
3. In the advanced settings, choose Python 3.12 or newer.

No secrets are needed: each visitor enters their own key.

## Accuracy and limits

- **Not medical advice.** Check figures against the original paper.
- For every metric, sample size and follow-up figure, the model must quote the paper. The app checks that the quote exists and contains the number, and marks it `unverified` if not. This catches invented numbers, but not a real number given the wrong label.
- PubMed supplies abstracts only, so many details may show as "Not reported". Upload the PDF for a fuller summary.
- Each PDF can be up to 25 MB. To change this, edit `maxUploadSize` in `.streamlit/config.toml`.
- Scanned PDFs are not supported. Complex tables may be read incorrectly.

## Privacy

- Keys, uploads and summaries stay in the browser session's memory on the server. The app does not log them or write them to disk.
- Your questions and the text you summarize are sent to the provider you choose, under its data policy. `claude-opus-5-6` requires 30-day data retention. Consider this before uploading unpublished or confidential manuscripts, and do not upload patient-identifiable data.

## Architecture

`app.py` handles the interface; all logic is in the `biopaper/` package, which does not depend on Streamlit. There is no database: everything lives in the browser session's memory.

```mermaid
flowchart TD
    user(["User"]) --> ui["app.py<br/>Streamlit interface"]

    ui -->|"typed question"| query["digest.py<br/>check scope, write PubMed query"]
    ui -->|"preset topic"| search["pubmed.py<br/>search and fetch abstracts"]
    ui -->|"PDF upload"| pdf["pdf.py<br/>extract text"]

    query --> search
    search <--> ncbi[("PubMed API")]
    search -->|"Best match"| rank["digest.py<br/>rank papers"]
    search -->|"Most recent"| papers["Papers the user selects"]
    rank --> papers
    pdf --> papers

    papers --> summarize["digest.py<br/>summarize each paper"]
    summarize --> check["export.py + digest.py<br/>check quotes, mark unverified figures"]
    check --> output["On-screen summary<br/>Markdown, CSV or ZIP"]

    query <--> llm["llm.py<br/>generate()"]
    rank <--> llm
    summarize <--> llm
    llm <--> providers[("Anthropic, OpenAI or Groq")]
```

Every model call goes through `generate()` in `llm.py`, which returns data in the structure defined in `models.py`.

## Code layout

| File | Purpose |
|---|---|
| `app.py` | User interface |
| `.streamlit/config.toml` | Upload size limit; colours, fonts and spacing, for light and dark mode |
| `assets/style.css` | The few styles the theme file cannot set |
| `biopaper/constants.py` | Model names, API key links, PubMed URLs, preset topics: update them here |
| `biopaper/prompts.py` | All prompts: edit wording here |
| `biopaper/models.py` | Output structure |
| `biopaper/llm.py` | LLM provider calls: add new providers here |
| `biopaper/digest.py` | Query building, ranking, summarizing, quote check |
| `biopaper/pubmed.py` | PubMed search |
| `biopaper/pdf.py` | PDF text extraction |
| `biopaper/export.py` | Markdown, CSV and ZIP downloads |
| `Dockerfile`, `.dockerignore` | Docker image, and which files may go into it |
| `evals/` | Golden dataset and script to measure search quality and the question guardrail: see `evals/README.md` |

Run the tests with `uv run pytest`. GitHub Actions (`.github/workflows/ci.yml`) runs them on every push, along with lint, a check that `requirements.txt` is current, and a Docker build. After changing dependencies, refresh `requirements.txt`:

```bash
uv export --no-dev --no-hashes --no-emit-project -o requirements.txt
```
