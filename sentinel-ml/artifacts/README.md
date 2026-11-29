# Artifacts Directory

This directory stores exported models, serialization schemas, and evaluation summaries.

## Artifact Contract
- `model.onnx`: Exported portable Open Neural Network Exchange runtime graph.
- `feature_schema.json`: Strict input feature names, dtypes, and expected ordinal index mappings.
- `metadata.json`: Model version, training timestamp, git commit, evaluation metrics (PR-AUC, ROC-AUC, threshold), and calibration parameters.
