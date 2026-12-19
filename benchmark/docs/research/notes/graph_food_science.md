# Graph retrieval and food science benchmarks

## Which graph strategies have matched benchmark support?

### Takeaway

Graph augmentation is task-dependent. The strongest matched evidence here favors passage-preserving
graph retrieval for multi-hop QA; it does not justify replacing dense/hybrid retrieval with graph
summaries for every request. Global corpus summaries have a different evidence base from precise QA.

### Cited Findings

All comparisons below are **within-study**, and all reviewed versions predate 2026-11-03.

| ID / source and status | Verified setup and quantitative evidence | Interpretation and limits |
| --- | --- | --- |
| G1. **HippoRAG 2**, *From RAG to Memory*, ICML 2025; reviewed arXiv v2, 2025-06-19. [Original](https://arxiv.org/html/2502.14802v2), Tables 2–4, 12; Appendix G. | Same Llama-3.3-70B reader/extractor and NV-Embed-v2 retriever for structure baselines. Seven QA datasets: average token-F1 **59.8 vs 57.0** dense; 2Wiki **71.0 vs 61.5**. Bootstrap p<.05 versus dense is marked for NQ, MuSiQue, 2Wiki, LV-Eval, **not every dataset/average**. MuSiQue recall@5 **74.7 vs 69.7**. Removing passage nodes reduces multi-hop mean recall@5 **87.1→81.0**. MuSiQue indexing: **9.2M input/3.0M output tokens**, versus LightRAG68.5M/18.3M and GraphRAG115.5M/36.1M. | GraphRAG49.6 and LightRAG6.6 average-F1 in this reproduction are strong counterevidence to universal graph superiority. Baselines use **local mode**, short-phrase QA/rephrasing; these numbers do not invalidate global summarization or every implementation. Wikipedia/narrative tasks, not chemical conditions. Query time reported1.2s versus dense0.3s in its hardware/setup, not MeatCODE latency. |
| G2. **KG²RAG**, NAACL 2025. [Paper](https://aclanthology.org/2025.naacl-long.449.pdf), Tables1–4, §3.1–3.3. | LLaMA3-8B constructs graphs/answers; mxbai-embed-large and bge-reranker-large; k10. Hotpot-Full answer-F1 **.631**, semantic+rerank **.587**, hybrid **.551**, LightRAG **.261**, GraphRAG **.169**. Retrieval-F1 **.310 vs .306** semantic+rerank; these are distinct outcomes. Shuffle-Hotpot distractor ablation: complete answer-F1 **.545**, no expansion **.474**, no organization **.538**; chunks8.09,3.82,24.56 respectively. Each extracted triple links to a source chunk. | Supports expansion plus selective evidence organization. More context and pipeline work are not perfectly isolated by a constant token budget. Entity-shuffled variants reduce prior-knowledge dependence. No formal significance test/CI located; the paper's word “significant” should not be converted to a statistical claim. Benchmark is HotpotQA/Wikipedia, not food science. |
| G3. **Microsoft GraphRAG**, *From Local to Global*, arXiv v2 2025-02-19. [Paper](https://arxiv.org/html/2404.16130v2), §4–5, AppendixG. | Two corpora: podcasts approximately1M tokens and news1.7M. GPT-4-turbo; 8k query-time contexts. Global root-community summaries versus vector retrieval: **72% comprehensiveness and62% diversity win rates**. Claim-count analysis: global modes exceed vector on both corpora, p<.05; Wilcoxon with Holm–Bonferroni correction. No significant differences between global search and source-text summarization for these claim-based measures. | Evidence supports corpus-level sensemaking; it is **not** answer accuracy, chemistry fidelity or numerical correctness. LLM-generated questions/judgments and claim extraction introduce evaluation dependencies. A simpler source-summary alternative also works. Reviewed as preprint; no peer-reviewed venue established in this search. |
| G4. **LightRAG**, Findings EMNLP2025, publicationNov4–9 2025; original preprint2024. [Paper](https://aclanthology.org/2025.findings-emnlp.568.pdf), Tables1,5–7; Appendix9.1–9.2. | GPT-4o-mini is generator and pairwise evaluator, chunk size1200. Four UltraDomain corpora600k–5M tokens. Agriculture overall preference **67.6% vs32.4% NaiveRAG**; legal84.8% vs15.2%. Against GraphRAG, overall Agriculture54.8%, CS52.0%, legal52.8%, **Mix49.6%**. Query time11.2s vs23.6s GraphRAG in its experiment. | These are LLM-judge **preference win rates**, not grounded answer accuracy or retrieval recall. “Consistently superior” is too broad given the Mix result. No formal significance test/CI verified. Its favorable study and G1/G2's unfavorable reproductions test different questions, outputs and configurations. |

### Inferences

- For MeatCODE's specific questions, keep original passages and observations as answer evidence and use
  graphs to find them. G1/G2 support a graph-as-retrieval/reranking design more directly than generating
  answers solely from merged entity descriptions.
- A minimal graph challenger can reuse canonical IDs and source-linked claims, expand selectively,
  then rerank supporting passages. The literature cannot establish that MeatCODE's present graph
  extraction is accurate or that one-hop SQL traversal will match HippoRAG2's PageRank system.
- Global summaries are a separate feature for “what themes or gaps occur across the corpus?” Do not
  select a global GraphRAG engine from its win rates for an exact concentration question.
- Published results let the team omit a wide graph-framework tournament. Compare the strongest simple
  hybrid baseline with **one** passage-preserving graph challenger on a small multi-hop sanity set.

### Gaps

- None of G1–G4 measures meat/pea-protein aroma experiments, sensory-panel intensity, matrix-specific
  threshold validity, figure interpretation or source-cell numerical correctness.
- Exact context-token parity and equal total compute are not guaranteed by matching reader/retriever.
- G1's token-based F1 can penalize prose; baseline rephrasing helps but does not erase task mismatch.
- No published result establishes current API-provider model superiority on MeatCODE's frozen corpus.

## What has already been done in food and flavor science?

### Takeaway

There is directly related prior work: FoodPuzzle tests LLM flavor-science agents, FlavorGraph learns
food–chemical representations, and food KBQA research tests explicit numerical/negative constraints.
Their tasks are narrower than MeatCODE's evidence-grounded multimodal reasoning.

### Cited Findings

| ID / source and status | Verified experiment/resource | Applicability and limits |
| --- | --- | --- |
| F1. **FoodPuzzle: Developing Large Language Model Agents as Flavor Scientists**, arXiv v3,2024-10-07; peer-reviewed venue not verified. [Full paper](https://arxiv.org/html/2409.12832), §3–5/Table2. | FlavorDB-derived978 foods/1,766 molecules,80/10/10 split. Llama3-8B: food-category accuracy **15.0% zero-shot→31.6% retrieved ICL→35.5% agent**; functional-group completion F1 **.292→.349→.374**. Gemini1.5Pro: ICL→agent **34.6→34.2%**, **.373→.333**. §4.1 demo retrieval: BM25 **23.2%**, SentenceTransformer13.1%, DPR18.0% end-to-end accuracy. | This is unusually close prior art, but “molecular profile” means presence/completion, **not measured sensory intensity**. Completion metric is functional-group-set F1, not exact molecule F1; category semantic equivalence uses GPT3.5. Agent adds sourced evidence and Scientist/Reviewer hypotheses, so improvements are not pure reranking ablations. BM25 comparison inconsistently labels task “MFC”; reader is not unambiguously specified there. No significance test/interval located. Public code/data were promised on acceptance; availability/license were not verified. |
| F2. **FlavorGraph**, Scientific Reports2021, [paper](https://pmc.ncbi.nlm.nih.gov/articles/PMC7806805/), Table2/§Node clustering. | Food–chemical graph uses recipe co-occurrence and chemical properties. On416 shared chemical-hub ingredients in nine food categories, metapath2vec+chemical-learning NMI **.309**, metapath2vec/node2vec **.286**, binary shared-molecule representation **.272**, recipe-text embedding **.079**. Authors report p<.05 and1,000 sampled results. | Statistically tested **clustering** improvement. It is not scientific QA accuracy, measured flavor similarity, process causality or a guarantee that similar vectors imply a good sensory formulation. Useful resource/representation prior art; not a reasoner selection benchmark. Article CC-BY4.0; separately check underlying dataset rights. |
| F3. **pFoodReQ**, WSDM2021, [paper](https://www.cs.rpi.edu/~zaki/PaperDir/WSDM21.pdf), Tables3–4/§4.3. | FoodKG constraint QA:4,621 train,1,540dev,2,269test, including727 out-of-domain cases. Generated templates plus randomly assigned preferences/guidelines. Two-hop candidates. Test MAP/MAR/F1 **62.7/61.8/63.7%** vs personalized MatchNN **45.5/45.1/41.2%** and BAMnet3.1/3.0/3.1%. Explicit negation/numeric modeling contributes. | Food recommendation with ingredient/nutrient constraints, not literature QA. The massive non-personalized comparison is partly due to intentionally omitted constraints; prefer the personalized baseline for inference. No formal significance test verified. Candidate-generation/constraint design can inform MeatCODE quantitative retrieval without copying the learned architecture. |
| F4. **Evaluation of LLMs in retrieving food and nutritional context for RAG systems**, arXiv2603.09704v2,2026-03-11, preprint of IEEE BigData paper; [version](https://arxiv.org/html/2603.09704), [publication metadata](https://arxiv.org/abs/2603.09704), DOI10.1109/BigData66926.2025.11401545. | Over32k Slovenian food records; gemini-embedding-001/Chroma;150 author-constructed Slovene questions,50/difficulty; manually established ground-truth queries/item sets. Gemini2.0Flash, GPT4o, MistralMedium3, ClaudeSonnet4 generate filters. Five runs/model/threshold. Easy≈.999F1; Medium≈.990–1.000; hard aggregate/comparison constraints **.373–.450** across Table1. Claude at middle threshold **.450±.013**. Ranking not evaluated. | Very relevant evidence for **structured filters then semantic retrieval**, and for routing aggregates to a richer query tool. No statistical comparison verified; deviations are reported. Whether question texts were human- or AI-authored is unspecified. Table conflicts with one prose “.445” statement; use table. Only Slovene/one database; answer generation not tested. This does not establish Claude's general superiority. |
| F5. **FoodKG**, ISWC2019 resource paper, [paper](https://www.cs.rpi.edu/~zaki/PaperDir/ISWC19.pdf), [project](https://foodkg.github.io/index.html). | Integrates recipes, ingredients, nutrients, ontologies and provenance; over1M recipes/67M triples described in original paper. Publishes construction scripts and food-QA resources. | Reuse semantic modeling and provenance patterns; the paper is primarily a resource contribution, not a modern RAG/model comparison. Its size is not scientific evidence quality. There is another unrelated “FoodKG” AGROVOC-enrichment paper; do not conflate them. Endpoint availability and commercial data license not verified. |
| F6. **FoodOn**, npj Science of Food2018, [original](https://www.nature.com/articles/s41538-018-0032-6), [PMC copy](https://pmc.ncbi.nlm.nih.gov/articles/PMC6550238/), [ontology repository](https://github.com/FoodOntology/foodon). | Formal food-source, anatomical part, preparation/process and product vocabulary with stable identifiers and ontology links. Resource paper, no answer-model/RAG benchmark. | Strong candidate to map ingredient/matrix/process identities without inventing a second vocabulary. Its “food substance analog” relation makes no claim about substitution quality or ratio. Ontology reuse supports identity discipline, not an accuracy percentage. |

### Inferences

- FoodPuzzle changes the shortlist materially: retain a lexical exact-molecule baseline and retrieved
  examples. Its older dense models do not settle BGE-M3/Voyage performance, but its measured failures
  undermine assumptions that dense retrieval or more agents automatically help flavor tasks.
- Use FoodOn mappings conservatively for matrix/process aliases, and attach experiment-specific claims
  rather than treating food co-occurrence or predicted molecule presence as measured mechanism.
- Numeric filtering is established prior art in the food domain. Its main lesson is to make operators
  and units expressible, not to select Chroma over Postgres: F4 tested no alternative database.
- Neither FoodPuzzle nor FlavorGraph supplies a gold benchmark for perceived sensory intensity,
  interactions at concentration, causal processing outcomes, or mixed evidence in papers/figures.

### Gaps

- No exact benchmark identified in this search for evidence-grounded meat/plant-protein process QA
  jointly scoring graph paths, numerical observations, figures and validated sensory panels.
- FoodPuzzle's benchmark release and license were not verified, so it is a **reuse candidate**, not
  a ready-installed test suite. Its displayed paper refers to unavailable appendix details in places.
- No dependable primary “FoodRAG” system was selected solely from that name. Real work above is cited
  by exact title, rather than assuming a product-like name identifies a validated implementation.
- Published datasets may share FlavorDB/Recipe1M ancestry: overlapping evidence is not independent
  replication of a scientific conclusion. Data rights and entity identity need review before import.

## What can MeatCODE adopt now, and which local checks remain?

### Takeaway

The literature can eliminate broad framework shopping and support a narrow implementation shortlist.
It cannot replace the small acceptance set needed to detect MeatCODE-specific extraction, unit,
condition, source-provenance and sensory-profile failures.

### Cited Findings

- **Reusable graph evaluation:** KG²RAG releases code and shuffled Hotpot variants, with chunk-level
  support metrics; [official repository](https://github.com/nju-websoft/KG2RAG). This is useful for
  implementation regression tests, not validation of MeatCODE science. License was not verified here.
- **Reusable graph challenger:** HippoRAG2 provides code/data and passage-preserving retrieval;
  [official repository](https://github.com/OSU-NLP-Group/HippoRAG). Freeze the evaluated revision before
  attempting reproduction; present repository state is not the 2025 experiment by default.
- **Reusable food vocabulary:** [FoodOn](https://github.com/FoodOntology/foodon) supplies identifiers
  and OWL content; map selectively rather than equating ontology assertions with experiment observations.
- **Reusable constrained-food QA design:** [pFoodReQ](https://www.cs.rpi.edu/~zaki/PaperDir/WSDM21.pdf)
  demonstrates ingredient exclusions and numerical constraints, with explicit out-of-domain testing.
- **Reusable near-domain model tasks:** [FoodPuzzle](https://arxiv.org/html/2409.12832) provides a
  category/molecule-completion task definition; release availability and exact benchmark license remain open.

### Inferences

Recommended order, with evidence strength explicitly separated from deployment advice:

1. **Adopt the design principles now:** preserve originals, canonical IDs, conditions and source-linked
   claims; retain lexical exact-name search; expose structured numerical operations; keep answer-model
   selection separate from retrieval. This is architectural inference from G1/G2/F1/F3/F4/F6, not a measured
   end-to-end MeatCODE result.
2. **Narrow the graph experiment to one challenger:** original-passage hybrid retrieval versus a
   passage-preserving graph route (HippoRAG2-style or a simpler bounded canonical-claim implementation).
   Keep the same answer model and evidence budget and inspect graph extraction errors.
3. **Retain one hosted and one local retrieval/rerank candidate selected by the other research stream.**
   These food/graph papers do not directly identify the latest commercial reranker winner.
4. **Reduce local work to acceptance questions:** a small set covering exact molecule names, synonym
   resolution, two-paper supported paths, incompatible matrices, units/ranges, missing observations,
   computed-versus-measured sensory values and unanswerability. This is a deployment sanity check,
   not a new claim of statistical superiority; expand only when results disagree or a scientific claim
   requires a defensible estimated error rate.
5. **Defer always-on global graph summaries or Scientist/Reviewer agents:** G3 supports global
   sensemaking, while F1 shows agent regression for Gemini. Add only to a task whose need is demonstrated.

For the coordinator: do not sum or compare FoodPuzzle accuracy, FlavorGraph NMI, graph-preference win
rates, HippoRAG answer-F1 and metadata item-set-F1. They answer different questions. Confidence in
direction of architecture can be high while confidence in a specific best model remains unestablished.

### Gaps

- This source selection is targeted literature research, not an exhaustive systematic review with a
  deduplicated database search and PRISMA count. Stronger claims about “no prior study exists” are unwarranted.
- The current local graph's extraction quality, exact chemical aliases and measured-profile availability
  remain untested. No published benchmark can establish those facts about this installation.
- No production writes, model calls, new training, data imports or paid tests were performed.
