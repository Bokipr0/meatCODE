# Multimodal retrieval numerical reasoning and sensory evidence

Research cutoff: 2026-11-03. This is a targeted primary-literature review, not a systematic review or a new benchmark run. Published comparisons narrow MeatCODE's choices substantially; they do not establish a universally best current vendor stack. Reported point differences below are not called statistically significant unless a test is verified. Main sources were read at methods/results level; failed full-text access is identified.

## Which multimodal retrieval and reranking results transfer to MeatCODE?

### Takeaway

Preserving page/figure information and retaining strong text retrieval/reranking are already supported by multiple benchmarks. A practical shortlist is a good text pipeline plus one visual late-interaction challenger; choosing a specific hosted embedding API solely from current marketing is not supported by this evidence. [ColPali](https://arxiv.org/html/2407.01449v4), [MMDocIR](https://aclanthology.org/2025.emnlp-main.1576.pdf), [ViDoRe V3](https://arxiv.org/html/2601.08620v1).

### Cited Findings

| Original study and status | Dataset/setup and verified result | Comparison limits and transfer |
| --- | --- | --- |
| **ColPali**, 2024 arXiv, inspected v4, Table 2 | On ViDoRe's ten page-retrieval tasks, ColPali's average nDCG@5 is **81.3**, versus **67.0** for Unstructured + Claude-3 Sonnet captions + BGE-M3, and **66.1** for Unstructured + OCR + BGE-M3. ColPali uses PaliGemma-3B with token/patch late interaction. The benchmark includes ArxivQA, tables, infographics and practical domains. | Supports visual evidence retention, not using CLIP-like generic image similarity as the default. Changes model, representation and training, so it is not an isolated visual-input ablation. Some practical queries were Claude-generated then human-filtered. No CI/p-value verified for these table differences. [Paper §3–5, Table 2](https://arxiv.org/html/2407.01449v4). |
| **MMDocIR**, EMNLP 2025, Table 5 | For page retrieval over **313 long documents**, macro Recall@5 is **80.8** for ColPali, **72.3** for ColBERT over VLM-text and **68.4** for BGE over VLM-text; academic-paper domain values are **89.0**, **82.3**, **76.8** respectively. It supplies page and layout/bounding-box relevance labels. | Scientific-paper subset is particularly relevant, but not food science. Different encoders/training prevent assigning the whole gain to visual modality. Abstract says 1,685 expert questions whereas Figure 1 says 1,658 queries; verify release version before citing a single query count. No significance test verified. [Paper Table 5, §3/5](https://aclanthology.org/2025.emnlp-main.1576.pdf). |
| **ViDoRe V3**, January 2026 preprint, Tables 1–3 | Table 2: Jina-v4 textual + zerank-2 improves macro **NDCG@10 50.4→63.6 (+13.2 points)**; Jina-v4 visual + jina-reranker-m0 gives **57.6→57.8 (+0.2)**, worsening four domains. Table 1: ColEmbed-3B-v2 **59.8**, Jina-v4 visual **57.6**, Qwen3-8B text **51.0**, legacy ColPali **43.1**. Table 3 with Gemini 3 Pro: text pipeline **64.9** overall versus hybrid text+visual **65.7**; hard subset **52.1→54.7**. | Reranking gain is a matched retriever comparison; text-vs-visual rerankers differ, so not a clean modality-only test. Visual leaders do not automatically win after text reranking, and retrieval improvements translate into smaller end-to-end gains. Authors include Illuin and NVIDIA, associated with evaluated visual models: useful comparative research, not independent vendor-neutral certification. No paired CI/p-value verified. [Paper Tables 1–3](https://arxiv.org/html/2601.08620v1). |
| **M3DocRAG**, 2024 preprint; related M3DocVQA workshop paper 2025 | Open-domain benchmark has **2,441 questions**, **3,368 PDFs**, **41,005 pages**. Original Table 1: top-4 ColPali + Qwen2-VL-7B yields **36.5 answer F1** versus top-4 ColBERTv2 + Llama3.1-8B **23.7**. Cleaner Table 6 fixes Qwen2-VL-7B/top-4: ColPali-v1 **36.5** versus ColQwen-v0.1 **32.1** on M3DocVQA. | Main contrast changes retriever and reader, so cannot attribute 12.8 points purely to retrieval. Fixed-reader comparison shows family/newer-name assumptions can fail. Wikipedia-derived evidence differs from scientific experiments. [Original Tables 1/6](https://arxiv.org/html/2411.04952), [2025 dataset paper](https://openaccess.thecvf.com/content/ICCV2025W/Findings/papers/Cho_M3DocVQA_Multi-modal_Multi-page_Multi-document_Understanding_ICCVW_2025_paper.pdf). |
| **MMDocRAG**, NeurIPS 2025 Datasets and Benchmarks | **4,055 expert-annotated questions** with cross-modal evidence chains; 60 generators and 14 retrieval systems evaluated. Table 4 fixes 20 context quotes: GPT-4.1 quote-selection F1 is **70.2 multimodal vs 68.3 text**, answer-quality average **4.14 vs 4.07**; Qwen2.5-VL-7B vs Qwen2.5-7B is **16.6 vs 45.8 selection F1**, respectively, but changes reader. | Strong readers may benefit modestly from original visuals while some small readers do better with visual descriptions. Answer quality includes model-judged dimensions, not all exact scientific truth. Quote selection and answer quality are distinct. Paper explicitly excludes multi-vector retrievers in retrieval experiments for vector-store compatibility, limiting generalization to ColPali-style systems. No significance test verified. [Tables 3–4, §4.7](https://proceedings.neurips.cc/paper_files/paper/2025/file/1a93178950e92fd2e7b7448f7d68fd7d-Paper-Datasets_and_Benchmarks_Track.pdf). |

### Inferences

- **Adopt as an architectural default:** retain native PDF pages/figure crops, captions, table/cell structure and original source IDs; retrieval quality cannot recover information destroyed during parsing. Cross-benchmark direction supports this more strongly than any exact model winner. [ColPali](https://arxiv.org/html/2407.01449v4), [MMDocIR](https://aclanthology.org/2025.emnlp-main.1576.pdf).
- **Narrow the local comparison:** text hybrid with one strong text reranker versus that pipeline plus one visual branch. A current ColEmbed/Jina visual challenger has stronger current public benchmark standing than assuming legacy ColPali is best. Family-level visual retrieval evidence does not prove a hosted Voyage model superior. [ViDoRe V3](https://arxiv.org/html/2601.08620v1).
- **Keep generation controlled:** actual shortlisted images should reach a vision-capable reasoner; embeddings themselves are not human-readable evidence. Compare fixed reader/context policy where possible. [M3DocRAG](https://arxiv.org/html/2411.04952).

### Gaps

- No independent, food-science-specific comparison of Voyage multimodal-3.5 versus the leading open visual retrievers was verified in the inspected studies. Hosted API availability is not a scientific benchmark result.
- Main table improvements are large/meaningful observed differences; absence of a verified statistical test means not labeling them “statistically significant.” Neither temporal freshness nor aggregate score establishes performance on MeatCODE's chemical labels, analytical plots and matrices.

## What does numerical and chart reasoning evidence justify?

### Takeaway

Structured evidence selection and executable numerical tools are supported design choices. The evidence does not justify trusting a vision-language answer merely because it cites a correct figure; chart reading and arithmetic require separate checks. [TAT-QA](https://aclanthology.org/2021.acl-long.254.pdf), [CharXiv](https://papers.nips.cc/paper/2024/file/cdf6f8e9fd9aeaf79b6024caec24f15b-Paper-Datasets_and_Benchmarks_Track.pdf), [CharTool](https://arxiv.org/html/2604.02794v1).

### Cited Findings

| Original study and status | Verified result | Appropriate conclusion |
| --- | --- | --- |
| **TAT-QA**, ACL 2021 | 16,552 questions over 2,757 hybrid table/text contexts. TAGOP extracts source cells/spans and applies symbolic operators. Test **EM/F1 50.1/58.0**, versus strongest prior baseline **37.0/46.9**; human **90.8 F1**. §4.2 explicitly evaluates sign and scale and zeroes numeric F1 when scaled values disagree. | Hybrid table/text selection and symbolic calculation outperform the tested contemporary baselines. Old financial QA, not current API model ranking; method changes multiple components. Transfer sign/scale-sensitive grading, cell provenance and deterministic operations. No significance test verified for the quoted comparison. [§4.2–4.3, Table 3](https://aclanthology.org/2021.acl-long.254.pdf). |
| **CharXiv**, NeurIPS 2024 Datasets and Benchmarks | 2,323 scientific charts; 2,323 reasoning and 9,292 descriptive questions. Original GPT-4o reasoning accuracy **47.1%**, InternVL-Chat-v1.5 **29.2%**, human **80.5%**; descriptive accuracy GPT-4o **84.5%**, human **92.1%**. | Strong separation between recognizing chart details and reasoning over them. These are historical model scores, not a current production frontier. Tests reading/answering with chart supplied rather than corpus retrieval. No inferential test verified here. [Paper Table 1](https://papers.nips.cc/paper/2024/file/cdf6f8e9fd9aeaf79b6024caec24f15b-Paper-Datasets_and_Benchmarks_Track.pdf), [official benchmark](https://charxiv.github.io/). |
| **CharTool**, April 2026 preprint, Table 3 | Qwen2.5-VL-3B CharXiv reasoning: base **33.50**, CoT prompt **32.40**, text-only RL **36.00**, CharTool **41.40**. ChartQAPro overall: **30.28**, **30.64**, **30.69**, **42.54**. Tools are image cropping and code computation; approach includes supervised tuning and RL. | Evidence for tool-trained visual/numerical reasoning over prompt-only reasoning. It does **not** show that simply attaching Python to an unchanged API model causes the full gain; training and data change. No significance test verified. [Methods §2.2, Table 3](https://arxiv.org/html/2604.02794v1). |

### Inferences

- Reuse native chart datasets already in MeatCODE, retrieve numeric rows with exact unit/matrix/method filters, and calculate through reviewed SQL/Python tools. This is a justified engineering inference from structured/symbolic QA and tool-reasoning results, not a published benchmark victory for a particular SQL engine. [TAT-QA](https://aclanthology.org/2021.acl-long.254.pdf), [CharTool](https://arxiv.org/html/2604.02794v1).
- Evaluate extraction errors independently: wrong row, axis direction, log scale, unit prefix and error-bar meaning should fail even if the generated explanation sounds plausible. [CharXiv](https://papers.nips.cc/paper/2024/file/cdf6f8e9fd9aeaf79b6024caec24f15b-Paper-Datasets_and_Benchmarks_Track.pdf).

### Gaps

- These studies do not establish the best API model for chromatograms, concentration/OAV reasoning or sensory error bars. Relevant scientific figures in MeatCODE need a small check.
- Direct independent benchmark evidence favoring Docling over GROBID specifically for MeatCODE scientific tables was not established in this review; preserve it as a parser candidate, not a literature-proven winner.

## What can be reused for sensory science, and what local checking remains?

### Takeaway

Published food research validates keeping chemical measurements, trained-panel intensities and consumer liking as separate modeled outputs. It does not select a sensory-profile retrieval metric for MeatCODE or validate an LLM to infer measured intensities from odor labels. [Schreurs et al. 2024](https://www.nature.com/articles/s41467-024-46346-0).

### Cited Findings

- **Schreurs et al., Nature Communications 2024**, “Predicting and improving complex beer flavor through machine learning”: **250 Belgian beers**, **226 measured chemical properties**, trained-panel sensory descriptions, and over **180,000 consumer reviews**, comparing ten ML models. Table 1 reports multi-output held-out R² for gradient boosting **0.21 trained panel vs 0.69 RateBeer**; random forest **0.22 vs 0.62**. Different endpoints clearly differ in predictability; the method is chemical-to-sensory/liking regression, not retrieval or RAG. Original full-text access was blocked during follow-up, but the publisher-indexed Table 1 values and source-data availability were verified; no precise significance claim or split details are asserted here. [Primary paper](https://www.nature.com/articles/s41467-024-46346-0), [publisher PDF/table index](https://www.nature.com/articles/s41467-024-46346-0.pdf), [primary record](https://pubmed.ncbi.nlm.nih.gov/38531860/).

### Inferences

- Use profile schema/metadata and numerical distances initially, with comparable panel scales and missingness preserved. The choice between weighted Euclidean, correlation or learned similarity is a MeatCODE-specific question; the beer study cannot decide it. [Schreurs et al.](https://www.nature.com/articles/s41467-024-46346-0).
- A model that predicts consumer liking well may still predict trained descriptive intensities poorly; do not use one endpoint's benchmark to justify another. [Schreurs et al. Table 1](https://www.nature.com/articles/s41467-024-46346-0.pdf).

### Gaps

- Search scope included sensory-profile similarity/retrieval, food-panel data and machine-learning aroma prediction. No independently verified benchmark directly comparing RAG/reranking/API reasoners on calibrated food sensory-profile retrieval closely matching MeatCODE was found. This is a scoped gap, not a statement that none exists.
- E-nose product classification, molecular odor prediction and consumer liking prediction are adjacent tasks, not interchangeable validation for panel-profile similarity or scientific evidence QA.

### Cited Findings: reusable artifacts and licenses

| Artifact | Reuse value | Verified license/access distinction |
| --- | --- | --- |
| [ViDoRe benchmark toolkit](https://github.com/illuin-tech/vidore-benchmark) | Ready retrieval evaluation; inspect scientific/pharmaceutical subsets rather than recreating full annotation pipeline | Toolkit MIT; component dataset/image licenses still apply. [License](https://github.com/illuin-tech/vidore-benchmark/blob/main/LICENSE). |
| [ViDoRe V3 computer-science dataset](https://huggingface.co/datasets/vidore/vidore_v3_computer_science) | Official page images, Markdown and query/relevance structures; public domains can test adapters | Dataset card says CC BY 4.0; preserve attributions and inspect each chosen domain's card. |
| [MMDocIR code/data links](https://github.com/MMDocRAG/MMDocIR) | Page/layout labels and retriever evaluation | Exact redistribution/commercial dataset license not verified; do not infer it from paper availability. |
| [MMDocRAG repository](https://github.com/MMDocRAG/MMDocRAG) | Reusable multimodal quote-selection/generation evaluation | Repository explicitly says data/code intended and licensed for research use only. |
| [CharXiv data/code](https://github.com/princeton-nlp/CharXiv) | Existing scientific chart questions and evaluation scripts | Original question/answer contributions CC BY-SA 4.0; code Apache 2.0; chart copyrights belong to original authors. |
| [TAT-QA](https://nextplusplus.github.io/TAT-QA/) | Hybrid table/text reasoning and scale-sensitive grading | Original paper states public **non-commercial use**; evaluate terms for intended reuse. [Paper](https://aclanthology.org/2021.acl-long.254.pdf). |
| [Beer study source data](https://www.nature.com/articles/s41467-024-46346-0) | Numerical sensory/chemical fixture for testing an observation schema and arithmetic | Source and supplementary data linked by paper; article CC BY 4.0, subject to third-party credit exceptions. Confirm individual source-data notices. |

### Inferences: decisions that reduce MeatCODE testing

1. **Adopt now as design requirements:** original visuals + structured tables + exact source locations, strong text reranking, and source-aware executable numeric tools. Published benchmarks justify skipping an exploratory debate about whether everything should be plain text. [ColPali](https://arxiv.org/html/2407.01449v4), [TAT-QA](https://aclanthology.org/2021.acl-long.254.pdf).
2. **Shortlist two pipelines:** a strong textual retriever/reranker and that pipeline augmented by one visual retriever. Use ViDoRe V3's tested Jina/zerank/ColEmbed family as a literature-backed reference; choose a hosted alternative for practical constraints only with its own small check. [ViDoRe V3](https://arxiv.org/html/2601.08620v1).
3. **Defer:** custom visual-model training, large architecture sweeps and assumptions that a visual reranker must improve visual search. [ViDoRe V3 Table 2](https://arxiv.org/html/2601.08620v1).
4. **Minimum local sentinel set:** 2 caption-retrievable and 2 figure-only questions; 2 table questions with unit/scale traps; 2 mixed-page questions requiring exact supporting locations; 2 comparable sensory profiles and 2 deliberately incompatible/missing-scale profiles. This proposed 12-case check detects integration/domain failures; it cannot establish broad accuracy or significance. Preserve unanswerable cases and expert escalation. This is an engineering recommendation based on the reviewed failure types, not a published sample-size result.

### Gaps

The small sentinel set replaces a broad first-stage exploration, not a later held-out check before making reliable scientific performance claims. Do not copy historical leaderboard scores into a promise for current API models, MeatCODE's corpus or production latency. No services were integrated and no paid evaluations were run in this research.
