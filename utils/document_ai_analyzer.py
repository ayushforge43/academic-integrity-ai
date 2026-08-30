"""
document_ai_analyzer.py
-------------------------
A transparent, explainable "AI assistance indicator" for academic text
and source code. This is a hand-written heuristic, NOT a trained
AI-generated-text classifier, and it never claims to prove AI use.

Every signal below is individually weak and can be triggered by honest
human writing/coding too -- the point is to surface a handful of
independent, explainable clues for a teacher to look at, not to reach
a verdict on its own.
"""

import re

FORMULAIC_PHRASES = [
    "in conclusion", "it is important to note", "moreover", "furthermore",
    "delve into", "in today's", "overall,", "it can be seen that",
    "in summary", "on the other hand", "a testament to", "plays a crucial role",
    "it is worth noting", "in the realm of", "underscores the importance",
    "as a result", "in addition", "additionally", "one of the main",
    "several important", "not only", "for instance", "in other words",
    "plays a vital role", "significant impact", "wide range of",
    "combination of", "help ensure", "it is essential to", "this makes it",
    "as well as", "in this way",
]

CONCLUSION_OPENERS = [
    "in conclusion", "in summary", "to conclude", "to summarize", "overall,",
]

LISTING_PATTERN = re.compile(
    r"\b(?:including|such as)\b[^.]{0,90},\s*[^.]{0,90},\s*(?:and|or)\b", re.IGNORECASE
)

GENERIC_HEADINGS = r"(?m)^(introduction|conclusion|overview|key takeaways|final thoughts|summary)\s*$"

CODE_EXTENSIONS_HINT = re.compile(
    r"\b(def |class |function |public static void|#include|import java|"
    r"console\.log|System\.out\.println|<html|<!DOCTYPE)"
)


def _looks_like_code(text):
    return bool(CODE_EXTENSIONS_HINT.search(text))


def _level_from_score(score):
    if score >= 80:
        return "CRITICAL"
    if score >= 60:
        return "HIGH"
    if score >= 35:
        return "MEDIUM"
    return "LOW"


def _analyze_prose(text, words, sentences):

    score = 0
    signals = []

    lower = text.lower()

    # Signal 1: formulaic / boilerplate transition phrases. Even one or
    # two hits are meaningful in a short document -- score scales with
    # how many appear per 100 words rather than requiring a fixed count.
    hits = sum(lower.count(p) for p in FORMULAIC_PHRASES)
    if hits >= 1 and words:
        density = hits / (len(words) / 100)
        contribution = min(22, round(hits * 4 + density * 2))
        if contribution >= 4:
            score += contribution
            signals.append(f"Found {hits} formulaic transition/boilerplate phrase(s) (e.g. \"in conclusion\", \"as a result\", \"moreover\").")

    # Signal 2: sentence length CONSISTENCY. The absolute average length
    # doesn't matter much -- what's unusual is very low *relative*
    # variation (coefficient of variation) regardless of whether the
    # average is short or long. This is the actual signature of a lot of
    # AI-generated prose, which tends to produce evenly-paced sentences.
    if len(sentences) >= 6:
        lengths = [len(re.findall(r"\b\w+\b", s)) for s in sentences]
        avg = sum(lengths) / len(lengths)
        variance = sum((l - avg) ** 2 for l in lengths) / len(lengths)
        stdev = variance ** 0.5
        cv = (stdev / avg) if avg else 0

        if avg >= 8 and cv < 0.30:
            score += 16
            signals.append(f"Sentence length is unusually consistent throughout (avg {avg:.0f} words, relative variation {cv:.2f}).")
        elif avg >= 8 and cv < 0.42:
            score += 8
            signals.append(f"Sentence length varies less than typical unedited writing (avg {avg:.0f} words, relative variation {cv:.2f}).")

    # Signal 3: repeated sentence openings (template-like structure)
    starts = [" ".join(re.findall(r"\b\w+\b", s.lower())[:3]) for s in sentences if s]
    if starts and (len(starts) - len(set(starts))) >= 3:
        score += 12
        signals.append("Several sentences share repeated opening word patterns.")

    # Signal 4: vocabulary diversity (type-token ratio). Lowered the
    # sample-size floor and loosened the thresholds slightly -- technical
    # topics naturally reuse key terms, so even moderate repetition is
    # worth a small, explainable nudge rather than requiring an extreme
    # ratio before saying anything.
    if len(words) >= 100:
        lower_words = [w.lower() for w in words]
        ttr = len(set(lower_words)) / len(lower_words)
        if ttr < 0.40:
            score += 16
            signals.append(f"Low vocabulary diversity across the document (unique-word ratio {ttr:.2f}).")
        elif ttr < 0.52:
            score += 8
            signals.append(f"Somewhat low vocabulary diversity (unique-word ratio {ttr:.2f}).")

    # Signal 5: generic template-style headings
    heading_hits = len(re.findall(GENERIC_HEADINGS, lower))
    if heading_hits >= 2:
        score += 8
        signals.append("Contains multiple generic, template-style section headings.")

    # Signal 6: a formulaic "wrap-up" opener (In conclusion / In summary /
    # Overall,) -- common in default AI-generated essays and assignments,
    # so even a single instance is worth a modest, explainable signal.
    if any(lower.count(o) for o in CONCLUSION_OPENERS):
        score += 8
        signals.append("Closes with a formulaic summary opener (e.g. \"In conclusion\").")

    # Signal 7: comma-separated listing pattern ("...including X, Y, and
    # Z" / "...such as A, B, or C") -- a stylistic habit common in
    # AI-generated explanatory writing.
    listing_hits = len(LISTING_PATTERN.findall(text))
    if listing_hits >= 2:
        score += 10
        signals.append(f"Uses a comma-separated listing pattern (\"including/such as ...\") {listing_hits} times.")

    # Signal 8: paragraph length uniformity -- AI-generated essays often
    # produce evenly-sized paragraphs, unlike most unedited student
    # writing where paragraph length varies a lot.
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if len(p.strip()) > 20]
    if len(paragraphs) >= 4:
        plens = [len(re.findall(r"\b\w+\b", p)) for p in paragraphs]
        pavg = sum(plens) / len(plens)
        pvar = sum((l - pavg) ** 2 for l in plens) / len(plens)
        pcv = (pvar ** 0.5 / pavg) if pavg else 0
        if pcv < 0.25:
            score += 10
            signals.append(f"Paragraphs are unusually uniform in length ({len(paragraphs)} paragraphs, relative variation {pcv:.2f}).")

    if len(words) < 60:
        signals.append("Limited extracted text -- treat this indicator with extra caution.")

    return score, signals


