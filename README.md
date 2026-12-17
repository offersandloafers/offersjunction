# OffersJunction – gold price comparison site

How it works
- `docs/` is the website (GitHub Pages serves it).
- Every 3 hours a GitHub "Action" runs `scripts/refresh.py`. It asks Amazon for the latest price of every product in `config/amazon_products.csv` and saves `docs/data/listings.json`.
- Flipkart, Myntra, AJIO, Shopsy: type rows into `config/manual_listings.csv` (price, your affiliate link, date checked).
- Gold rate: edit `docs/data/rate.json` after each IBJA update (`ibja_999_per_gram` is the rate for 1 gram of 999 gold, before GST).

Secrets (never put these in any file): in the repo go to Settings > Secrets and variables > Actions, and add
CLIENT_ID, CLIENT_SECRET, PARTNER_TAG (webappgold-21).

Adding an Amazon product: add one line to `config/amazon_products.csv` (asin,name,type,weight_g,purity,seller).
type = coin, bar, coinpendant, pendant or vedhani. purity = 999, 995 or 916.
