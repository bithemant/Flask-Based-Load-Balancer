# Flask-Based Load Balancer

A small HTTP load balancer built with Flask that distributes incoming requests across three backend servers using round-robin routing — a hands-on demo of how traffic distribution works in distributed systems.

## What it does

Three Flask backend servers run on ports 5001, 5002 and 5003. The load balancer listens on port 8080 and forwards each incoming request to the next backend in turn (round robin), so traffic is spread evenly. The response tells you which server handled your request. The balancer also serves a playable Minesweeper game at `/game`.

## How it works

1. Your browser (or `curl`) hits the balancer at `http://127.0.0.1:8080/`.
2. `pick_server()` in `load_balancer.py` takes the next backend in turn (`counter % len(servers)`). A `threading.Lock` guards the counter so concurrent requests can't pick the same slot twice, and the chosen server's `active` count goes up by one.
3. The balancer forwards your request — method, headers, body and query parameters — to that backend with a 10-second timeout, then prefixes the backend's reply with `You are served by Server N` so you can watch the rotation. Hop-by-hop headers (`Host`, `Connection`, `Transfer-Encoding`, `Content-Length` and the like, plus any header named in `Connection`) are not forwarded, because they describe the client-to-balancer connection rather than the balancer-to-backend one; `requests` computes a fresh `Content-Length` for the body it sends.
4. The server's `active` count is decremented in a `finally` block, so it drops back even if the upstream request fails.
5. `/game` never reaches a backend: the balancer serves the Minesweeper game itself from inline HTML/JavaScript (8x8 board, 10 mines, click to reveal, right-click to flag, with a live timer).

## Features

- Round-robin request distribution across 3 backend servers
- Thread-safe server selection (a lock guards the shared counter)
- Active-connection tracking per server
- Proxies GET, POST, PUT, PATCH and DELETE requests, including query parameters and request bodies
- 10-second timeout on upstream requests
- Returns a 503 response when no backend server is available
- Each proxied response is prefixed with the name of the server that handled it, so you can watch the rotation
- Built-in Minesweeper game at `/game` (8×8 board, 10 mines, click to reveal, right-click to flag)

## Tech stack

- Python
- Flask — backend servers and the load balancer itself
- `requests` — forwarding requests to backends
- `threading` — lock for thread-safe round-robin selection

## How to run

Install the dependencies first:

```bash
pip install -r requirements.txt
```

Start the three backend servers (each in its own terminal):

```bash
python backend.py --port 5001 --name "Server 1"
python backend.py --port 5002 --name "Server 2"
python backend.py --port 5003 --name "Server 3"
```

Then start the load balancer:

```bash
python load_balancer.py
```

Open http://127.0.0.1:8080/ in your browser. Refresh a few times and watch the "You are served by Server 1 / 2 / 3" line rotate. Open http://127.0.0.1:8080/game to play Minesweeper.

To expose it publicly (optional):

```bash
ngrok http 8080
```

## Try it

With all three backends and the balancer running, hit the balancer three times in a row:

```bash
curl http://127.0.0.1:8080/
curl http://127.0.0.1:8080/
curl http://127.0.0.1:8080/
```

Each reply starts with `You are served by Server 1`, then `Server 2`, then `Server 3`, followed by that backend's own greeting (`Welcome! 🎉 You are on Server N`). A fourth request wraps back around to Server 1.

## Non-GET and query-string requests

The balancer forwards the method, query parameters and request bodies for GET, POST, PUT, PATCH and DELETE, but the demo backends do not use either — `backend.py` defines only a `GET /` route that returns its greeting. Two results worth knowing before you test with anything other than a plain GET:

```bash
curl "http://127.0.0.1:8080/?name=hemant"
```

The query string is forwarded to the chosen backend and ignored there, so you get the usual `You are served by Server N` prefix and greeting with HTTP 200 — and the request still advances the round-robin rotation, exactly like a plain GET. Repeated keys are forwarded with every value intact, so `curl "http://127.0.0.1:8080/?a=1&a=2"` reaches the backend as `?a=1&a=2`, not just `?a=1`.

Encoded characters in the path itself are preserved too: `curl "http://127.0.0.1:8080/a%23b"` is proxied as the path `/a%23b`, not truncated to `/a` — the balancer re-quotes the decoded path before forwarding, so a literal `#` or `?` in a path segment cannot act as a fragment or query delimiter.

```bash
curl -X POST -d "hello=world" http://127.0.0.1:8080/
```

The balancer accepts and proxies the POST (body included) to the next backend, but that backend's `/` route only allows GET, so it answers with Flask's `405 Method Not Allowed` page. The balancer prefixes that page with `You are served by Server N` and preserves the 405 status code, so a 405 here means the request reached a backend — it is not a balancer error. To make POSTs succeed, a backend would need a route that accepts POST (for example `@app.route("/", methods=["GET", "POST"])` in `backend.py`). The same applies to PUT, PATCH and DELETE: the balancer now forwards them instead of answering 405 itself, so against the demo backends you get the backend's prefixed 405, and against a backend that defines those methods the request goes through with its body intact.

