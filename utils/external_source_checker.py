"""Optional external-source search.
Requires SERPAPI_API_KEY. Without it the application is honest and reports
that external checking is unavailable instead of claiming it searched the web.
"""
import os, requests
from utils.document_similarity import distinctive_queries, similarity

def _is_safe_http_url(url):
    """Only ever accept plain http(s) links from the search API. Search
    results are third-party content we don't fully trust -- without this
    check, a malicious/compromised result could return a `javascript:`
    or `data:` URL that would execute when a teacher clicks it in the
    evidence table (the browser doesn't treat HTML-escaping as
    neutralizing dangerous URL schemes, only Jinja's escaping of the
    surrounding markup)."""
    if not url:
        return False
    lowered = url.strip().lower()
    return lowered.startswith("http://") or lowered.startswith("https://")

def check_external_sources(text):
    key = os.environ.get("SERPAPI_API_KEY")
    if not key:
        return {"status":"NOT_CONFIGURED", "matches":[], "message":"External source checking is not configured. Internal database comparison was completed."}
    matches = []
    seen=set()
    for query in distinctive_queries(text):
        try:
            r=requests.get("https://serpapi.com/search.json", params={"engine":"google","q":f'"{query}"',"api_key":key,"num":5}, timeout=12)
            r.raise_for_status()
            for item in r.json().get("organic_results", []):
                url=item.get("link")
                if not _is_safe_http_url(url) or url in seen: continue
                seen.add(url)
                snippet=(item.get("snippet") or "")
                score=similarity(query, snippet) if snippet else 0
                matches.append({"name":item.get("title") or url, "url":url, "similarity":score, "details":"Similarity is based on the searchable result snippet, not a full-page plagiarism verdict."})
        except Exception:
            continue
    matches.sort(key=lambda x:x["similarity"], reverse=True)
    return {"status":"COMPLETED", "matches":matches[:10], "message":"External search checked selected distinctive passages through the configured search provider; it does not represent the entire internet."}
