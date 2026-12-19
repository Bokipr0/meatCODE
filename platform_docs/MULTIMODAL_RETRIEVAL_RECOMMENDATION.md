# MeatCODE retrieval across scientific evidence types

Date: 2026-11-03. Status: recommended experiment and integration design, not a deployed architecture
or a measured ranking of products. This document extends the existing local benchmark. No database,
production server, model configuration or storage policy was changed to produce this recommendation.

## Recommendation

Use a query router over five evidence retrieval functions: hybrid text, a curated scientific graph,
structured observations and calculations, sensory-profile similarity, and visual document retrieval.
Each function searches a versioned view of the same governed evidence registry. A common evidence
assembler preserves source locators and data type, combines complementary results, and passes a
bounded packet to an interchangeable API reasoner. Check numbers and references mechanically;
use a model reviewer only as an additional measured component.

Start with Postgres and pgvector as the production target and local files plus DuckDB/NumPy for
experiments. Reuse the existing GROBID and LightRAG investment where its outputs are sound. Add
Docling for layout/table/figure extraction and a separate visual index. Add new stores only after
the measured workload requires them. Keep model-specific vector spaces in separate versioned indexes.

There is no empirical best embedding, reranker or reasoner for MeatCODE yet. The choices below
are a defensible shortlist for evaluation, not a leaderboard prediction.

## Evidence routes and suggested tools

| Evidence | First experiment | Integration target | Selection/reranking |
| --- | --- | --- | --- |
| Paper sections, captions, notes, textual table descriptions | BM25 + BGE-M3 dense, RRF; compare Voyage text embeddings | Postgres FTS + pgvector, canonical entity aliases | BGE-reranker-v2-m3 baseline versus Voyage rerank-3; retain needed surrounding section/table context |
| Scientific graph: molecules, precursors, processes, claims, conditions | Exported typed edges with source pointers; one-hop traversal | Parameterized SQL joins/recursive CTEs over canonical records; bounded paths | Resolve entity identity, match predicate and conditions, require evidence; judge supporting passages rather than ranking by centrality alone |
| Tables, concentrations, thresholds, analytical measurements | Frozen CSV/Parquet plus DuckDB and Pint | Read-only SQL tools over observations in Neon; controlled Python calculations | Apply explicit numeric/unit/basis/matrix constraints; rank eligible comparable records and retain uncertainty |
| Sensory profiles and panel measurements | Numeric arrays with attribute dictionary and panel/protocol metadata; NumPy/SciPy | Profile observations in Postgres, derived aligned vectors when appropriate | Weighted standardized distance on comparable scales; descriptor overlap as separate signal; missing data stays missing |
| Figures, plots, infographics, PDF pages | Original page/crop + caption + source locator; Voyage multimodal embeddings | S3 originals linked by IDs from Neon; separate visual-vector projection | Visual candidate retrieval, caption relevance, inspect original with a vision model; verify plotted values against source data |

### Text retrieval

Use hybrid retrieval because exact scientific terms and semantic language are complementary.
Resolve chemical aliases conservatively before search; do not merge isomers, mixtures or matrix-specific
observations because names look similar. Preserve heading, page, table headers, footnotes and nearby
methods in parent records. Search smaller child records; expand selected evidence to the smallest parent
that supplies needed context. The embedding/reranking input limits and final evidence budget remain explicit.

