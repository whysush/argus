"""Phase 7: documents and posters are real files, nothing is overwritten, and the file card opens them."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from argus.client import DaemonClient
from helpers import ask, start

OUT = Path(os.environ["ARGUS_OUT"])


def call(tool, name):
    return json.dumps({"tool": tool, "args": {"name": name, "instructions": "about cats"}})


DOCUMENT = json.dumps({"title": "Cats", "parts": [{"heading": "", "text": "First.\n\nSecond one."},
                                                  {"heading": "Sleep", "text": "They sleep."}]})
LONG = "Extraordinarily uncharacteristically long headline about responsibilities"


def test_document_has_title_headings_and_paragraphs():
    import docx
    daemon = start([call("create_document", "cats.docx"), DOCUMENT])
    assert "5 words" in ask("write about cats")["text"]
    paragraphs = [(p.style.name, p.text) for p in docx.Document(str(OUT / "cats.docx")).paragraphs]
    assert paragraphs == [("Title", "Cats"), ("Normal", "First."), ("Normal", "Second one."), ("Heading 1", "Sleep"),
                          ("Normal", "They sleep.")]
    assert daemon.session.state == "created" and daemon.session.data["name"] == "cats.docx"


def test_existing_files_are_kept_and_names_stay_in_the_folder():
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "keep.docx").write_text("mine")
    start([call("create_document", "keep"), DOCUMENT])
    ask("write it")
    assert (OUT / "keep.docx").read_text() == "mine" and (OUT / "keep-2.docx").exists()
    start([call("create_document", "../../escape"), DOCUMENT])
    ask("write it")
    assert (OUT / "escape.docx").exists()


@pytest.mark.parametrize("name,headline,points", [("short", "Cats", ["One", "Two"]), ("long", LONG, ["A long line " * 8] * 4)])
def test_poster_png_and_pdf_fill_one_page(name, headline, points):
    import subprocess
    from PIL import Image
    copy = {"headline": headline, "subtitle": "A <b>subtitle</b> & more", "points": points, "footer": "Friday 18:00"}
    start([call("create_poster", name), json.dumps(copy)])
    ask("make a poster")
    image = Image.open(OUT / f"{name}.png")
    assert image.size == (1080, 1440)
    grey = image.convert("L")
    assert grey.crop((1000, 0, 1080, 1440)).getextrema()[1] == 0  # Nothing runs into the right margin.
    assert grey.crop((0, 1360, 1080, 1440)).getextrema()[1] == 0  # Nothing runs off the bottom.
    text = subprocess.run(["pdftotext", str(OUT / f"{name}.pdf"), "-"], capture_output=True, text=True).stdout
    assert "<b>subtitle</b>" in text  # HTML in the text is shown as text.
    assert text.count("\f") == 1


def test_file_card_opens_and_reveals_the_file(monkeypatch):
    from argus.tools import files
    started = []
    monkeypatch.setattr(files.subprocess, "Popen", lambda command, **options: started.append(command))
    monkeypatch.setattr(files, "resolve", lambda path: Path(path))
    daemon = start([call("create_document", "card"), DOCUMENT])
    ask("write it")
    client = DaemonClient("test", 5)
    for command in ("open", "reveal"):
        client.send(cmd=command, path=daemon.session.data["path"])
    time.sleep(0.2)
    client.close()
    assert started[0] == ["xdg-open", str(OUT / "card.docx")] and "ShowItems" in " ".join(started[1])
