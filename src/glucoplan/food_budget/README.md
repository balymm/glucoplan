# food_budget (M6, M5, M7, scraper, recipe base)

**Owner:** Sekenova Balym

- **Wolt scraper:** daily price table for Wolt Market Almaty. Saves raw pages each day and keeps a frozen snapshot as a fallback.
- **Recipe base:** 100–150 recipes with ingredient grams. Kazakh and Central Asian dishes plus simple everyday meals. Macros per portion from USDA FoodData Central.
- **M6 (MVP):** matches recipe ingredients (EN and RU) to Wolt products. Fuzzy string → TF-IDF + cosine → multilingual embeddings. Metrics: Accuracy@1 and @5 on the labelled pairs.
- **M5 (stretch):** recipe recommender trained on Food.com. Popularity → content-based → matrix factorization → hybrid. Metrics: Precision@K and NDCG@K.
- **M7 (stretch):** carbs from a meal photo.
