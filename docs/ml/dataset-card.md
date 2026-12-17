# PostgreSQL 17 migration scenario dataset

`pg17-authored-scenarios.v1` contains 45 project-authored scenarios. The [dataset](dataset/pg17-authored-scenarios.v1.jsonl) includes baseline and proposed SQL, a validated Phase 5 vector, a rollout scenario, a review label and rationale, a provenance reference, and a migration family. The [authoring source](../../backend/app/ml/corpus.py) keeps every rationale next to its case. Every row is explicitly synthetic. There are zero independent expert-reviewed examples, zero public labeled records, and zero observed production outcomes. PostgreSQL documentation informed the assumed semantics. [PostgreSQL 17 modifying tables](https://www.postgresql.org/docs/17/ddl-alter.html) · [PostgreSQL 17 ALTER TABLE](https://www.postgresql.org/docs/17/sql-altertable.html)

| Label | Count | Criteria in the stated scenario |
| --- | ---: | --- |
| Low | 15 | The declared client and data contracts survive the rollout and routine checks suffice. |
| Medium | 15 | A material operational, compatibility, or data concern needs verification, sequencing, or a feasible backfill. |
| High | 15 | A stated active dependency, known incompatible data, retention requirement, or tight operational constraint makes the proposed rollout materially unsafe without redesign or strong safeguards. |

The author assigned each label by reasoning about the stated scenario. Similar changes deliberately receive different labels when the assumed rollout, data, or current clients differ. Examples cover additions, removals, type and default changes, changes to nullability and key constraints, index changes and compound migrations. The mix gives all classes the same support and should not be used to estimate how frequently real migrations fall in each class.

Reject missing provenance, malformed labels, invalid or stale features, empty or partially parsed schemas, repeated IDs, and duplicate normalized before/after pairs. Approximate template keys summarize changes after removing object identifiers. Identical feature vectors, approximate shapes, and explicit families are linked before partitioning. A shape collision may reflect distinct PostgreSQL behavior, so grouping errs toward keeping related examples together. The EDA profile includes all flagged collision sets.

The audit found zero exact duplicate schema pairs, one repeated explicit family, two repeated shape buckets and eleven identical-vector buckets. Connected grouping reduced 45 examples to 23 groups. The 20 features have zero missing cells. The unresolved type and nullability counters are constant zero on these curated inputs. Type-change count and indicator have a Spearman correlation of 0.996, and FK count and dependency hops correlate at 0.914. The compound high-risk example yields the single nonzero-IQR outlier for backward-compatibility signals. Sparse zero-IQR fields were excluded from this outlier check and retained in the report. [EDA data](eda/profile.json) · [Distributions](eda/distributions.png) · [Correlation and label relationships](eda/relationships.png) · [Overview](eda/overview.png)

Use the corpus for reproducibility, controlled comparison and API development. Independent labeling, origin diversity, and evidence from real deployment environments are needed to assess external validity. No customer files were used.

## Phase 6.1 stress cohort

`pg17-migration-stress.v1` contains 24 original fixture pairs, 12 informed by public guidance and 12 authored fixtures. Both use project-authored risk labels where the stated context supports a class. Two unresolved cases, one per source stratum, are excluded from scoring. The 22 labeled cases span 20 connected groups and never enter training, preprocessing fits or policy selection. Published migration scripts in the intake queue remain unlabeled and separate. [Scenario data](reliability/stress-scenarios.jsonl) · [Provenance intake](reliability/public-intake.md) · [Rubric](phase-6.1-audit.md)
