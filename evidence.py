"""Free scholarly discovery and bounded, public-address-only source retrieval.

Discovery metadata is never treated as full-text evidence. No calls occur on import.
"""
import hashlib
import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import subprocess
import tempfile
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode, urljoin, urlsplit

MAX_BYTES = 8_000_000


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def fetch(url):
    """Pin the validated address to the connection, including each redirect."""
    for _ in range(5):
        parsed = urlsplit(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("Only public HTTP(S) source URLs are supported")
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        if port not in (80, 443):
            raise ValueError("Source URL uses an unsupported port")
        addresses = socket.getaddrinfo(parsed.hostname, port, type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
            raise ValueError("Source URL must resolve exclusively to public addresses")
        connection = http.client.HTTPConnection(parsed.hostname, port, timeout=15)
        try:
            sock = socket.create_connection((addresses[0][4][0], port), timeout=15)
            connection.sock = sock
            if parsed.scheme == "https":
                connection.sock = ssl.create_default_context().wrap_socket(sock, server_hostname=parsed.hostname)
            path = parsed.path or "/"
            if parsed.query:
                path += "?" + parsed.query
            connection.request("GET", path, headers={"User-Agent": "DPR-Workspace/0.3", "Accept-Encoding": "identity"})
            response = connection.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                location = response.getheader("Location")
                if not location:
                    raise ValueError("Redirect has no destination")
                url = urljoin(url, location)
                continue
            if response.status != 200:
                raise ValueError(f"Source unavailable (HTTP {response.status})")
            if int(response.getheader("Content-Length", "0")) > MAX_BYTES:
                raise ValueError("Source exceeds 8 MB")
            chunks, size, started = [], 0, time.monotonic()
            while True:
                chunk = response.read1(min(65536, MAX_BYTES + 1 - size))
                if not chunk:
                    break
                chunks.append(chunk)
                size += len(chunk)
                if size > MAX_BYTES or time.monotonic() - started > 20:
                    raise ValueError("Source exceeds download budget")
            return b"".join(chunks), response.getheader("Content-Type", ""), url
        finally:
            connection.close()
    raise ValueError("Too many source redirects")


class PlainText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts, self.hidden = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self.hidden += 1
        if tag in ("p", "div", "br", "section", "h1", "h2", "h3", "li"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def pdftotext_path():
    return os.environ.get("DPR_PDFTOTEXT") or "pdftotext"


def extract(raw, content_type):
    if raw.startswith(b"%PDF"):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.pdf"
            path.write_bytes(raw)
            result = subprocess.run([pdftotext_path(), "-layout", str(path), "-"], capture_output=True, text=True, timeout=20)
            if result.returncode:
                raise ValueError("PDF extraction failed")
            text = result.stdout
    elif "html" in content_type:
        parser = PlainText()
        parser.feed(raw.decode("utf-8", errors="replace"))
        text = "\n".join(line.strip() for line in "".join(parser.parts).splitlines() if line.strip())
    elif content_type.startswith("text/plain"):
        text = raw.decode("utf-8", errors="replace")
    else:
        raise ValueError("Source is not accessible HTML, PDF, or plain text")
    if len(text.strip()) < 80:
        raise ValueError("Source contains insufficient readable text")
    return text[:500000]


def discover(query):
    raw, _, _ = fetch("https://api.crossref.org/works?" + urlencode({"query.bibliographic": query[:500], "rows": 5}))
    items = json.loads(raw)["message"]["items"]
    result = []
    for item in items:
        links = [link["URL"] for link in item.get("link", []) if isinstance(link.get("URL"), str)]
        url = links[0] if links else item.get("URL")
        if url:
            result.append({"title": (item.get("title") or ["Untitled source"])[0], "doi": item.get("DOI"), "url": url})
    return result


def retrieve(record):
    raw, content_type, url = fetch(record["url"])
    text = extract(raw, content_type)
    return dict(record, url=url, text=text, content_hash=digest(text), access_level="retrieved_text",
                retrieved_at=time.time(), at=time.time())


def passages(source):
    text = source.get("text", "")
    checksum = digest(text)
    return [{"id": checksum[:16] + ":" + str(i), "start": i, "end": min(i + 1600, len(text)),
             "text": text[i:i + 1600]} for i in range(0, len(text), 1400)]


def select(sources, query, selected_ids=()):
    terms = set(re.findall(r"\w{3,}", query.casefold()))
    ranked = []
    for source in sources:
        if source.get("access_level") == "metadata_only":
            continue
        for passage in passages(source):
            score = len(terms & set(re.findall(r"\w{3,}", passage["text"].casefold())))
            ranked.append((score + (2 if source["id"] in selected_ids else 0), source, passage))
    ranked.sort(key=lambda row: row[0], reverse=True)
    result, size = [], 0
    for _, source, passage in ranked:
        if size + len(passage["text"]) > 10000:
            continue
        result.append({"source_id": source["id"], "title": source["title"], "url": source.get("url"),
                       "doi": source.get("doi"), "retrieved_at": source.get("retrieved_at"),
                       "access_level": source.get("access_level", "uploaded_text"), **passage})
        size += len(passage["text"])
        if len(result) >= 8:
            break
    return result


def snapshot(sources):
    return digest(json.dumps(sorted((s["id"], digest(s.get("text", "")), s.get("access_level", "uploaded_text"),
                                    s.get("url", "")) for s in sources)))


SOURCE_REQUIRED_KINDS = ("factual", "observation", "interpretation")


def quote_matches(quote, text):
    """Accept PDF layout whitespace while preserving wording and punctuation."""
    if not isinstance(quote, str):
        return False
    normalized = " ".join(quote.split())
    return len(normalized) >= 12 and (quote in text or normalized in " ".join(text.split()))


def complete_passage_locators(proposal, supplied_passages):
    """Expand a bare offset or omitted locator when the supplied quote identifies one passage."""
    for claim in proposal.get("claims", []):
        for cite in claim.get("citations", []):
            locator = cite.get("passage_id")
            if locator not in (None, "") and (not isinstance(locator, str) or not re.fullmatch(r"[0-9]+", locator)):
                continue
            matches = {
                passage["id"] for passage in supplied_passages
                if passage["source_id"] == cite.get("source_id")
                and (not locator or str(passage.get("start")) == locator)
                and quote_matches(cite.get("quote"), passage["text"])
            }
            if len(matches) == 1:
                cite["passage_id"] = matches.pop()


def claim_issues(proposal, sources):
    """Structural provenance checks; entailment and omitted claims need panel review."""
    by_id = {s["id"]: s for s in sources}
    issues = []
    for index, claim in enumerate(proposal.get("claims", [])):
        kind = claim.get("kind", "factual")
        citations = claim.get("citations", [])
        reason = None
        if kind not in (*SOURCE_REQUIRED_KINDS, "hypothesis", "editorial", "prospective"):
            reason = "Classify this claim before approval"
        elif kind in SOURCE_REQUIRED_KINDS and not citations:
            reason = "Supply a source passage or remove/reframe this unsupported assertion"
        for cite in citations:
            source = by_id.get(cite.get("source_id"))
            quote = cite.get("quote")
            if not source or source.get("access_level") == "metadata_only":
                reason = "Citation lacks accessible source text"
            elif not quote_matches(quote, source.get("text", "")):
                reason = "Citation quotation was not found in the source"
            elif not any(p["id"] == cite.get("passage_id") and quote_matches(quote, p["text"]) for p in passages(source)):
                reason = "Citation must reference a matching stable source passage"
        if reason:
            issues.append({"claim": claim["text"], "claim_index": index, "text": reason})
    return issues