def _analyze_code(text):

    score = 0
    signals = []

    lines = [l for l in text.splitlines() if l.strip()]
    comment_lines = [l for l in lines if l.strip().startswith(("#", "//", "/*", "*"))]

    # Signal 1: comment density
    if lines:
        ratio = len(comment_lines) / len(lines)
        if ratio > 0.30:
            score += 18
            signals.append(f"Unusually high comment density ({ratio:.0%} of lines) for typical student code.")

    # Signal 2: highly uniform indentation / line length (templated feel)
    lengths = [len(l) for l in lines]
    if len(lengths) >= 15:
        avg = sum(lengths) / len(lengths)
        variance = sum((l - avg) ** 2 for l in lengths) / len(lengths)
        stdev = variance ** 0.5
        if stdev < 6:
            score += 12
            signals.append("Line lengths are unusually uniform across the file -- a weak style signal.")

    # Signal 3: descriptive/verbose naming (identifiers longer than typical
    # quick student code, combined with docstrings)
    identifiers = re.findall(r"\b[a-zA-Z_][a-zA-Z0-9_]{2,}\b", text)
    if identifiers:
        long_ids = [i for i in identifiers if len(i) >= 10]
        if len(long_ids) / max(len(identifiers), 1) > 0.15:
            score += 10
            signals.append("Many long, highly descriptive identifier names.")

    if '"""' in text or "'''" in text:
        score += 10
        signals.append("Uses docstrings, less common in quick student submissions.")

    # Signal 4: boilerplate main-guard / example-usage comments
    boilerplate_hits = len(re.findall(
        r"#\s*(step \d|initialize|example usage|edge case|handle)", text, re.IGNORECASE
    ))
    if boilerplate_hits:
        score += min(18, boilerplate_hits * 6)
        signals.append("Contains comment phrasing typical of AI-assistant boilerplate.")

    if len(lines) < 8:
        signals.append("Very little code to analyze -- treat this indicator with extra caution.")

    return score, signals


def analyze_text(text):
    """Analyze extracted text (prose or code) and return an explainable
    AI-assistance indicator: {"score", "level", "signals"}.
    """

    text = text or ""
    words = re.findall(r"\b\w+\b", text)
    sentences = [s.strip() for s in re.split(r"[.!?]+", text) if len(s.strip()) > 10]

    if _looks_like_code(text):
        score, signals = _analyze_code(text)
    else:
        score, signals = _analyze_prose(text, words, sentences)

    score = max(0, min(round(score, 1), 100))
    level = _level_from_score(score)

    if not signals:
        signals.append("No strong AI-assistance indicators were detected by this heuristic.")

    signals.append(
        "Automated indicator only: AI use cannot be proven from writing/coding "
        "style alone. Review drafts, version history, and viva/oral evidence "
        "before making any academic decision."
    )

    return {"score": score, "level": level, "signals": signals}
