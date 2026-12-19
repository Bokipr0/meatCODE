# Scientific text retrieval, reranking and reasoning benchmarks

Review cutoff: 2026-11-03. Primary papers and original benchmark repositories were prioritized. Search covered BEIR/scientific subsets, BRIGHT, MIRAGE/MedRAG, LitQA2/PaperQA2, OpenScholar/ScholarQABench, MedCPT, BGE-M3 and current reranker evidence. No paid calls, code changes or production writes were made. This is a targeted literature review, not an exhaustive systematic review with a preregistered search protocol.

## Which published benchmarks justify retrieval and reranking defaults?

### Takeaway

Published work strongly supports a source-grounded, modular retrieval-and-generation architecture, retaining a lexical baseline and evaluating reranking. It does not support the blanket claim that dense search, hybrid fusion or every reranker improves every scientific task. The strongest transferable result is to distinguish evidence coverage, evidence selection and generation, then keep only a few plausible configurations for local validation.

### Cited Findings

The following table records matched comparisons; values across different rows must not be treated as a shared leaderboard. “Not verified” means the paper was not checked for the specified inferential detail, not that it necessarily lacks one.

| Study / status / task | Verified setup and result | Strength and transfer limit | Primary source / location |
| --- | --- | --- | --- |
| **BEIR, NeurIPS Datasets & Benchmarks 2021**; heterogeneous zero-shot retrieval, including biomedical/scientific subsets | BM25 vs BM25 top-100 reranked by a six-layer MiniLM cross-encoder: nDCG@10 TREC-COVID **0.656→0.757**, BioASQ **0.465→0.523**, NFCorpus **0.325→0.350**, SciFact **0.665→0.688**, SCIDOCS **0.158→0.166**. CE beats BM25 on 16/18 datasets but loses on ArguAna/Touché. | Strong reason to retain lexical retrieval and a reranking challenger. Old models; relevance ranking rather than numerical or answer correctness. No confidence intervals/pairwise significance established in the inspected table. | [Paper, Table 2 and §4–5](https://arxiv.org/html/2104.08663) |
| **BRIGHT, ICLR 2025**, 1,384 reasoning-intensive queries including biology; inspected arXiv v4 | Table 3: BM25 **14.3** nDCG@10; same candidates reranked with MiniLM top-10 **13.1**, top-100 **8.3**; GPT-4 top-10 **17.4**, top-100 **17.0**. GPT-4 is `gpt-4-0125-preview`; MiniLM is MS-MARCO trained. | Direct evidence that a conventional reranker can worsen reasoning-intensive retrieval. These are relevance scores, not answer accuracy. Statistical intervals not established for this table. Includes limited biology, not curated flavor science. | [Paper, §5.1/Table 3, Appendix/Table 7](https://arxiv.org/html/2407.12883) |
| **MIRAGE / MedRAG, Findings ACL 2024**, 7,663 medical questions | Same GPT-3.5-16k-0613, MedCorp corpus and 32 snippets: mean QA accuracy BM25 **70.05%**, MedCPT **70.06%**, RRF-2 **70.61%**, RRF-4 **71.57%**. RRF-2 combines BM25+MedCPT; RRF-4 adds Contriever+SPECTER. GPT-3.5 no-retrieval CoT **60.69%**, MedRAG **71.57%**. | Supports fusion as a candidate, with much smaller incremental gain than adding useful evidence. More retrievers are not always better: on Wikipedia RRF-2 **60.14%** vs RRF-4 **59.14%**. Task/corpus compatibility matters. Per-task ± values appear; their exact interpretation and aggregate paired significance were not verified. | [Paper, Tables 6–7, §5.2](https://arxiv.org/html/2402.13178); [peer-reviewed record](https://aclanthology.org/2024.findings-acl.372/) |
| **M3-Embedding / BGE-M3, Findings ACL 2024**; author evaluation, multilingual and long-document retrieval | NarrativeQA Table 4: nDCG@10 dense **48.7**, learned sparse **57.5**, dense+sparse **60.1**, all three modes **61.7**. “All” adds multi-vector late interaction. This is not BM25+cosine RRF: the authors combine the model's own modes with stated weights/candidate depths. | Supports BGE-M3 as an accessible multi-mode candidate, particularly long documents. Does not prove it or BGE-reranker-v2-m3 is best on chemistry. Author evaluation; paired significance not established for this table. | [Paper, §4.3/Table 4](https://arxiv.org/html/2402.03216); [ACL record](https://aclanthology.org/2024.findings-acl.137/) |
| **MedCPT, Bioinformatics 2023**; domain-specific retriever and cross-encoder | Query/article encoders and cross-encoder trained on PubMed search-log interactions; paper reports strong zero-shot biomedical BEIR and article-similarity results. Model training is relevant to query-to-article matching, unlike simply averaging a generic biomedical language model. | Worth considering for biomedical-style MeatCODE literature. Food chemistry/full-text fragments are a domain/task shift; do not assume PubMed gains transfer. Exact result cells and paired significance were not reliably recovered in this review, so no unverified numeric claim is made. | [Published article](https://academic.oup.com/bioinformatics/article/39/11/btad651/7335842); [original preprint full text](https://pmc.ncbi.nlm.nih.gov/articles/PMC12478430/); [NCBI code](https://github.com/ncbi/MedCPT) |
| **Clinical context variables…, JMIR Medical Informatics, 7 May 2026**; known-item clinical retrieval | Across 288 balanced embedding conditions: model main effect η² **0.408**, corpus **0.246**, query format **0.192**; model×corpus **P<.001**. Bootstrap 95% CIs used for MRR@10. | Independent current evidence that rankings vary with corpus/query. Queries are extracted from target documents, giving strong lexical overlap; authors explicitly distinguish this from independent production queries. Three 500-document corpora, including synthetic notes. Data-availability text still references a blinded repository, limiting verified reproducibility. | [Paper, Methods/Table 3/limitations](https://medinform.jmir.org/2026/1/e94241) |

### Inferences

- For MeatCODE, retain **BM25/FTS + one dense retriever**, and compare that hybrid with/without one reranker. This narrows the search substantially; the literature cannot choose the exact winner because the benchmark tasks differ. Grounded in [BEIR](https://arxiv.org/html/2104.08663), [MIRAGE](https://arxiv.org/html/2402.13178) and [BRIGHT](https://arxiv.org/html/2407.12883).
- Preserve a **reranker bypass**, particularly for exact numeric constraints and difficult mechanistic queries; a reranker is not an automatic quality guarantee. This is an engineering inference from [BRIGHT Table 3](https://arxiv.org/html/2407.12883).
- Choose one embedding challenger rather than exhaustively comparing a dozen: BGE-M3 is the existing practical baseline; MedCPT is a domain-specific challenger when PubMed-style content dominates. That shortlist is an inference, not a food-science benchmark result. [M3 paper](https://arxiv.org/html/2402.03216), [MedCPT](https://academic.oup.com/bioinformatics/article/39/11/btad651/7335842).

### Gaps

- No inspected independent study establishes that **BGE-M3 + BGE-reranker-v2-m3** is the best full pipeline for curated flavor chemistry, sensory panels or MeatCODE's chunk representations.
- Neither high nDCG nor medical multiple-choice accuracy validates exact table cells, unit conversions, sensory comparability or scientific causal paths; adjacent researchers cover those evidence types.
- The primary BEIR/BRIGHT/MIRAGE tables are not effect-size confidence guarantees for MeatCODE. Their older exact model versions should guide architectural choices, not current API-model selection.

## What evidence exists for scientific synthesis, reasoning models and current hosted tools?

### Takeaway

The closest end-to-end precedents are OpenScholar and PaperQA2: retrieval, careful evidence selection, iterative search, citation checks and optional specialized training can improve scientific outputs. They support an existing API model behind a research pipeline, but do not identify a universally best current API model for MeatCODE.

### Cited Findings

- **OpenScholar** has a peer-reviewed *Nature* publication, 650, 857–863, **4 February 2026**. Its scientific data store, retrieval/reranking and self-feedback design are the closest precedent. The publisher page and PDF could not be directly opened; search-indexed primary text exposes revised 2026 ablation values, but those exact values are **not recommended for the final quantitative evidence table without full-text verification**. — [Publisher record](https://www.nature.com/articles/s41586-025-10072-4).
- The **accessible 2024 OpenScholar author manuscript** can support explicitly historical evidence: §5/Table 4 compares 108 expert questions with GPT-4o, OpenScholar-GPT-4o and OpenScholar-8B. OS-GPT4o wins against expert-written answers **70.0%** of comparisons versus **31.9%** for GPT4o without retrieval. This is preference/coverage evidence, not a same-corpus single-component causal comparison; no paired significance is established here. The manuscript's scientific synthesis architecture and reviewer rubric can be reused, but do not label its exact numbers as a newly verified 2026 result. — [Accessible manuscript, §4–5/Table 4](https://arxiv.org/html/2411.14199).
- **PaperQA2 / LitQA2**, inspected **2024 arXiv preprint v2**, 248 biology-oriented full-text questions, provides actual ablation statistics: removing the agent reduces accuracy (**p=.015**); adding capable relevance/contextual summarization (RCS) improves accuracy (**p<.001**), but GPT-3.5-Turbo and Llama-3-70B used in RCS worsen it relative to no RCS. Fixed coordinator `gpt-4-turbo-2024-04-09`; three full runs per configuration. GPT-4-Turbo RCS outperforms alternatives (**p=.003**); Claude-3-Opus precision lead over Gemini-1.5-Pro/GPT-4-Turbo is **not significant**. Citation traversal improves DOI recall (**p=.022**), but its accuracy gain is **not significant at .05** (**p=.069**). These are original authors' tests, not independent replications. — [Paper, §3 and §8.2/Table 2](https://arxiv.org/html/2409.13740).
- **Voyage rerank-3**, released **30 September 2026**, is a current hosted candidate backed here by an **author/vendor benchmark**, not peer-reviewed independent flavor evidence. Voyage evaluates 95 datasets over four matched top-100 candidate retrievers, metric nDCG@10; reports **+2.72%** over Cohere v4.0 Pro and **+3.02%** over Qwen3-Reranker-8B. These percentages are retained as reported, not reinterpreted as percentage points. The suite includes medical data but is heavily heterogeneous. No intervals/p-values established in the inspected release. — [Official release, evaluation methods/results](https://blog.voyageai.com/2026/09/30/rerank-3/). Third-party summaries were not accepted as independent verification.

### Inferences

- Borrow OpenScholar/PaperQA2's **bounded retrieval → relevance selection → cited generation → verification**, with iterative search reserved for evidence gaps. It is a better evidence-based starting point than unlimited multi-agent orchestration. [OpenScholar](https://www.nature.com/articles/s41586-025-10072-4), [PaperQA2](https://arxiv.org/html/2409.13740).
- Reduce the API-model experiment to **two accessible models on identical frozen packets**. Published studies demonstrate pipeline value but their historical model rankings do not select between today's exact provider versions. This is a transferability conclusion from [MIRAGE](https://aclanthology.org/2024.findings-acl.372/), [OpenScholar](https://www.nature.com/articles/s41586-025-10072-4) and [PaperQA2](https://arxiv.org/html/2409.13740).
- A hosted reranker such as Voyage can be a practical single challenger to the local baseline; literature does not justify extensive brand shopping or immediate replacement of MeatCODE's stack. This recommendation uses the architectural evidence above plus the [current vendor release](https://blog.voyageai.com/2026/09/30/rerank-3/), and is explicitly not an independent superiority claim.

### Gaps

- No matched, independently replicated food-science study was verified here comparing the exact current GPT/Claude/Gemini API models with the exact current Voyage/Cohere/BGE versions over the same curated corpus.
- OpenScholar author data/model/pipeline gains are relevant but not proof that retraining is required; its 8B and GPT-4o variants allow different implementations of the same scientific-retrieval pattern.
- PaperQA2's quoted significance does not establish graph-wide causal reasoning or sensory-profile accuracy. Its “superhuman” title should not be generalized beyond the tested tasks.

## Which public assets can replace local benchmark development, and what small checks remain?

### Takeaway

Reuse public question sets, relevance judgments, scoring scripts and expert-review rubrics to validate the machinery. Use a small MeatCODE compatibility set for schema, units, source provenance and user relevance. Public benchmarks replace broad algorithm exploration; they cannot certify extraction correctness or task fit on unseen local data.

### Cited Findings

| Reusable asset | What to reuse | Verified reuse/availability limits |
| --- | --- | --- |
| [BEIR code/data registry](https://github.com/beir-cellar/beir) | Retrieval metrics, dataset loading and lexical/dense/reranking examples; SciFact/NFCorpus/TREC-COVID/SCIDOCS relevance judgments | Framework code Apache-2.0. Dataset licenses differ; do not infer data rights from code. Original [paper Appendix E](https://arxiv.org/html/2104.08663) lists SciFact CC-BY-NC 2.0, SCIDOCS GPLv3, TREC-COVID dataset agreement; inspect current source terms before commercial reuse. |
| [BRIGHT code and dataset pointers](https://github.com/xlang-ai/BRIGHT) | Biology/reasoning-intensive questions, retrieval/reranking/reasoning scripts | Repository explicitly lists CC-BY-4.0; content source obligations still need inspection for redistribution. Good stress suite, not a food-science surrogate. |
| [MIRAGE](https://github.com/gzxiong/MIRAGE) / [MedRAG](https://github.com/Teddy-XiongGZ/MedRAG) | Medical question sets, systematic corpus/retriever/LLM harness, released predictions | Repository includes a LICENSE and underlying data from several sources. Exact license text was not verified; underlying corpus licensing is separate. Avoid rebuilding MedCorp solely for a small MeatCODE pilot. |
| [ScholarQABench](https://github.com/AkariAsai/ScholarQABench) | Long-form scientific question patterns, rubrics and evaluation scripts | Repository MIT license verified. Underlying papers/corpora and model weights have separate terms. Reuse review design even when corpus ingestion is unnecessary. |
| [NCBI MedCPT](https://github.com/ncbi/MedCPT) | Existing query/article encoders and reranker implementation | Official NCBI implementation and published-paper link verified. Exact weight/code licenses not checked in this pass. |

### Inferences

Recommended reduced testing plan, explicitly a decision proposal rather than a scientifically determined sample-size requirement:

1. **Adopt the published architecture pattern now:** source locators and versioning, lexical+dense candidate retrieval, modular reranking, cited output and verification. This is a design commitment, not a production rollout.
2. **Skip training a new embedding or reasoning foundation model at this stage.** Published scientific pipelines already supply credible candidate components and trainable examples; the evidence does not require from-scratch work.
3. **Reuse a small public suite to catch implementation errors:** selected SciFact/BRIGHT-biology cases and ScholarQABench review rubrics. Keep public-suite scores separate from MeatCODE evaluation.
4. **Check only two or three retrieval variants locally:** lexical+dense baseline; same candidates with local reranker; optionally one hosted reranker. Candidate recall, gold passages and final context budgets must be logged. Existing BM25 remains a diagnostic control, not a whole extra research program.
5. **Compare two API reasoners on the same saved packets**, focusing on values/units/matrix fidelity, citation support, abstention and task usefulness. Use historical paper results to justify the method, not pick today's winner.
6. **Use roughly 12–20 independently sourced MeatCODE compatibility questions as a small initial screen**, including actual tables, numeric conditions and a few unanswerable cases. This reduces effort but does not establish statistical superiority or certify rare errors. Expand only on close/uncertain results or before broad production claims.
7. Route unresolved model differences to expert review; use Lior/Daniel/Yochai for operating the harness and source-support/usability checks. Distinguish a model faithfully repeating a paper from proving that paper's conclusion scientifically valid.

This plan follows the recurring corpus/task-dependence in [BEIR](https://arxiv.org/html/2104.08663), [BRIGHT](https://arxiv.org/html/2407.12883), [MIRAGE](https://aclanthology.org/2024.findings-acl.372/) and [the 2026 clinical-context study](https://medinform.jmir.org/2026/1/e94241), plus the scientific synthesis architecture in [OpenScholar](https://www.nature.com/articles/s41586-025-10072-4).

### Gaps

- No claim is made that 12–20 questions gives a precise failure rate, statistically significant ranking or measured production readiness. It is a compatibility screen whose size and required expansion depend on observed failures.
- No true food/sensory corpus benchmark or evidence-graph benchmark was validated in this subtask. Adjacent research must determine whether specialized public data exist.
- Newer medical expert-evaluation preprint `arXiv:2511.06738` was located but not studied beyond its structure before the review stop condition. Its numerical results should not be cited from these notes.
- Final current-model selection, actual corpus parsing, extraction fidelity, licensing and production performance remain unmeasured. Do not present any of the candidate tools as an already verified MeatCODE winner.
