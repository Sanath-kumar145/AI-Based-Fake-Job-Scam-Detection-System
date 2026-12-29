# Phase 3B — ML Model Evaluation Summary

- **Generated:** 2026-12-29T08:36:07.982223+00:00
- **Dataset:** `job_postings_train.csv`
- **Raw rows:** 12,000
- **Deduplicated rows:** 11,005
- **Duplicates removed:** 995
- **Group leakage check:** Passed (0 overlapping `serving_hash` and `full_hash` across splits)

## Split Statistics

| Split | Total | Genuine (0) | Fraudulent (1) | Fraud % |
| --- | ---: | ---: | ---: | ---: |
| train | 7,860 | 7,503 | 357 | 4.54% |
| validation | 1,573 | 1,501 | 72 | 4.58% |
| test | 1,572 | 1,501 | 71 | 4.52% |

## Validation Model Comparison (Tuned Threshold on Validation Set Only)

| Feature Set | Model | Threshold | Precision | Recall | F1 (Fraud) | Macro F1 | PR-AUC | ROC-AUC | Accuracy* |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `full_text` | `logistic_regression` | 0.53 | 0.8493 | 0.8611 | 0.8552 | 0.9241 | 0.8908 | 0.9854 | 0.9866 |
| `full_text` | `linear_svc_calibrated` | 0.65 | 0.9661 | 0.7917 | 0.8702 | 0.9323 | 0.9010 | 0.9865 | 0.9892 |
| `full_text` | `complement_nb` | 0.39 | 0.3814 | 0.5139 | 0.4379 | 0.7030 | 0.4825 | 0.9179 | 0.9396 |
| `serving_aligned` | `logistic_regression` | 0.69 | 0.8980 | 0.6111 | 0.7273 | 0.8582 | 0.6992 | 0.9346 | 0.9790 |
| `serving_aligned` | `linear_svc_calibrated` | 0.40 | 0.8364 | 0.6389 | 0.7244 | 0.8564 | 0.6905 | 0.9332 | 0.9777 |
| `serving_aligned` | `complement_nb` | 0.83 | 0.7308 | 0.2639 | 0.3878 | 0.6840 | 0.3818 | 0.8265 | 0.9619 |

*Accuracy is shown for transparency only and was NOT used for model selection.*

## Selected Primary Model (Final Untouched Test Set)

- **Feature set:** `full_text`
- **Model:** `linear_svc_calibrated`
- **Validation-tuned threshold:** `0.65`
- **Precision (fraud):** `0.9149`
- **Recall (fraud):** `0.6056`
- **F1 (fraud):** `0.7288`
- **Macro F1:** `0.8591`
- **PR-AUC:** `0.8629`
- **ROC-AUC:** `0.9815`
- **Accuracy:** `0.9796`
- **Confusion Matrix:** `TN=1497, FP=4, FN=28, TP=43`

## Best Serving-Aligned Model (Final Untouched Test Set)

- **Feature set:** `serving_aligned`
- **Model:** `logistic_regression`
- **Validation-tuned threshold:** `0.69`
- **Precision (fraud):** `0.8000`
- **Recall (fraud):** `0.4507`
- **F1 (fraud):** `0.5766`
- **Macro F1:** `0.7805`
- **PR-AUC:** `0.6606`
- **ROC-AUC:** `0.9404`
- **Accuracy:** `0.9701`
- **Confusion Matrix:** `TN=1493, FP=8, FN=39, TP=32`
