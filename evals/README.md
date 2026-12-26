# Search evaluation

`golden.jsonl` has 40 search questions with the papers that should be found, and 20 guardrail questions that must be refused or answered. The papers were collected and judged by LLMs, not validated by a clinical expert.

Set the API key for each provider you use (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GROQ_API_KEY`). `NCBI_API_KEY` is optional.

```bash
uv run python evals/evaluate.py check                                   # PMIDs against PubMed; no key
uv run python evals/evaluate.py judge --provider OpenAI --model MODEL   # once
uv run python evals/evaluate.py run --provider Anthropic --model MODEL  # after each change
uv run python evals/evaluate.py run --provider Anthropic --model MODEL --only G   # guardrail only
```

1. **check** compares every PMID, title and year with PubMed.
2. **judge** labels each paper relevant, partial or not relevant in `judgments.jsonl`. Use a different model from the one that made the dataset and the one you test. Then review the partial ones and edit their label. Only relevant papers are used for scoring. Rerunning continues where it stopped.
3. **run** tests the app's real *Best match* steps and both query prompts' guardrail. Details go to `results/`.

## Reading the scores

- **Recall in candidates** is low: the PubMed queries miss papers. Change the query prompt.
- **Recall drops after the title shortlist:** it leaves out good papers. Change the shortlist prompt.
- **Recall drops from the shortlist to the reranked top 20:** the ranking by abstract drops good papers.
- **Reranked is no better than PubMed order:** the ranking is not worth its cost.
- **nDCG** also rewards putting the known papers near the top.

The golden lists are not complete, so a result that is not listed can still be relevant. Use the scores to compare versions, not as absolute quality. Scores vary a little between identical runs. The search covers 1990-2026, far longer than the app's 30 or 90 days, so it mostly tests long date ranges. A full run sends up to 500 titles and 100 abstracts for each of the 40 questions, so try `--only R001,R002` first. If you hit rate limits, add `--workers 1`; questions that failed are listed as NOT SCORED.