## Endpoints

- `GET /` — proxied to the next backend in turn. The reply is prefixed with `👉 You are served by Server N 👈`, followed by that backend's greeting (`Welcome! 🎉 You are on Server N`).
- `GET`, `POST`, `PUT`, `PATCH` or `DELETE /<path>` — any other path is proxied the same way, with the method, headers (except hop-by-hop ones such as `Host` and `Transfer-Encoding`), body and query parameters forwarded. Methods outside that list get a 405 from Flask.
- `GET /game` — the Minesweeper game, served directly by the balancer and never sent to a backend. Other methods on `/game` get a 405 from the balancer itself. Only the exact `/game` path does this: a path that merely starts with `game`, such as `/games`, is proxied to a backend like any other path (and, since the backends define no such route, comes back as that backend's prefixed 404 page).

Redirects are passed through, not followed: if a backend answers with a `3xx`, the balancer returns that status and its `Location` header to the client (along with the backend's other response headers, such as `Content-Type` and `Set-Cookie`), instead of following the redirect itself. The demo backends never redirect, so this only matters once a backend route does. If a backend sets several cookies, each `Set-Cookie` is forwarded as its own header rather than merged into one comma-joined value, so browsers parse every cookie correctly.

Note: the backends only define the `/` route, so proxying any other path returns that backend's 404 page — still prefixed with the server name, and with the backend's status code preserved.

## Playing Minesweeper

Open http://127.0.0.1:8080/game — no backend needs to be running, because the balancer serves the game itself. The board is 8×8 with 10 mines placed at random, and the timer starts as soon as the page loads.

- Left-click a cell to reveal it. A number tells you how many of the eight neighbouring cells hide a mine.
- Revealing a cell with no neighbouring mines automatically reveals the cells around it, so empty areas open up in one click.
- Right-click a cell to flag it as a suspected mine; right-click again to remove the flag. The `Mines:` counter at the top shows 10 minus the number of flags placed.
- Flagged and already-revealed cells ignore left-clicks, so a flag protects a cell from an accidental reveal.
- Clicking a mine shows a `💥 Boom! Game Over!` alert and immediately starts a fresh board with the timer reset — there is no separate restart button, and reloading the page also deals a new board.
- There is no win detection: revealing every safe cell shows no victory message, so a finished board simply stays on screen until you reload for a new game.

## Configuration

The backends live in the `servers` list at the top of `load_balancer.py` — three entries pointing at ports 5001, 5002 and 5003. To add a backend, add one entry and start it the same way:

```python
{"name": "Server 4", "url": "http://127.0.0.1:5004", "active": 0}
```

```bash
python backend.py --port 5004 --name "Server 4"
```

The round robin uses `counter % len(servers)`, so a new entry is picked up automatically — no other change is needed. The balancer itself always listens on port 8080 (`app.run(port=8080)` at the bottom of `load_balancer.py`); change that line to move it.

## Testing failover

You can watch the dead-backend handling without changing any code:

1. Start all three backends and the balancer as above, then run `curl http://127.0.0.1:8080/` a few times to confirm the `You are served by Server N` line rotates through Server 1, 2 and 3.
2. Stop one backend (for example the Server 2 terminal, with Ctrl+C) and keep curling. Requests whose turn lands on the stopped server are retried on the next server in turn, so every reply still succeeds — you will simply never see `You are served by Server 2` until it is restarted.
3. Stop the remaining backends and curl once more. With every backend down, the balancer tries each server once and then returns HTTP 503 with the body `⚠️ No servers available. Try again later.`
4. Restart any one backend and curl again — requests succeed straight away, with no balancer restart needed, because each request tries the servers afresh.

## Troubleshooting

- `Connection refused` on port 8080 — the balancer isn't running yet; start it with `python load_balancer.py`.
- A `503` ("No servers available") response — all three backends are down. A single dead backend is skipped automatically and the next server in turn is tried, so check that at least one backend is running.
- `Address already in use` — port 8080 (or 5001-5003) is taken by another process; stop it or use a free port.

## Known limitations

- Strict round robin only: each server's `active` count is tracked (raised in `pick_server()`, lowered in a `finally` block) but never influences routing — there is no least-connections behaviour.
- No health checks: a dead backend is only discovered when a request to it fails. That request is retried on the next server in turn, and a `503` is returned only when every backend is down.
- Only GET, POST, PUT, PATCH and DELETE requests are proxied (plus Flask's automatic HEAD/OPTIONS).
- The balancer runs on Flask's built-in development server (`app.run(port=8080)`), so this is a demo, not a production setup. Backends bind `0.0.0.0`; the balancer binds `127.0.0.1` by default.

## Project structure

```
Flask-Based-Load-Balancer/
├── load_balancer.py   # Round-robin proxy on port 8080, plus the Minesweeper game at /game
├── backend.py         # Simple backend server; takes --port and --name arguments
├── requirements.txt   # Flask and requests
└── README.md          # This file
```
