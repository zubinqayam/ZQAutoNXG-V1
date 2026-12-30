# Running it on a server

Do this to use the app from several devices, to keep automations running when your own
computer is off, or to let a website's form send to it.

## Before you start

- **Access code.** Everyone has to enter it. The app refuses to answer other devices
  without one. Make it long and hard to guess.
- **HTTPS.** Put the app behind a web server that provides it, such as Caddy or nginx.
  Without HTTPS, the access code can be read on the way.
- **One copy.** Run one copy per data folder.

## With Docker

```bash
cp .env.example .env     # then set ZQ_ACCESS_CODE and TZ in it
docker compose up -d
```

The app answers on `http://localhost:8000`, on that machine only. Set `ZQ_BIND=0.0.0.0`
in `.env` to let the network in. Data is kept in the `zq_data` volume.

`docker compose --profile monitoring up -d` also starts Prometheus and Grafana, on
`http://localhost:3001`. Set `GRAFANA_ADMIN_PASSWORD` first. Dashboards are yours to add.

## With Kubernetes

```bash
helm install automations ./charts/zqautonxg \
  --set accessCode='...' --set timeZone=Asia/Muscat
```

The chart runs one copy with its own storage. For a second team, install it a second
time under another name. Every setting is explained in
[`values.yaml`](../charts/zqautonxg/values.yaml).

## Without either

```bash
ZQ_ACCESS_CODE='...' python3 start.py --host 0.0.0.0 --no-browser
```

## Settings

| Variable | Meaning | If you leave it out |
|---|---|---|
| `ZQ_ACCESS_CODE` | The code everyone has to enter | Only this computer is answered |
| `ZQ_DATA_DIR` | Where data is kept | `ZQAutoNXG` in your user folder |
| `HOST`, `PORT` | Where the app answers | `127.0.0.1`, `8000` |
| `TZ` | The time zone of set times | The computer's own |
| `ZQ_NO_BROWSER` | Set it to stop the browser from opening | The browser opens |
| `LOG_LEVEL` | How much the program writes in its window | `WARNING` |

## Watching over it

- `/readyz` says whether the app can work. `/status` gives the detail.
- `/metrics` has numbers for Prometheus: runs by result, automations that are on, and
  whether the clock is running. It needs no access code and names no automation.

## Backup

Stop the app, then copy the data folder or volume.
