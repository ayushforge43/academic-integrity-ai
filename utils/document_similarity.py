import re
from difflib import SequenceMatcher
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


def similarity(a, b):
    a, b = (a or "").strip(), (b or "").strip()
    if len(a) < 20 or len(b) < 20:
        return 0.0
    try:
        v = TfidfVectorizer(stop_words="english", ngram_range=(1,2), max_features=12000)
        m = v.fit_transform([a, b])
        tfidf = float(cosine_similarity(m[0], m[1])[0][0]) * 100
    except ValueError:
        tfidf = 0.0
    # Sequence ratio is a secondary signal for copied blocks.
    seq = SequenceMatcher(None, a[:20000], b[:20000]).ratio() * 100
    return round(0.75 * tfidf + 0.25 * seq, 2)


def risk_level(score):
    if score >= 90: return "CRITICAL"
    if score >= 70: return "HIGH"
    if score >= 40: return "MEDIUM"
    return "LOW"


def distinctive_queries(text, limit=2):
    chunks = re.split(r"(?<=[.!?])\s+", text or "")
    good = [c.strip() for c in chunks if 80 <= len(c.strip()) <= 260]
    return good[:limit]
