# How it is built

One Python program with a web page as its face. It has four dependencies: FastAPI,
Uvicorn, Pydantic and the Prometheus client. The page is plain HTML, CSS and
JavaScript, served as it is, so there is nothing to build.

```
 browser ──> app.py ──> api/v1 ──> service.py ──> engine.py ──> blocks.py
              │                      │ clock          │            │
           security.py               └─ schedule.py   │            ├─ net.py
                                                      │            ├─ sheets.py
                                                      │            └─ values.py
                                              storage.py (SQLite)
```

| File | What it does |
|---|---|
| `__main__.py` | Starts the app on a free port and opens the browser |
| `config.py` | Settings, read from the environment |
| `app.py` | Puts the web app together, and answers `/health`, `/readyz`, `/status` and `/metrics` |
| `security.py` | Decides who may come in, and adds protective headers |
| `service.py` | The clock: starts automations on time, when a file arrives or when something is sent |
| `schedule.py` | Works out the next time, in the computer's own time zone |
| `engine.py` | Runs the steps one after the other, with retries, and writes down each result |
| `blocks.py` | The steps and starters: their forms, checks and work |
| `recipes.py` | The ready-made automations, and matching plain words to them |
| `values.py` | Fills in results from earlier steps, reads numbers and dates, does sums |
| `sheets.py` | Reads Excel and CSV files |
| `net.py` | Opens web addresses safely |
| `storage.py` | Everything that is saved |
| `web/` | The page |

## Rules the code keeps

- **Nothing is invented.** The page shows only what was saved or checked. `/status`
  tests the database, the clock and the files folder each time it is asked.
- **One process.** The clock and the database file belong to one running copy. Never
  start two copies on the same data.
- **A failed run changes no memory.** What a step remembers, such as the last version
  of a page, is saved only when the run did not fail, so a change is never missed.
- **A practice run has no effects.** Steps that send, save or make files only say what
  they would do.
- **Private addresses are blocked** unless the owner allows them. `net.py` checks the
  address it really connects to, also after each redirect.
- **Other websites can't press buttons.** Requests that change something need the
  `X-ZQ-Request` header and the app's own origin.
- **Sums are not code.** `values.py` reads them with its own small reader and never
  uses `eval`.

## Adding a kind of step

Write a function that takes the step's context and its settings and returns its
results, then add a block with its fields and outputs in `blocks.py`. The page draws
the form by itself. Give it an icon in `web/ui.js` and a test in `tests/test_steps.py`.

## Vercel

Vercel can't keep a program running or keep its files, so there the app is a locked
page that explains how to get it. The `VERCEL` variable that Vercel sets turns this on.
