"""Create Word documents and posters in ~/Argus/out. Existing files are never overwritten."""
from __future__ import annotations

import html
import json
import re
import time
from pathlib import Path
from typing import Any, TYPE_CHECKING

from argus import config
from argus.registry import Result, Tool
from argus.tools.files import short, size

if TYPE_CHECKING:
    from argus.session import Session


def free_path(name: str, suffix: str) -> Path:
    """A file name that is not used yet: cats.docx, then cats-2.docx, and so on."""
    stem = re.sub(r"\.(docx?|png|pdf)$", "", name.strip(), flags=re.I)
    stem = re.sub(r"[^\w -]+", "", stem).strip().replace(" ", "-").lower()[:60] or "untitled"
    config.OUT_DIR.mkdir(parents=True, exist_ok=True)
    for number in range(1, 1000):
        path = config.OUT_DIR / (f"{stem}{suffix}" if number == 1 else f"{stem}-{number}{suffix}")
        if not path.exists() and not (suffix == ".png" and path.with_suffix(".pdf").exists()):
            return path
    raise OSError("no free file name")


def show_card(session: "Session", path: Path, message: str) -> None:
    session.token(message)
    session.show("created", name=path.name, path=str(path), folder=short(path.parent) + "/",
                 size=size(path.stat().st_size), kind=path.suffix[1:])


def create_document(session: "Session", args: dict[str, Any]) -> Result:
    import docx
    text = session.client.complete([
        {"role": "system", "content": "Write the document the user asks for. Line 1 is the title. Then write paragraphs "
         "separated by blank lines. Start a section heading with '## '. No other Markdown and no comments about the task."},
        {"role": "user", "content": args["instructions"]}], temperature=0.7, max_tokens=2500, stop=session.stop_token)
    blocks = [b.strip() for b in re.split(r"\n\s*\n|\n(?=## )", text.strip()) if b.strip()]
    title = re.sub(r"^#+\s*|\*\*", "", blocks[0].split("\n")[0])
    document = docx.Document()
    document.add_heading(title, 0)
    for block in ["\n".join(blocks[0].split("\n")[1:]), *blocks[1:]]:
        if block.startswith("#"):
            heading, _, rest = block.partition("\n")
            document.add_heading(heading.lstrip("# "), 1)
            block = rest
        if block.strip():
            document.add_paragraph(block.replace("**", "").strip())
    path = free_path(args["name"], ".docx")
    document.save(str(path))
    count = len(text.split())
    show_card(session, path, f"done. {count} words, saved to {short(path.parent)}.")
    return Result(f"created {short(path)} with {count} words.", final=True)


POSTER = """<!doctype html><meta charset="utf-8"><style>
@page {{ size: 1080px 1440px; margin: 0 }}
* {{ box-sizing: border-box; margin: 0 }}
body {{ width: 1080px; height: 1440px; background: #000; color: #fff; padding: 84px; display: flex; flex-direction: column;
  font-family: "JetBrainsMono Nerd Font", "JetBrains Mono", monospace; -webkit-print-color-adjust: exact }}
h1 {{ font-size: {headline_size}px; line-height: 1.04; font-weight: 700; letter-spacing: -2px; overflow-wrap: break-word }}
.sub {{ font-size: 34px; line-height: 1.4; margin-top: 36px }}
ul {{ list-style: none; padding: 0; margin-top: auto }}
li {{ font-size: 31px; line-height: 1.35; padding: 24px 0; border-top: 2px solid #fff }}
.foot {{ background: #fff; color: #000; font-size: 29px; font-weight: 700; padding: 24px 28px; margin-top: 26px }}
</style><h1>{headline}</h1><div class="sub">{subtitle}</div><ul>{points}</ul><div class="foot">{footer}</div>"""


def create_poster(session: "Session", args: dict[str, Any]) -> Result:
    from argus import browser
    text = {"type": "string"}
    schema = {"type": "object", "required": ["headline", "subtitle", "points", "footer"], "properties": {
        "headline": text, "subtitle": text, "footer": text,
        "points": {"type": "array", "minItems": 2, "maxItems": 4, "items": text}}}
    raw = session.client.complete([
        {"role": "system", "content": "Write the text of a poster. headline: at most 6 words. subtitle: one sentence. "
         "points: 2 to 4 short lines. footer: date, place or call to action. Use only facts from the request; do not invent "
         "dates, places, names or prices."}, {"role": "user", "content": args["instructions"]}],
        schema=schema, temperature=0.6, max_tokens=500, stop=session.stop_token)
    copy = json.loads(raw)
    page_html = POSTER.format(headline=html.escape(copy["headline"]), subtitle=html.escape(copy["subtitle"]),
                              footer=html.escape(copy["footer"]),
                              headline_size=120 if len(copy["headline"]) < 26 else 88,
                              points="".join(f"<li>{html.escape(p)}</li>" for p in copy["points"]))
    path = free_path(args["name"], ".png")

    async def job(context: Any) -> None:
        page = await context.new_page()
        await page.set_viewport_size({"width": 1080, "height": 1440})
        await page.set_content(page_html)
        await page.screenshot(path=str(path))
        await page.pdf(path=str(path.with_suffix(".pdf")), prefer_css_page_size=True, print_background=True)
    browser.run(job, session.stop_token)
    show_card(session, path, f"done. saved {path.name} and {path.with_suffix('.pdf').name} to {short(path.parent)}.")
    return Result(f"created {short(path)} and {short(path.with_suffix('.pdf'))}.", final=True)


TOOLS = [Tool("create_document", "write a text (essay, letter, report, story) and save it as a Word document",
              {"name": {"type": "string", "description": "short file name"},
               "instructions": {"type": "string", "description": "what to write"}}, "files", create_document),
         Tool("create_poster", "design a poster or flyer and save it as PNG and PDF",
              {"name": {"type": "string", "description": "short file name"},
               "instructions": {"type": "string", "description": "everything the poster must say"}}, "files", create_poster)]
