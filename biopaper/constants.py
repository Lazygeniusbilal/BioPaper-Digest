"""Values you may need to update: models, links and preset topics."""

# Suggested models per provider. The first one is the default.
MODELS = {
    "Anthropic": ("claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5"),
    "OpenAI": ("gpt-6.3-astra", "gpt-6.2-sol", "gpt-6-luna", "gpt-5-nano"),
    "Groq": ("openai/gpt-oss-120b", "openai/gpt-oss-20b", "llama-3.3-70b-versatile"),
}

# Where users create an API key.
API_KEY_URLS = {
    "Anthropic": "https://platform.claude.com/settings/keys",
    "OpenAI": "https://platform.openai.com/api-keys",
    "Groq": "https://console.groq.com/keys",
}

# Groq models that enforce our output schema. Others, including Llama, only offer JSON mode.
GROQ_STRICT_MODELS = {
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
    "qwen/qwen3.8-27b",
    "meta-models/muse-spark-open",
}

PUBMED_API_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
PUBMED_ARTICLE_URL = "https://pubmed.ncbi.nlm.nih.gov/"

# "Best match" collects up to SEARCH_CANDIDATES papers. If there are more than RERANK_CANDIDATES,
# the LLM first picks that many by title. It then ranks those by abstract. More costs more.
SEARCH_CANDIDATES = 500
RERANK_CANDIDATES = 100

