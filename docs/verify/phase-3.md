# Verify phase 3: open apps, find files

| Command | Expected | Failure looks like |
|---|---|---|
| `scripts/test.sh tests/test_phase3.py tests/test_download.py` | `PASS` twice, 10 passed each | `FAIL` and the traceback |
| `echo "hey dawg" > /tmp/note.txt; argus chat "find the file with the word 'dawg' in it in /tmp"` | `/tmp/note.txt` is listed. With the panel open, the file-search state shows the line with `dawg` inverted | no file found |
| `argus chat "open the calculator"` | the calculator starts | `no installed application matches` |
