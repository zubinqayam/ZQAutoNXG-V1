# API

Everything the page does goes through this API. While the app runs, `/docs` lists every
address with its fields and lets you try them.

## Getting in

On the computer it runs on, the app needs no code. When it runs with `ZQ_ACCESS_CODE`,
send the code once and keep the cookie that comes back:

```bash
curl -c jar -H 'X-ZQ-Request: 1' -H 'Content-Type: application/json' \
  -d '{"code": "..."}' http://localhost:8000/api/v1/session
curl -b jar http://localhost:8000/api/v1/workflows
```

Every request that changes something needs the header `X-ZQ-Request: 1`. It stops other
websites from pressing buttons in the app.

## An automation

```json
{
  "name": "Morning check",
  "trigger": {"type": "schedule", "config": {"every": "day", "time": "08:00"}},
  "steps": [
    {"id": "check", "type": "site_check", "config": {"url": "https://example.com"}},
    {"id": "tell", "type": "notify", "config": {"title": "Is the site working? {{check.working}}"}}
  ]
}
```

`{{step.output}}` puts in a result of an earlier step. `GET /api/v1/catalogue` lists every
starter and step with its fields, choices and outputs.

## Addresses

All of these start with `/api/v1`.

| Address | What it does |
|---|---|
| `GET /catalogue` | Starters, steps and ready-made automations |
| `POST /suggest` | Matches plain words to a ready-made automation |
| `GET, POST /workflows` | List, make |
| `GET, PUT, DELETE /workflows/{id}` | Read, change, delete |
| `POST /workflows/{id}/on`, `/off` | Turn on or off |
| `POST /workflows/{id}/run` | Run now. `{"practice": true}` for a practice run |
| `POST /workflows/{id}/copy` | Make a copy |
| `GET /workflows/{id}/export` | A file to share, without links and keys |
| `GET /workflows/{id}/versions` | Earlier versions. `POST .../{version}/restore` brings one back |
| `GET /runs`, `GET /runs/{id}` | Runs, and one run with each step |
| `POST /runs/{id}/cancel` | Stop a run |
| `POST /hooks/{token}` | The private link that starts an automation. JSON or a web form |
| `GET /inbox` | Messages. `POST /inbox/read` marks all as read |
| `GET /lists`, `GET /lists/rows?name=` | Saved lists and their rows |
| `GET /files`, `PUT, GET, DELETE /files/{name}` | Files |
| `GET /logs/history` | What the app has done |
| `GET, PUT /settings` | Settings. The email password is never given back |
| `GET /overview` | The figures on the home page |

Outside `/api/v1`: `/health`, `/readyz`, `/version`, `/status` and `/metrics`.
