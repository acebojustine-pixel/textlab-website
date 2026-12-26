# TextLab — Four-System Text Analysis Website

## Included systems
1. Grammar and readability: LanguageTool, Flesch Reading Ease, Flesch-Kincaid Grade Level.
2. Word-level comparison: substitutions, insertions, deletions, word-sequence Levenshtein distance.
3. Type-Token Ratio: raw and length-controlled TTR, new/removed/common vocabulary.
4. Cosine similarity: word-frequency cosine similarity, cosine distance, largest frequency changes.

## Setup
Use Python 3.10 or newer.

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000 in your browser.

## LanguageTool setup
The website's first system sends grammar checks to `http://localhost:8081/v2/check`.
Start your local LanguageTool HTTP server on port 8081 before using grammar checking.
If it is not running, readability scores still work and the website will display a clear
connection message for grammar checking.

## Notes
- The Flesch-Kincaid score is an estimate, not a formal assessment of a student's grade.
- Levenshtein distance here is calculated over tokenized words, with insertion,
  deletion, and substitution each costing one operation.
- TTR is sensitive to passage length, so the tool also reports a first-N-words
  length-controlled comparison.
- Cosine similarity ignores word order and compares word-frequency vectors.
