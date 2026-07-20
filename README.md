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