Baseline: BGE-M3 dense embeddings with BGE-reranker-v2-m3. This is compatible with the direction of
the current lab, although its optional model packages still need installation for actual semantic runs.
Hosted challenger: Voyage `voyage-4-large` or `voyage-4` plus `rerank-3`; evaluate `rerank-3-lite` if latency
matters. These are currently documented products, not measured MeatCODE improvements.
[BGE-M3](https://huggingface.co/BAAI/bge-m3),
[BGE reranker](https://huggingface.co/BAAI/bge-reranker-v2-m3),
[Voyage text embeddings](https://docs.voyageai.com/docs/embeddings),
[Voyage rerankers](https://docs.voyageai.com/docs/reranker).

An alternative hosted reranker is Cohere; current documentation lists `rerank-v5.0-pro` and
`rerank-v5.0-fast` for text and serialized structured records. Select one hosted challenger initially
to keep the experiment interpretable. A text reranker does not directly verify an image, calculation
or scientific mechanism. [Cohere Rerank](https://docs.cohere.com/v2/docs/rerank).

Do not put BGE, Voyage text, Voyage visual and sensory measurements into one shared cosine index.
Equal vector dimensions do not imply compatible spaces. Fuse ranked evidence items after retrieval.
Postgres lexical ranking is also a different baseline from the lab's BM25 implementation.

### Graph retrieval

The knowledge graph is a search route into claims and experiments, not an image of a network.
Keep author/citation networks distinct from chemistry and experimental claims. Represent an assertion
with direction, predicate, supporting source, matrix, conditions, derivation and review state. Keep
contradictory observations separately. An edge or LightRAG summary is a candidate route to original
evidence; it is not independent corroboration.

Use one-hop SQL expansion first, followed by a bounded two-hop experiment for questions needing it.
Control fanout, cycles and evidence budget. LightRAG can propose candidates, while existing canonical
IDs and validated evidence govern serving. The project audit found citation leakage and undirected
merged edges; evaluate corrected claim paths before increasing graph complexity.
Postgres supports recursive queries; a separate Neo4j deployment becomes relevant if profiling shows
complex traversal is the bottleneck, not merely because the UI displays a graph.
[Postgres recursive queries](https://www.postgresql.org/docs/current/queries-with.html).

### Measurements and analytics

Retrieve rows and calculate results through parameterized, named tools. A concentration range or
threshold filter must be applied to numeric fields and compatible units; semantic similarity cannot
enforce it. Preserve original values and normalized values, unit/basis, sample, method, matrix,
temperature, replication, uncertainty and exact table/cell provenance. Unknown conditions remain unknown.
If the user's constraint is only partially satisfiable, return a labeled relaxed/partial match rather
than silently treating a missing matrix or unit as a valid exact match.

Use Pint for dimensional checks where conversions are valid, and reviewed domain rules for conversions
requiring density, a concentration basis or other assumptions. Units alone do not establish comparable
measurement protocols. Use SQL/DuckDB for filters and aggregates; NumPy/SciPy for calculations and statistics.
Store derived result inputs, formula/code version and output with lineage. Reuse underlying datasets of
MeatCODE charts; searching a screenshot of the platform's own chart is less precise.
[Pint](https://pint.readthedocs.io/en/stable/), [DuckDB](https://duckdb.org/docs/stable/).

For odor activity values, concentration and threshold need a compatible basis, matrix and measurement
context. If those inputs are absent, do not create a numeric answer from model prior knowledge.
Existing `molecule_properties` already provides a provenance-oriented starting point; extending
experimental observations is a schema proposal, not a claim that all required rows currently exist.

### Sensory profiles

Align attributes using an ontology and record panel type, task, training, scale anchors, protocol,
sample preparation, replicates and uncertainty. A 0–10 panel scale and a 0–100 scale are not automatically
scientifically interchangeable. Fit scaling/weights on development/reference data and record the version.

Begin with a weighted standardized Euclidean distance for comparable numeric profiles. Correlation/cosine
can be separate experiments when profile shape matters, since they may obscure absolute intensity.
Do not code an unmeasured attribute as zero. Report overlap/coverage and reject or separately label pairs
with insufficient comparable dimensions. Keep intensity, liking, descriptive labels and computed odor
proxies as different observations. SciPy provides weighted and standardized distance functions; the
scientific comparability rules are MeatCODE's responsibility.
[SciPy distances](https://docs.scipy.org/doc/scipy/reference/generated/scipy.spatial.distance.cdist.html).

Code inspection: `server/reaction_network.py::_sensory_from_descriptors` computes radar values from
descriptor keyword frequency normalized to the busiest axis. The builder also has representative
fallback sensory numbers and marks the surface as preview. These are not measured sensory-panel
intensities. Retrieve them only with explicit computed/representative labels; measured-only questions
must exclude them. No live database claim is inferred from this code observation.

### Figures and infographics

Keep both the original visual and structured interpretation. GROBID remains useful for scientific
document structure and references; add Docling for layout, tables/cells and picture extraction.
Docling also exposes optional chart extraction, but extracted plotted values require validation and
an estimated-from-figure label. Preserve page, bounding box, caption, footnotes, axis names, scale
(including log scales), legend/series identity and any error bars. Do not silently turn a plot estimate
into a reported table measurement.
[Docling examples](https://docling-project.github.io/docling/examples/),
[table export](https://docling-project.github.io/docling/_generated/examples/export_tables/),
[chart options](https://docling-project.github.io/docling/reference/pipeline_options/).

Hosted first experiment: `voyage-multimodal-3.5` can embed interleaved text and figures. Store visual
vectors separately from text vectors and retrieve page/figure IDs. For answering, a vision-capable
reasoner must receive the actual shortlisted images plus captions and verified data, not just their
embedding vectors. Caption reranking is a cheap preliminary filter, not validation of visual content.
[Voyage multimodal embeddings](https://docs.voyageai.com/docs/multimodal-embeddings).

Open/local challenger: ColPali-family visual document retrieval uses multiple vectors and late-interaction
scoring. Benchmark it later if visual retrieval is important; it is not a drop-in replacement for a
single-vector pgvector cosine query. Index/storage and scoring must support that representation.
[ColPali](https://huggingface.co/vidore/colpali-v1.3).

## Query-time integration

1. Interpret the task and resolve explicit entity aliases and constraints. A simple router chooses
   named retrieval functions; fixed rules can handle obvious numeric requests and avoid unnecessary agents.
2. Search only relevant branches, applying permissions, dataset/version and explicit comparability constraints.
   Different requests may need several branches: sensory similarity can retrieve profiles, papers and claims.
3. Select candidates inside each branch using suitable methods. Rerank text semantically, graph paths by
   grounded predicates/conditions, numeric rows by eligibility/comparability, and profiles by validated distance.
4. Join evidence by canonical source/sample/experiment/claim IDs. Deduplicate overlapping passages and data
   shown in multiple charts. Fuse ranked lists using RRF initially, with tuned per-branch weights/quotas only
   after development evaluation. Raw cosine scores, distances and graph weights are not directly comparable.
   Preserve supporting and contradicting observations and coverage of every subquestion.
5. Assemble a bounded typed packet. Exact numeric matches and required inputs cannot be discarded solely
   because a general semantic reranker gives them a low score. Separate contextual analogies and predictions.
6. Call the selected API reasoner. Add actual image inputs only when the request requires them and the
   provider adapter supports them. Keep the same saved packet for fair reasoning-model comparisons.
7. Check cited IDs/locators, numeric calculations, units, measured/computed labels and graph support. A model
   reviewer can identify additional semantic defects, but does not replace source verification. Return a
   cited answer, table, plot or graph with inference and missing evidence visible.

Candidate sizes are tuning parameters. A starting text experiment is 30 candidates per search channel,
fused to 30 for reranking and 6–10 final evidence items within a common budget. These values are not
validated serving defaults. Observe latency and recall, especially under selective filters: pgvector's
approximate-index scans can return fewer results after filtering; compare with exact search and tune
iterative scans when appropriate. [pgvector filtering](https://github.com/pgvector/pgvector#filtering).

## Evidence contract

Each item needs common identity and provenance plus type-specific fields:

```text
evidence_id; source_id; source_version; evidence_type;
page/bbox/table/row/column/graph_path as applicable;
sample_id; experiment_id; canonical_entity_ids;
raw_value; normalized_value; unit; basis; matrix; conditions;
method; panel_protocol; uncertainty; missing_fields;
derivation = reported | author_derived | system_derived | figure_estimated | representative;
review_state; rights_class; extraction_run; index_version; query_run;
original_asset_ref; supporting_evidence_ids; transformation_code_version.
```

This is a proposed transport/registry contract, not a migration. In production Neon owns canonical records
and metadata; S3 can hold approved originals, figure crops and versioned artifacts under the selected
storage policy. Local experiments use files instead. Graph/vector indexes remain derived views, not
additional authorities. A caption, graph node and chart originating from one measurement are one evidence
lineage, not three independent studies.

## Local experiment and promotion sequence

The existing `analysis/rag_eval/lab` implements a text baseline, optional local dense/hybrid/reranked
retrieval, frozen packets, three provider text adapters and blinded feedback. It currently does not
implement these new visual, SQL/profile or graph routes, nor actual image payloads for providers.

1. Finish the text experiment, including one hosted embedding/reranker challenger and reviewed labels.
2. Add a small offline observation table and sensory-profile fixture set with explicit provenance.
   Test numeric retrieval, comparability and calculations before adding semantic complexity.
3. Add a curated graph fixture with reviewed directed claims and required supporting evidence paths.
4. Add 10–20 source pages containing meaningful tables/figures plus originals and reviewed visual labels.
   Evaluate caption-only versus visual retrieval with the same corpus and answer task. For this ablation,
   both generators should see the same available original images so retrieval is the only changed factor.
5. Combine branches and measure incremental value against text-only retrieval. Reuse saved typed packets
   to compare API reasoners; hold model, prompt and evidence budget constant when testing retrieval.
6. Integrate winning adapters behind a shared retrieval API only after reviewed results.

Use a 40-question development/test pilot spanning literature, graph paths, quantities, sensory matching,
figures and mixed questions, with unanswerable and incompatible-condition cases throughout. Gold labels
include passage IDs, table cells, figure regions, graph paths and comparable-profile sets, as appropriate.
Report per-type retrieval recall/nDCG, cell/value/unit accuracy, grounded-path validity, profile-match
agreement with expert judgments, answer/citation quality, abstention, latency and cost per acceptable
answer. Do not average critical chemistry, numeric or attribution errors into a harmless overall score.

## Project evidence inspected

- `platform_docs/ENGINEERED_RAG_ARCHITECTURE.md`: selected extraction/validation/reasoning separation.
- `platform_docs/LIGHTRAG_CURATION_AND_SCALING.md`: graph quality issues and curated claim design.
- `server/lightrag_retrieval.py`: existing dev graph/vector retrieval and explicit lexical fallback.
- `db/migrations/0011_molecule_target_properties.sql`: observation provenance and raw/normalized values.
- `server/reaction_network.py`: descriptor-derived radar and preview/fallback semantics.
- `analysis/kg_model/WEIGHTING_MODEL.md`: evidence weights are explicit unfitted priors, not probabilities.
- `analysis/rag_eval/lab/README.md`: current offline experiment scope and limitations.

Current database counts, installed production extensions and live service availability were not re-audited.
