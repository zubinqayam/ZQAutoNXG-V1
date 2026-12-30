# Instructions for AI assistants

ZQAutoNXG runs everyday automations on a person's own computer. The people who use it
don't work with computers, so the program has to be plain, honest and hard to break.

Read `docs/ARCHITECTURE.md` first. It says what each file does and which rules the code
keeps. Pages in `docs/archive` describe earlier plans, not the program.

## Rules

- Python 3.11 or newer, with type hints. Four dependencies. Don't add one without a strong
  reason, and use the standard library first.
- The page in `zqautonxg/web` is plain JavaScript with no build step. Build elements with
  `h()` from `ui.js`. Never use `innerHTML`, inline scripts or anything from another site.
- Never show invented data, a pretend status or a feature that does not work.
- Every page that shows a result uses `outputBar()` for Copy, Send and Read aloud. Reading
  aloud uses the browser's built-in voice, never a voice service.
- Words on the page are short and everyday. Say what went wrong and what to do about it.
- Every request to the web goes through `net.py`, which blocks private addresses.
- A step that has effects must do nothing in a practice run.
- Secrets never go into the repository, the activity record or an exported automation.
- File names must work on Windows.

## Checking your work

```bash
pip install -r requirements-dev.txt
python -m pytest
ZQ_DATA_DIR=/tmp/zq python -m zqautonxg
```

Add tests to `tests/`. They start the real app and a real small website.
