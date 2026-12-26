from flask import Flask, render_template, request, jsonify
import re, math, requests
from collections import Counter
from difflib import SequenceMatcher

app = Flask(__name__)

LANGUAGETOOL_URL = "http://localhost:8081/v2/check"

# ---------- Shared text utilities ----------
def tokenize(text):
    return re.findall(r"\b[\w']+\b", text.lower())

def lexical_tokenize(text):
    text = text.lower().replace("\u2019", "'").replace("\u2018", "'")
    return re.findall(r"[a-z]+(?:['-][a-z]+)*", text)

# ---------- System 1: Grammar + readability ----------
def count_sentences(text):
    return len(re.findall(r"[.!?]+", text))

def count_syllables(word):
    word = re.sub(r"[^a-z]", "", word.lower())
    if not word:
        return 0
    if len(word) <= 3:
        return 1
    vowels = "aeiouy"
    syllables, previous_vowel = 0, False
    for letter in word:
        current_vowel = letter in vowels
        if current_vowel and not previous_vowel:
            syllables += 1
        previous_vowel = current_vowel
    if word.endswith("e") and syllables > 1:
        syllables -= 1
    if len(word) > 2 and word.endswith("le") and word[-3] not in vowels:
        syllables += 1
    return max(1, syllables)

def readability_level(score):
    if score >= 90: return "Very Easy"
    if score >= 80: return "Easy"
    if score >= 70: return "Fairly Easy"
    if score >= 60: return "Standard"
    if score >= 50: return "Fairly Difficult"
    if score >= 30: return "Difficult"
    return "Very Difficult"

def grammar_errors(text):
    try:
        response = requests.post(
            LANGUAGETOOL_URL,
            data={"language": "en-US", "text": text},
            timeout=30
        )
        response.raise_for_status()
        result = response.json()
    except requests.exceptions.ConnectionError:
        return [{"message": "Could not connect to LanguageTool. Start the local server on port 8081.",
                 "rule": "CONNECTION_ERROR", "category": "System", "context": "", "suggestions": []}]
    except requests.exceptions.Timeout:
        return [{"message": "LanguageTool request timed out.", "rule": "TIMEOUT",
                 "category": "System", "context": "", "suggestions": []}]
    except requests.exceptions.RequestException as e:
        return [{"message": f"LanguageTool error: {e}", "rule": "REQUEST_ERROR",
                 "category": "System", "context": "", "suggestions": []}]
    except ValueError:
        return [{"message": "LanguageTool returned an invalid response.", "rule": "INVALID_JSON",
                 "category": "System", "context": "", "suggestions": []}]

    errors = []
    for match in result.get("matches", []):
        rule = match.get("rule", {})
        category = rule.get("category", {})
        errors.append({
            "message": match.get("message", "LanguageTool detected an issue."),
            "rule": rule.get("id", "UNKNOWN"),
            "category": category.get("name", "Unknown"),
            "context": match.get("context", {}).get("text", ""),
            "suggestions": [r.get("value", "") for r in match.get("replacements", [])[:5]],
            "offset": match.get("offset", 0),
            "length": match.get("length", 0)
        })
    return errors

def analyze_readability(text):
    words = tokenize(text)
    word_count = len(words)
    sentence_count = count_sentences(text)
    syllables = sum(count_syllables(w) for w in words)
    grammar = grammar_errors(text)
    system_rules = {"CONNECTION_ERROR", "TIMEOUT", "REQUEST_ERROR", "INVALID_JSON"}
    grammar_count = sum(1 for e in grammar if e["rule"] not in system_rules)
    if word_count and sentence_count:
        fre = round(206.835 - 1.015 * (word_count / sentence_count)
                    - 84.6 * (syllables / word_count), 2)
        fk = round(0.39 * (word_count / sentence_count)
                   + 11.8 * (syllables / word_count) - 15.59, 2)
    else:
        fre, fk = 0, 0
    return {
        "words": word_count, "sentences": sentence_count, "syllables": syllables,
        "grammar_count": grammar_count, "flesch_reading_ease": fre,
        "flesch_kincaid_grade": fk, "readability": readability_level(fre),
        "grammar_details": grammar
    }

