from flask import Flask, request, Response
import requests
import threading
from urllib.parse import quote

app = Flask(__name__)

# 3 backend servers
servers = [
    {"name": "Server 1", "url": "http://127.0.0.1:5001", "active": 0},
    {"name": "Server 2", "url": "http://127.0.0.1:5002", "active": 0},
    {"name": "Server 3", "url": "http://127.0.0.1:5003", "active": 0},
]

LOCK = threading.Lock()
counter = 0  # for round robin

def pick_server():
    global counter
    with LOCK:
        srv = servers[counter % len(servers)]
        counter += 1
        srv["active"] += 1
        return srv

# Serve Minesweeper game
@app.route("/game")
def game():
    html = '''
    <!DOCTYPE html>
    <html>
    <head>
        <title>Professional Minesweeper</title>
        <style>
            body { font-family: Arial; text-align: center; background:#f0f2f5; }
            h1 { color:#333; }
            #game-container { display:inline-block; padding:20px; background:white; border-radius:10px; box-shadow:0 0 15px rgba(0,0,0,0.2); }
            table { border-collapse: collapse; margin:auto; }
            td { width:35px; height:35px; border:1px solid #999; text-align:center; vertical-align: middle; font-weight:bold; font-size:18px; cursor:pointer; user-select:none; }
            td.revealed { background:#ddd; cursor:default; }
            td.flag { background:#ffeb3b; color:red; }
            #info { margin:10px; font-size:16px; }
        </style>
    </head>
    <body>
        <h1>🎮 Professional Minesweeper</h1>
        <div id="game-container">
            <div id="info">
                Mines: <span id="mines-count">0</span> | Time: <span id="timer">0</span>s
            </div>
            <table id="board"></table>
        </div>
        <script>
        const ROWS=8, COLS=8, MINES=10;
        let board=[], revealedCount=0, flags=0, time=0, timerInterval;

        function initGame(){
            board = Array.from({length:ROWS},()=>Array(COLS).fill(0));
            revealedCount = 0; flags = 0;
            document.getElementById('mines-count').textContent = MINES;
            placeMines();
            renderBoard();
            clearInterval(timerInterval);
            time = 0;
            document.getElementById('timer').textContent = time;
            timerInterval = setInterval(()=>document.getElementById('timer').textContent = ++time, 1000);
        }

        function placeMines(){
            let placed=0;
            while(placed<MINES){
                let r=Math.floor(Math.random()*ROWS);
                let c=Math.floor(Math.random()*COLS);
                if(board[r][c]===0){board[r][c]='M'; placed++;}
            }
            for(let r=0;r<ROWS;r++){
                for(let c=0;c<COLS;c++){
                    if(board[r][c]!=='M'){
                        let count=0;
                        for(let i=-1;i<=1;i++){for(let j=-1;j<=1;j++){
                            let nr=r+i, nc=c+j;
                            if(nr>=0 && nr<ROWS && nc>=0 && nc<COLS && board[nr][nc]==='M') count++;
                        }}
                        board[r][c]=count;
                    }
                }
            }
        }

        function renderBoard(){
            const t = document.getElementById('board');
            t.innerHTML='';
            for(let r=0;r<ROWS;r++){
                const row=t.insertRow();
                for(let c=0;c<COLS;c++){
                    const cell=row.insertCell();
                    cell.addEventListener('click',()=>revealCell(r,c,cell));
                    cell.addEventListener('contextmenu', e=>{e.preventDefault(); toggleFlag(cell);});
                }
            }
        }

        function revealCell(r,c,cell){
            if(cell.classList.contains('revealed') || cell.classList.contains('flag')) return;
            cell.classList.add('revealed');
            if(board[r][c]==='M'){cell.textContent='💣'; alert('💥 Boom! Game Over!'); initGame();}
            else {
                cell.textContent = board[r][c] || '';
                revealedCount++;
                if(board[r][c]===0) revealAdjacent(r,c);
            }
        }

        function revealAdjacent(r,c){
            for(let i=-1;i<=1;i++){for(let j=-1;j<=1;j++){
                let nr=r+i, nc=c+j;
                if(nr>=0 && nr<ROWS && nc>=0 && nc<COLS){
                    let cell=document.getElementById('board').rows[nr].cells[nc];
                    if(!cell.classList.contains('revealed') && !cell.classList.contains('flag')){
                        cell.classList.add('revealed');
                        if(board[nr][nc]==='M'){cell.textContent='💣';}
                        else{cell.textContent=board[nr][nc]||''; if(board[nr][nc]===0) revealAdjacent(nr,nc);}
                        revealedCount++;
                    }
                }
            }}
        }

        function toggleFlag(cell){
            if(cell.classList.contains('revealed')) return;
            if(cell.classList.contains('flag')){cell.classList.remove('flag'); flags--;}
            else{cell.classList.add('flag'); flags++;}
            document.getElementById('mines-count').textContent = MINES - flags;
        }

        initGame();
        </script>
    </body>
    </html>
    '''
    return Response(html, mimetype="text/html")

