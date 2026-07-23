# PDF Workbench

`PDF Workbench` is a Python + React rebuild of the original Express app focused on practical local PDF tools.

## Features

- Merge PDFs from multiple folders in multiple selections
- Split PDFs by:
  - every page
  - exact page selection
  - removing pages from the document
  - custom ranges
- Preview split outputs before download
- Download only selected split files
- Compress PDFs with:
  - visible original size
  - multiple compression presets
  - a keep-quality mode
  - optional target file size in MB
  - estimated result sizes before download

## Project layout

```text
pdf-workbench/
  backend/
    app/
      routes/
      services/
      utils/
    app.py
    requirements.txt
  frontend/
    src/
      lib/
      styles/
    package.json
```

## Backend stack

- Flask API
- `pypdf` for merge, split, and PDF rewriting
- `Pillow` for image downscaling during compression
- `pypdfium2` for PDF rendering support

## Frontend stack

- React
- Vite

## Run locally

### Backend

```powershell
cd pdf-workbench\backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

### Frontend

```powershell
cd pdf-workbench\frontend
npm install
npm run dev
```

The frontend expects the API at `http://localhost:5000/api`.

## Notes

- All tools run locally.
- Compression estimates are generated from actual preset attempts, so they are closer to real output than a simple guess.
- Very image-heavy PDFs may still need stronger native PDF tooling later if you want more aggressive size reduction than `pypdf` + `Pillow` can provide.