# Preset topic -> PubMed query. These searches need no API key.
PRESETS = {
    "Noninvasive prenatal testing": (
        '("noninvasive prenatal testing"[MeSH Terms] OR "noninvasive prenatal"[Title/Abstract] '
        'OR "non-invasive prenatal"[Title/Abstract] OR NIPT[Title/Abstract])'
    ),
    "Single-gene cfDNA": (
        '("cell-free DNA"[Title/Abstract] OR cfDNA[Title/Abstract] OR "cell-free fetal DNA"'
        '[Title/Abstract]) AND ("single-gene"[Title/Abstract] OR monogenic[Title/Abstract] '
        'OR "single gene"[Title/Abstract]) AND (prenatal[Title/Abstract] OR fetal[Title/Abstract])'
    ),
    "Fetal RhD": (
        '("fetal RHD"[Title/Abstract] OR "RHD genotyping"[Title/Abstract] OR '
        '"Rh-Hr Blood-Group System"[MeSH Terms] OR RhD[Title/Abstract]) AND '
        '(fetal[Title/Abstract] OR prenatal[Title/Abstract] OR pregnancy[MeSH Terms])'
    ),
    "Trisomy 21, 18 and 13 screening": (
        '("cell-free DNA"[Title/Abstract] OR cfDNA[Title/Abstract] OR "cell-free fetal '
        'DNA"[Title/Abstract] OR "noninvasive prenatal"[Title/Abstract] OR "non-invasive '
        'prenatal"[Title/Abstract] OR NIPT[Title/Abstract] OR NIPS[Title/Abstract]) AND '
        '("trisomy 21"[Title/Abstract] OR "trisomy 18"[Title/Abstract] OR "trisomy '
        '13"[Title/Abstract] OR "Down syndrome"[Title/Abstract] OR "common '
        'trisomies"[Title/Abstract] OR "common aneuploidies"[Title/Abstract])'
    ),
    "Microdeletions (22q11.2)": (
        '(microdeletion[Title/Abstract] OR microdeletions[Title/Abstract] OR '
        '22q11.2[Title/Abstract] OR 22q11[Title/Abstract] OR DiGeorge[Title/Abstract]) AND '
        '(prenatal[Title/Abstract] OR "cell-free DNA"[Title/Abstract] OR cfDNA[Title/Abstract] '
        'OR NIPT[Title/Abstract] OR "prenatal diagnosis"[MeSH Terms])'
    ),
    "Sex chromosome aneuploidies": (
        '("sex chromosome aneuploidy"[Title/Abstract] OR "sex chromosome '
        'aneuploidies"[Title/Abstract] OR "sex chromosome abnormalities"[Title/Abstract] OR '
        '"Turner syndrome"[Title/Abstract] OR "Klinefelter syndrome"[Title/Abstract] OR '
        '"monosomy X"[Title/Abstract]) AND (prenatal[Title/Abstract] OR "cell-free '
        'DNA"[Title/Abstract] OR cfDNA[Title/Abstract] OR NIPT[Title/Abstract] OR "prenatal '
        'diagnosis"[MeSH Terms])'
    ),
    "Low fetal fraction and no-call results": (
        '("fetal fraction"[Title/Abstract] OR "no-call"[Title/Abstract] OR "test '
        'failure"[Title/Abstract] OR "failed NIPT"[Title/Abstract]) AND ("cell-free '
        'DNA"[Title/Abstract] OR cfDNA[Title/Abstract] OR "cell-free fetal '
        'DNA"[Title/Abstract] OR "noninvasive prenatal"[Title/Abstract] OR "non-invasive '
        'prenatal"[Title/Abstract] OR NIPT[Title/Abstract] OR NIPS[Title/Abstract])'
    ),
    "False positives and placental mosaicism": (
        '("false positive"[Title/Abstract] OR "false positives"[Title/Abstract] OR '
        '"false-positive"[Title/Abstract] OR discordant[Title/Abstract] OR "confined placental '
        'mosaicism"[Title/Abstract] OR "placental mosaicism"[Title/Abstract]) AND ("cell-free '
        'DNA"[Title/Abstract] OR cfDNA[Title/Abstract] OR "cell-free fetal '
        'DNA"[Title/Abstract] OR "noninvasive prenatal"[Title/Abstract] OR "non-invasive '
        'prenatal"[Title/Abstract] OR NIPT[Title/Abstract] OR NIPS[Title/Abstract]) AND '
        '(prenatal[Title/Abstract] OR fetal[Title/Abstract] OR pregnancy[Title/Abstract] OR '
        'pregnancies[Title/Abstract])'
    ),
    "NIPT in twin pregnancies": (
        '("cell-free DNA"[Title/Abstract] OR cfDNA[Title/Abstract] OR "cell-free fetal '
        'DNA"[Title/Abstract] OR "noninvasive prenatal"[Title/Abstract] OR "non-invasive '
        'prenatal"[Title/Abstract] OR NIPT[Title/Abstract] OR NIPS[Title/Abstract]) AND ("twin '
        'pregnancy"[Title/Abstract] OR "twin pregnancies"[Title/Abstract] OR "twin '
        'gestation"[Title/Abstract] OR "twin gestations"[Title/Abstract] OR "multiple '
        'pregnancy"[Title/Abstract] OR "multiple pregnancies"[Title/Abstract] OR "multiple '
        'gestation"[Title/Abstract] OR "multiple gestations"[Title/Abstract] OR "vanishing '
        'twin"[Title/Abstract] OR dichorionic[Title/Abstract] OR monochorionic[Title/Abstract] '
        'OR "pregnancy, twin"[MeSH Terms])'
    ),
    "Expanded carrier screening": (
        '("expanded carrier screening"[Title/Abstract] OR "carrier screening"[Title/Abstract] '
        'OR "genetic carrier screening"[MeSH Terms]) AND (reproductive[Title/Abstract] OR '
        'preconception[Title/Abstract] OR prenatal[Title/Abstract] OR '
        'pregnancy[Title/Abstract] OR couples[Title/Abstract] OR expanded[Title/Abstract])'
    ),
    "Prenatal exome and genome sequencing": (
        '(exome[Title/Abstract] OR "genome sequencing"[Title/Abstract] OR "exome '
        'sequencing"[MeSH Terms]) AND (prenatal[Title/Abstract] OR "fetal '
        'anomalies"[Title/Abstract] OR "fetal structural anomalies"[Title/Abstract] OR '
        'fetuses[Title/Abstract] OR "prenatal diagnosis"[MeSH Terms])'
    ),
    "Chromosomal microarray in prenatal diagnosis": (
        '("chromosomal microarray"[Title/Abstract] OR "microarray analysis"[Title/Abstract] OR '
        '"SNP array"[Title/Abstract] OR "array CGH"[Title/Abstract] OR "copy number '
        'variants"[Title/Abstract]) AND (prenatal[Title/Abstract] OR fetuses[Title/Abstract] '
        'OR amniocentesis[Title/Abstract] OR "chorionic villus sampling"[Title/Abstract] OR '
        '"prenatal diagnosis"[MeSH Terms])'
    ),
    "Incidental maternal findings, including cancer": (
        '("cell-free DNA"[Title/Abstract] OR cfDNA[Title/Abstract] OR "cell-free fetal '
        'DNA"[Title/Abstract] OR "noninvasive prenatal"[Title/Abstract] OR "non-invasive '
        'prenatal"[Title/Abstract] OR NIPT[Title/Abstract] OR NIPS[Title/Abstract]) AND '
        '("maternal malignancy"[Title/Abstract] OR "maternal malignancies"[Title/Abstract] OR '
        '"maternal cancer"[Title/Abstract] OR "occult malignancy"[Title/Abstract] OR '
        '"incidental findings"[Title/Abstract] OR "incidental finding"[Title/Abstract] OR '
        '"maternal copy number"[Title/Abstract] OR "cancer in pregnancy"[Title/Abstract])'
    ),
}