# Proxy route (round-robin load balancer)
# GET/POST plus the other methods a REST backend commonly uses, so a
# PUT/PATCH/DELETE reaches a backend instead of dying here with a 405.
# (Flask still adds HEAD and OPTIONS automatically for these routes.)
PROXY_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"]


@app.route("/", defaults={"path": ""}, methods=PROXY_METHODS)
@app.route("/<path:path>", methods=PROXY_METHODS)
def proxy(path):
    # Only the exact /game path is served here; paths that merely start
    # with "game" (e.g. /games) are proxied like any other path.
    if path == "game":
        # The game is a page, not a proxied resource: keep it GET-only
        # (HEAD comes with GET) now that the proxy accepts more methods.
        if request.method not in ("GET", "HEAD"):
            return Response(
                "Method Not Allowed", status=405,
                headers=[("Allow", "GET, HEAD")],
            )
        return game()

    # Try each backend once, round-robin. A dead backend used to raise an
    # unhandled ConnectionError (HTTP 500); now it is skipped and the next
    # server is tried, and 503 is returned only when every backend is down.
    for _ in range(len(servers)):
        srv = pick_server()
        try:
            # Flask hands us the decoded path, so a literal # or ? in it
            # (sent as %23 / %3F) would act as a fragment/query delimiter
            # and truncate the path the backend sees. Re-quote it, keeping
            # / as the segment separator.
            target = f"{srv['url']}/{quote(path, safe='/')}"
            # Drop hop-by-hop headers: they describe the client-to-balancer
            # connection, not the balancer-to-backend one. Forwarding e.g.
            # "Transfer-Encoding: chunked" was wrong because Flask has
            # already de-chunked the body, so the backend would see both
            # chunked framing and a Content-Length. Content-Length itself
            # is left for requests to compute from the body it sends, and
            # any header named in the Connection header is hop-by-hop too.
            hop_by_hop = {
                "host", "connection", "keep-alive", "proxy-authenticate",
                "proxy-authorization", "te", "trailer",
                "transfer-encoding", "upgrade", "content-length",
            }
            connection = request.headers.get("Connection", "")
            hop_by_hop.update(
                token.strip().lower() for token in connection.split(",") if token.strip()
            )
            resp = requests.request(
                request.method,
                target,
                headers={
                    k: v for k, v in request.headers
                    if k.lower() not in hop_by_hop
                },
                data=request.get_data(),
                # flat=False keeps repeated query keys (?a=1&a=2); passing
                # request.args directly made requests keep only the first
                # value of each key.
                params=request.args.to_dict(flat=False),
                timeout=10,
                # A proxy must hand redirects back to the client, not follow
                # them itself: requests follows 3xx by default, so a backend
                # redirect used to be silently resolved by the balancer and
                # the client never saw the 302 or its Location.
                allow_redirects=False,
            )
            # Forward the backend's response headers (Location on a
            # redirect, Content-Type, Set-Cookie, ...), dropping the ones
            # that describe this hop's framing: the body gains a prefix, so
            # Content-Length no longer matches, and requests has already
            # decompressed the body, so Content-Encoding would be wrong.
            headers = [
                (k, v) for k, v in resp.headers.items()
                if k.lower() not in {
                    "content-length", "transfer-encoding",
                    "connection", "content-encoding", "set-cookie",
                }
            ]
            # resp.headers is a dict, so several Set-Cookie headers from
            # the backend arrive merged into one comma-joined value,
            # which browsers can misparse (an Expires date contains a
            # comma too). Forward each cookie as its own header, taken
            # from the raw response where they are still separate.
            raw_headers = getattr(resp.raw, "headers", None)
            cookies = (
                raw_headers.getlist("Set-Cookie")
                if raw_headers is not None and hasattr(raw_headers, "getlist")
                else []
            )
            if not cookies and "Set-Cookie" in resp.headers:
                cookies = [resp.headers["Set-Cookie"]]
            headers.extend(("Set-Cookie", cookie) for cookie in cookies)
            return Response(
                f"👉 You are served by {srv['name']} 👈\n\n{resp.text}",
                status=resp.status_code,
                headers=headers,
            )
        except requests.RequestException:
            continue
        finally:
            with LOCK:
                srv["active"] -= 1

    return Response("⚠️ No servers available. Try again later.", status=503)

if __name__ == "__main__":
    print("🚦 Load Balancer running on http://127.0.0.1:8080")
    app.run(port=8080)