# ---------- System 2: Word-level comparison + Levenshtein ----------
def compare_words(original, revised):
    a, b = tokenize(original), tokenize(revised)
    matcher = SequenceMatcher(None, a, b, autojunk=False)
    insertions, deletions, substitutions = [], [], []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "insert":
            insertions.extend({"position": j + 1, "word": b[j]} for j in range(j1, j2))
        elif tag == "delete":
            deletions.extend({"position": i + 1, "word": a[i]} for i in range(i1, i2))
        elif tag == "replace":
            old, new = a[i1:i2], b[j1:j2]
            if len(old) == len(new):
                substitutions.extend({"position": i1+k+1, "old": old[k], "new": new[k]}
                                      for k in range(len(old)))
            else:
                # Pair the overlapping words as substitutions; report remaining words as additions/removals.
                common = min(len(old), len(new))
                substitutions.extend({"position": i1+k+1, "old": old[k], "new": new[k]}
                                      for k in range(common))
                deletions.extend({"position": i1+k+1, "word": old[k]}
                                 for k in range(common, len(old)))
                insertions.extend({"position": j1+k+1, "word": new[k]}
                                  for k in range(common, len(new)))

    # Levenshtein distance on word sequences (insert/delete/substitute cost 1).
    prev = list(range(len(b) + 1))
    for i, wa in enumerate(a, 1):
        cur = [i]
        for j, wb in enumerate(b, 1):
            cur.append(min(cur[-1] + 1, prev[j] + 1, prev[j-1] + (wa != wb)))
        prev = cur
    distance = prev[-1]
    percentage = (distance / max(len(a), len(b)) * 100) if max(len(a), len(b)) else 0
    return {
        "original_words": len(a), "revised_words": len(b), "distance": distance,
        "percentage_changed": round(percentage, 2),
        "substitutions": substitutions, "insertions": insertions, "deletions": deletions
    }

# ---------- System 3: Type-token ratio ----------
def analyze_ttr(text):
    words = lexical_tokenize(text)
    types = set(words)
    return {"tokens": len(words), "unique_types": len(types),
            "ttr": (len(types) / len(words)) if words else 0,
            "words": words, "types": types}

def compare_ttr(original, revised):
    a, b = analyze_ttr(original), analyze_ttr(revised)
    if not a["tokens"] or not b["tokens"]:
        return {"error": "Both passages must contain at least one word."}
    n = min(a["tokens"], b["tokens"])
    at, bt = len(set(a["words"][:n])) / n, len(set(b["words"][:n])) / n
    added, removed, common = b["types"]-a["types"], a["types"]-b["types"], a["types"]&b["types"]
    diff = bt-at
    verdict = ("Both passages have the same lexical diversity." if abs(diff) < 1e-9 else
               "The revised passage is more lexically diverse." if diff > 0 else
               "The revised passage is less lexically diverse.")
    return {
        "original": {"tokens": a["tokens"], "unique_types": len(a["types"]), "ttr": round(a["ttr"], 4)},
        "revised": {"tokens": b["tokens"], "unique_types": len(b["types"]), "ttr": round(b["ttr"], 4)},
        "length_controlled_n": n, "original_controlled_ttr": round(at, 4),
        "revised_controlled_ttr": round(bt, 4), "raw_change": round(b["ttr"]-a["ttr"], 4),
        "controlled_change": round(diff, 4), "added": sorted(added),
        "removed": sorted(removed), "common": sorted(common), "interpretation": verdict,
        "length_warning": abs(a["tokens"]-b["tokens"])/max(a["tokens"], b["tokens"]) > .2
    }

# ---------- System 4: Cosine similarity ----------
def cosine_compare(before, after, top_n=10):
    a, b = Counter(lexical_tokenize(before)), Counter(lexical_tokenize(after))
    if not a or not b:
        return {"error": "Both texts must contain at least one word."}
    dot = sum(a[w]*b[w] for w in a.keys() & b.keys())
    na = math.sqrt(sum(v*v for v in a.values()))
    nb = math.sqrt(sum(v*v for v in b.values()))
    sim = max(0.0, min(1.0, dot/(na*nb)))
    diff = 1-sim
    level = ("Almost identical" if diff < .05 else "Minor changes" if diff < .25 else
             "Moderate changes" if diff < .50 else "Major changes" if diff < .75 else
             "Almost completely different")
    changes = {w: b[w]-a[w] for w in a.keys() | b.keys() if b[w] != a[w]}
    ranked = sorted(changes.items(), key=lambda x: (-abs(x[1]), x[0]))[:top_n]
    return {
        "before_words": sum(a.values()), "after_words": sum(b.values()),
        "before_unique": len(a), "after_unique": len(b),
        "similarity": round(sim, 4), "similarity_percent": round(sim*100, 2),
        "distance": round(diff, 4), "difference_percent": round(diff*100, 2),
        "interpretation": level,
        "word_changes": [{"word": w, "before": a[w], "after": b[w], "delta": d} for w,d in ranked]
    }

@app.get("/")
def index():
    return render_template("index.html")

@app.post("/api/analyze")
def analyze():
    data = request.get_json(silent=True) or {}
    system = data.get("system")
    if system == "readability":
        text = data.get("text", "")
        if not text.strip(): return jsonify(error="Enter a passage to analyze."), 400
        return jsonify(analyze_readability(text))
    before, after = data.get("before", ""), data.get("after", "")
    if not before.strip() or not after.strip():
        return jsonify(error="Enter both the original/before and revised/after passages."), 400
    if system == "word_compare": return jsonify(compare_words(before, after))
    if system == "ttr": return jsonify(compare_ttr(before, after))
    if system == "cosine": return jsonify(cosine_compare(before, after))
    return jsonify(error="Unknown analysis system."), 400

if __name__ == "__main__":
    app.run(debug=True, port=5000)
