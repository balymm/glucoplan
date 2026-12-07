# api

**Owner:** shared (see `CODEOWNERS`)

FastAPI service, run in Docker. One endpoint per model: `/risk`, `/glucose-response`, `/weight-forecast`, `/recommend`, plus `/plan`, which runs the optimizer and the feedback loop. Models are saved with joblib (sklearn, XGBoost) or as PyTorch weights.
