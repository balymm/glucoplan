# body_response (M3, M2): glucose response

**Owner:** Kospan Kamazhay

- **M3 (MVP):** predicts post-meal glucose rise and AUC from meal macros, profile, pre-meal glucose and activity. Trained on CGMacros, tested on BIG IDEAs. Baselines: mean, Linear Regression, the authors' XGBoost (reproduced, target r ≈ 0.64), then our tuned model. Leave-one-person-out CV.
- **M2 (stretch):** clustering of meals or people by glucose-response shape.
