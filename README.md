# GeoAI Regional Analysis Platform

This repository contains a Streamlit application for regional GeoAI hydro-climate analysis using Google Earth Engine.

Contents
- `app.py` — main Streamlit app
- `auth_test.py` — authentication helper (if present)
- `temp_shp/` — sample shapefile uploads (not tracked)

Quick start

1. Create and activate a Python environment (recommended):

```bash
python -m venv .venv
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
# or cmd
.\.venv\Scripts\activate
```

2. Install dependencies:

```bash
pip install -r requirements.txt
```

3. Authenticate Earth Engine locally (if using GEE):

```bash
earthengine authenticate
```

4. Run the app:

```bash
streamlit run app.py
```

Add to GitHub

1. Initialize a local git repo and commit:

```bash
git init
git add .
git commit -m "Initial commit"
git branch -M main
```

2a. Create a repository on GitHub manually and add the remote, then push:

```bash
git remote add origin git@github.com:<your-username>/<repo>.git
git push -u origin main
```

2b. Or using GitHub CLI:

```bash
gh repo create <repo> --public --source=. --remote=origin --push
```

Notes
- Ensure you do not commit sensitive credentials (service account json, API keys). Add them to `.gitignore`.
- The app depends on Google Earth Engine — install and authenticate separately.

If you want, I can initialize the git repository here and push it to GitHub for you (you'll need to provide a repository URL or grant CLI access). 
