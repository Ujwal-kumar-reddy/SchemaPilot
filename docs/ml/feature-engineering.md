# Feature engineering

## Pre-implementation inspection

The repository has SQL and ORM examples in regression tests. They exercise extraction, comparison, and deterministic rules. The project has no independently reviewed classification labels, representative production outcomes, or licensed external corpus with matching scenario and label provenance. Repository uploads are private application inputs. Phase 6 will use an explicitly synthetic scenario corpus for controlled experiments, with no claim about production performance.

The PostgreSQL assessment model stores the strict Phase 5 `migration-features.v1` vector with its own schema version. Both risk analysis and the standalone extractor derive it from the same structural comparison and dependency services. The feature contract contains no severity, rule identifiers, outcome data, or user identifiers. It also lacks row counts, actual lock windows, migration ordering, verified backfills, and old-client behavior. Two scenarios with different review labels may therefore have identical inputs. Several counters and indicators encode overlapping measurements, and some have sparse or zero support in a small SQL-only corpus.

The existing authorization checks scope both snapshots to the current user. Migration predictions can reuse the persisted validated vector without adding model scores to the deterministic report or changing its aggregation.

## Phase 6 processing

The trainer regenerates each vector with the Phase 4 parser and the public Phase 5 `extract_features` function. Tests also compare with the feature vector from the complete deterministic assessment. The feature order is the declared `FeatureVector` field order excluding the schema version. The same function supplies offline matrices and online request input. The original contract remains unchanged. [Phase 5 feature definitions](../phase-5.md#feature-schema)

Malformed values are rejected before fitting or inference. A missing declaration remains measurable via the Phase 5 unresolved counters. There is no imputation of application or operational context. Non-baseline estimators learn their variance filters on training folds. Logistic regression alone learns scaling, and it learns scaling inside the same fold-local pipeline. The known type count and type conversion flag correlate strongly in this corpus. They both remain visible under the stable contract and may divide SHAP attribution. The pipeline has no rule severity, source strings, reviewer rationale, family, label or post-deployment inputs.
