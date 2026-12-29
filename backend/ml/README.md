# Machine Learning Workspace (Phase 3B)

This directory contains the offline ML dataset, training scripts, evaluation outputs, and saved model artifacts for JobShield AI.

## Folder Structure

- **`dataset/`** — Stores raw and preprocessed training datasets (e.g., `job_postings_train.csv`). Contents are excluded from Git.
- **`training/`** — Holds preprocessing, feature engineering (TF-IDF), and model training scripts.
- **`evaluation/`** — Stores evaluation scripts, validation reports, confusion matrices, and benchmark metrics (precision, recall, F1-score, ROC-AUC).
- **`artifacts/`** — Stores generated trained model files (e.g., `.joblib`, `.pkl`) and model metadata produced by training. Contents are excluded from Git.

## Dataset Placement

Place your downloaded training CSV file at:

```text
backend/ml/dataset/job_postings_train.csv
```

> **Note:** Datasets and trained model artifacts are ignored by Git to avoid committing large or generated files. No model has been trained yet.
