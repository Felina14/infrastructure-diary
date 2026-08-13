"""The diary-book page — a tiny static journal of entries.

Renders a readable, self-contained HTML page (the screenshot artifact for the
article). Writes to a local file for offline runs, or uploads to S3 for the
deployed CloudFront page.
"""

from __future__ import annotations

import html
import os
from typing import Any, Optional

from ..models import Entry

_STYLE = """
:root { --ink:#2b2620; --paper:#f6f1e7; --rule:#e4dccb; --accent:#9c6b3f; }
* { box-sizing:border-box; }
body { margin:0; background:var(--paper); color:var(--ink);
  font-family:Georgia,'Iowan Old Style',serif; line-height:1.6; }
.wrap { max-width:44rem; margin:0 auto; padding:3rem 1.25rem 5rem; }
header h1 { font-size:2rem; margin:0 0 .25rem; letter-spacing:.01em; }
header p { margin:0 0 2.5rem; color:#7a6f5d; font-style:italic; }
.entry { padding:1.5rem 0; border-top:1px solid var(--rule); }
.entry:first-of-type { border-top:none; }
.date { font-size:.8rem; text-transform:uppercase; letter-spacing:.12em;
  color:var(--accent); margin:0 0 .5rem; }
.body { margin:0; font-size:1.075rem; }
.quiet .body { color:#8a8071; font-style:italic; }
@media (prefers-color-scheme: dark) {
  :root { --ink:#e7e0d2; --paper:#1b1813; --rule:#3a352b; --accent:#c99b6b; }
}
"""


def render_html(entries: list[Entry], title: str = "My Account's Diary") -> str:
    items = []
    # newest first reads best in a journal
    for e in reversed(entries):
        cls = "entry quiet" if e.quiet else "entry"
        items.append(
            f'<article class="{cls}">'
            f'<p class="date">{html.escape(e.date)}</p>'
            f'<p class="body">{html.escape(e.body)}</p>'
            f"</article>"
        )
    body = "\n".join(items) if items else "<p>No entries yet.</p>"
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        f"<title>{html.escape(title)}</title><style>{_STYLE}</style></head>"
        f"<body><div class='wrap'><header><h1>{html.escape(title)}</h1>"
        "<p>Every night, the account writes down what mattered.</p></header>"
        f"{body}</div></body></html>"
    )


def write_local(entries: list[Entry], path: str, title: str = "My Account's Diary") -> str:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(render_html(entries, title))
    return path


def upload_s3(
    entries: list[Entry],
    bucket: str,
    key: str = "index.html",
    s3_client: Any = None,
    title: str = "My Account's Diary",
) -> None:
    s3 = s3_client
    if s3 is None:
        from ..aws import client

        s3 = client("s3")
    s3.put_object(
        Bucket=bucket,
        Key=key,
        Body=render_html(entries, title).encode("utf-8"),
        ContentType="text/html; charset=utf-8",
    )


def publish(entries: list[Entry], config_enabled: bool = True) -> Optional[str]:
    """Publish per environment. Returns the local path when written locally."""
    if not config_enabled:
        return None
    bucket = os.environ.get("DIARY_BUCKET")
    if bucket:
        upload_s3(entries, bucket, os.environ.get("DIARY_PAGE_KEY", "index.html"))
        return None
    path = os.environ.get(
        "DIARY_PAGE_PATH", os.path.join(os.getcwd(), ".diary", "diary-book.html")
    )
    return write_local(entries, path)
