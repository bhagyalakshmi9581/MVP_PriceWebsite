# LowestPriceSweden.se

A lightweight static price-comparison website for Swedish shoppers.

## Run locally

From the project directory, start a local static server:

```powershell
python -m http.server 8000
```

Then open http://127.0.0.1:8000.

## Branch workflow

Use `dev` for development, promote changes to `test` for verification, and
merge approved changes into `prod` for production. The validation workflow
runs on pushes and pull requests targeting these branches.

## Deployment

The GitHub Pages workflow deploys `index.html` automatically when `prod` is
updated. In the repository settings, configure **Pages → Build and deployment
→ Source** as **GitHub Actions** before the first production deployment.
