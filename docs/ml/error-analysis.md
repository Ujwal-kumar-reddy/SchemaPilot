# False positives and false negatives

High is the positive class for the binary error counts. The detailed file records every disagreement for all three labels, each class score, the scenario rationale, and the non-zero structural signals for the initial validation, final validation, and synthetic holdout runs. [Case-level error records](evaluation/errors.json)

| Candidate | High false positives on validation | High false negatives on validation | High false positives on holdout | High false negatives on holdout |
| --- | ---: | ---: | ---: | ---: |
| Dummy prior | 0 | 2 | 0 | 3 |
| Logistic regression | 1 | 1 | 0 | 3 |
| Decision tree | 0 | 1 | 0 | 3 |
| Random forest | 0 | 1 | 1 | 2 |
| XGBoost | 0 | 1 | 0 | 3 |

## Validation cases

- **retained-check** was labeled low because all documented consumers already accept the relaxed invariant. Logistic regression classified the removed check as high. The compatibility fact is outside the vector.
- **signed-quota**, **index-load**, and **reserve-names** were labeled medium. Every candidate predicted low. The feature vector lacks pre-existing negative or duplicate rows, and large-table write load can make an otherwise ordinary index change expensive.
- **product-code** was labeled high because intentional duplicates are part of the contract. All candidates predicted low. The apparent uniqueness request does not carry its conflicting product policy in the feature vector.
- **narrow-identifiers** was labeled high because required values exceed the proposed type's range. The prior baseline missed it. Structural type-transition signals gave each trained model a basis for classification in validation.

## Synthetic holdout cases

| Case | Scenario and actual label | Predictions below or above the assigned class |
| --- | --- | --- |
| nullable-price | Medium. A staged flag is needed because a legacy export expects a number. | All five predicted low. |
| departing-default | Medium. A paused legacy worker must be upgraded before the default disappears. | All five predicted low. |
| multi-profile | Medium. The bundle needs a nickname audit and consent backfill. | Dummy and decision tree predicted low. Random forest predicted high. Logistic regression and XGBoost predicted medium. |
| drop-order-data | High. Required active order data has no archive or substitute. | All five predicted low. |
| retire-live-default | High. Supported writers omit the required value and cannot be upgraded in time. | All five predicted low. |
| incompatible-bundle | High. Legacy writes and required values violate multiple new definitions. | Dummy predicted low. Logistic regression, decision tree, and XGBoost predicted medium. Random forest predicted high. |

The errors concentrate on application and data assumptions the Phase 5 vector cannot encode. For example, the timing of removing a default distinguishes a manageable coordinated rollout from a known writer failure. Zero high recall for the selected candidate is a material limitation even though the training corpus was balanced. Equal label counts do not supply independent coverage of each operation within a class. Conflicting identical vectors were kept together by the splitter. That protects the comparison from direct pattern leakage and exposes ambiguity that model complexity alone cannot resolve.

The validation comparison tried regularized logistic models, constrained trees and forests, and shallower or slower boosted models. Tuning improved XGBoost validation macro F1, while the other candidates retained the same validation F1 at the selected grid settings. After holdout review the release was left experimental. Defensible improvements require independently checked labels and explicit pre-deployment context fields, especially lifecycle of old consumers, known value distributions, and rollout safeguards. The current experiment does not estimate the effect of introducing those inputs.

## Phase 6.1 reliability audit

| Original high miss | Diagnosis |
| --- | --- |
| **drop-order-data**, predicted low | Required rows and active readers make the high label consistent with the premise. Phase 6 had no explicit removed-table count and lacked retention, row state and active-reader evidence. A retired empty table can have similar signals. Sparse representation of live destructive mechanisms is more plausible than overall class imbalance. |
| **retire-live-default**, predicted low | A supported writer omits the required field while the default disappears. V1 can see the removed default but cannot see whether the writer still runs. The experiment added an explicit required-field default-removal count. Extended logistic still did not recognize the two-required-default stress failure as high. |
| **incompatible-bundle**, predicted medium | The premise states known out-of-range values, active users of a removed field, and writers that omit a new required field. Generic counts conceal conversion direction and cannot establish actual value ranges. Compound mechanisms are sparse. A targeted narrowing count helped the logistic validation score, while that variant still missed every high stress label. |

These rationales remain conditional on stated premises. No independent review validated them. All three original cases stayed outside the new fitting, validation, and scoring.

The selected tree missed **atomic-index-double**, **live-fk-chain-removal**, **lost-unique-lookup**, and **circular-fk-introduction**. They expose the transactional runner, active audit consumers, idempotency enforcement, and the impossibility of the first insert under immediate cyclic constraints. The latter three require context about operations or clients beyond a count of structural differences. The tree falsely flagged **widen-unread-counts**, **readonly-historical-swap**, **checked-reader-rename**, **nullable-managed-fk**, and **contract-after-exports**. Its evidence omitted the existing width limits, retired consumers, gating steps, and actual rename lineage. All model decisions and scored rows are available for inspection. [Per-case stress predictions](reliability/results.json)
