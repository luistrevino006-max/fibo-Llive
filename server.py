"""Servidor de la pantalla en vivo del bot Fibo Open (Lucho Tormenta Trading).

- POST /estado?bot=judas  -> el bot de MT5 manda su estado (requiere el header X-Token)
- GET  /estado?bot=judas  -> la pantalla lee el último estado de ese bot
- GET  /?bot=judas        -> la pantalla de ese bot, lista para OBS
- GET  /seis              -> hasta seis bots (?bots=fibo,judas,judas3,londres,rango8)
- GET  /cuatro            -> cuatro bots a la vez (?bots=fibo,judas,judas3,londres)
- GET  /bookmap           -> heatmap de liquidez (BTC, ETH, SOL de Binance)
- GET  /duo               -> los dos bots a la vez (Fibo arriba, Judas abajo)
Sin ?bot= se usa "fibo".
"""
import json
import os
import time
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

TOKEN = os.environ.get("FIBO_TOKEN", "")
BASE = Path(__file__).parent
app = FastAPI()
estados: dict = {}


def _id(bot: str) -> str:
    b = (bot or "fibo").strip().lower()
    return "".join(ch for ch in b if ch.isalnum() or ch in "-_")[:32] or "fibo"


@app.post("/estado")
async def recibir(request: Request, bot: str = "fibo", x_token: str = Header(default="")):
    if not TOKEN or x_token != TOKEN:
        raise HTTPException(status_code=401, detail="token invalido")
    raw = await request.body()
    try:
        data = json.loads(raw.decode("utf-8").rstrip("\x00"))
    except Exception:
        raise HTTPException(status_code=400, detail="json invalido")
    data["recibido"] = time.time()
    estados[_id(bot)] = data
    return {"ok": True}


@app.get("/estado")
def leer(bot: str = "fibo"):
    r = dict(estados.get(_id(bot), {"vacio": True}))
    r["ahora"] = time.time()
    return JSONResponse(r, headers={"Cache-Control": "no-store"})


@app.api_route("/seis", methods=["GET", "HEAD"])
def pantalla_seis():
    return FileResponse(BASE / "seis.html", headers={"Cache-Control": "no-store"})


@app.api_route("/cuatro", methods=["GET", "HEAD"])
def pantalla_cuatro():
    return FileResponse(BASE / "cuatro.html", headers={"Cache-Control": "no-store"})


@app.api_route("/bookmap", methods=["GET", "HEAD"])
def pantalla_bookmap():
    return FileResponse(BASE / "bookmap.html", headers={"Cache-Control": "no-store"})


@app.api_route("/duo", methods=["GET", "HEAD"])
def pantalla_duo():
    return FileResponse(BASE / "duo.html", headers={"Cache-Control": "no-store"})


@app.api_route("/", methods=["GET", "HEAD"])
def pantalla():
    return FileResponse(BASE / "index.html", headers={"Cache-Control": "no-store"})


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))
