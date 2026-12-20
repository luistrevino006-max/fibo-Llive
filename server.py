"""Servidor de la pantalla en vivo del bot Fibo Open (Lucho Tormenta Trading).

- POST /estado  -> el bot de MT5 manda su estado (requiere el header X-Token)
- GET  /estado  -> la pantalla lee el último estado
- GET  /        -> la pantalla (index.html), lista para OBS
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
estado: dict = {"vacio": True}


@app.post("/estado")
async def recibir(request: Request, x_token: str = Header(default="")):
    if not TOKEN or x_token != TOKEN:
        raise HTTPException(status_code=401, detail="token invalido")
    raw = await request.body()
    try:
        data = json.loads(raw.decode("utf-8").rstrip("\x00"))
    except Exception:
        raise HTTPException(status_code=400, detail="json invalido")
    data["recibido"] = time.time()
    estado.clear()
    estado.update(data)
    return {"ok": True}


@app.get("/estado")
def leer():
    r = dict(estado)
    r["ahora"] = time.time()
    return JSONResponse(r, headers={"Cache-Control": "no-store"})


@app.get("/")
def pantalla():
    return FileResponse(BASE / "index.html", headers={"Cache-Control": "no-store"})


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))
