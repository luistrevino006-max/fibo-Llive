"""Servidor MCP "Nemotron Bots" para Lucho Tormenta Trading.

Permite que Claude dirija a Nemotron (NVIDIA) para:
  - revisar y mejorar el codigo de los bots (EAs) de MetaTrader 5
  - evaluar bots nuevos desde el inicio (antes de programarlos)
  - analizar reportes del Probador de Estrategias de MT5
  - hacerle cualquier consulta tecnica

Variables de entorno (se ponen en Render, nunca en el codigo):
  NVIDIA_API_KEY   tu API key de build.nvidia.com   (obligatoria)
  MCP_SECRET       una palabra secreta larga; forma parte de la URL (obligatoria)
  NEMOTRON_MODEL   modelo a usar (opcional)
  PORT             lo pone Render automaticamente
"""

import logging
import os
import time

import httpx
from mcp.server.fastmcp import FastMCP

NVIDIA_URL = "https://integrate.api.nvidia.com/v1/chat/completions"
API_KEY = os.environ.get("NVIDIA_API_KEY", "")
MODEL = os.environ.get("NEMOTRON_MODEL", "nvidia/nemotron-3-ultra-550b-a55b")
SECRET = os.environ.get("MCP_SECRET", "")
PORT = int(os.environ.get("PORT", "8000"))
# Claude corta a los ~230 s: hay que responder (aunque sea con error) antes.
TIMEOUT_NVIDIA = float(os.environ.get("TIMEOUT_NVIDIA", "180"))

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("nemotron")

if len(SECRET) < 16:
    raise SystemExit("Falta MCP_SECRET (minimo 16 caracteres). Ponlo en las variables de entorno.")

CONTEXTO_LUCHO = """Contexto del trader:
- Opera futuros e instrumentos CFD (Nasdaq NDQUSD, oro XAUUSD, petroleo OILUSD, indices y forex) con metodologia ICT/SMC.
- Sus bots corren en MetaTrader 5 (MQL5). El servidor del broker esta en UTC+0; el trader vive en hora de Chicago.
- Cada bot debe tener su propio Magic Number. Se prueban con lote fijo 0.01 antes de escalar.
- Opera cuentas de prop firms: el drawdown diario y total y las reglas de consistencia importan tanto como la ganancia.
Bots actuales: Judas Swing, Ruptura 1 AM vela 15 min, Wick Hunter, CRT 3 Velas, Ruptura 7:45 (oro; NO cambiar la estrategia base),
LuchoTormenta Fibo Open PRO EA, LuchoTormenta ORB EA, un EA de Smart Money Concepts y uno basado en Auction Profile PRO."""

SISTEMA = (
    "Eres un revisor experto en MQL5, trading algoritmico y gestion de riesgo para cuentas de prop firms. "
    "Respondes SIEMPRE en espanol, con claridad y sin relleno. Eres critico y honesto: si algo esta mal o "
    "no tiene ventaja estadistica, lo dices. Cuando propongas cambios de codigo, da el fragmento MQL5 exacto.\n\n"
    + CONTEXTO_LUCHO
)

mcp = FastMCP(
    "nemotron-bots",
    instructions="Herramientas para que Claude consulte a Nemotron (NVIDIA) sobre los bots MT5 de Lucho.",
    host="0.0.0.0",
    port=PORT,
    streamable_http_path=f"/mcp/{SECRET}",
    stateless_http=True,
)


async def _nemotron(prompt: str, max_tokens: int = 6000, temperature: float = 0.2) -> str:
    if not API_KEY:
        return "ERROR: falta NVIDIA_API_KEY en las variables de entorno del servidor."
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": SISTEMA},
            {"role": "user", "content": prompt},
        ],
        "max_tokens": max_tokens,
        "temperature": temperature,
    }
    headers = {"Authorization": f"Bearer {API_KEY}", "Accept": "application/json"}
    t0 = time.time()
    log.info("-> Llamando a NVIDIA | modelo=%s | max_tokens=%s | prompt=%s caracteres",
             MODEL, max_tokens, len(prompt))
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(TIMEOUT_NVIDIA, connect=20.0)) as client:
            r = await client.post(NVIDIA_URL, json=payload, headers=headers)
        log.info("<- NVIDIA respondio %s en %.1f s", r.status_code, time.time() - t0)
        if r.status_code != 200:
            log.error("Respuesta de error de NVIDIA: %s", r.text[:800])
            return f"ERROR de NVIDIA ({r.status_code}): {r.text[:800]}"
        msg = r.json()["choices"][0]["message"]
        texto = msg.get("content") or msg.get("reasoning_content") or ""
        return f"[Modelo: {MODEL} | {time.time() - t0:.0f} s]\n\n{texto.strip()}"
    except httpx.TimeoutException:
        log.error("NVIDIA no respondio en %.0f s (timeout)", time.time() - t0)
        return (f"ERROR: NVIDIA no respondio en {TIMEOUT_NVIDIA:.0f} s con el modelo {MODEL}. "
                "Prueba un modelo mas rapido en la variable NEMOTRON_MODEL.")
    except Exception as e:  # noqa: BLE001
        log.exception("Fallo la llamada a NVIDIA")
        return f"ERROR al conectar con Nemotron: {type(e).__name__}: {e}"


@mcp.tool()
async def revisar_codigo_ea(codigo_mql5: str, nombre_bot: str, objetivo: str = "") -> str:
    """Nemotron revisa el codigo MQL5 de un bot existente y propone mejoras.

    codigo_mql5: el codigo completo del EA (.mq5).
    nombre_bot: nombre del bot (ej. "Wick Hunter").
    objetivo: que se quiere lograr o que problema tiene (ej. "no abre operaciones", "reducir drawdown").
    """
    prompt = f"""Revisa el Expert Advisor "{nombre_bot}".
Objetivo o problema reportado: {objetivo or "mejora general"}

Entrega, en este orden:
1. ERRORES que impiden operar o causan operaciones incorrectas (horarios UTC+0, OrderSend/filling mode, normalizacion de lotes y precios, StopLevel, spread, nuevas velas, Magic Number).
2. LOGICA: si el codigo hace realmente lo que la estrategia dice; diferencias detectadas.
3. RIESGO: SL/TP, limite de perdida diaria, numero maximo de operaciones, compatibilidad con reglas de prop firm.
4. MEJORAS concretas priorizadas (alto/medio/bajo impacto), cada una con el fragmento MQL5 exacto.
5. Que parametros conviene optimizar en el Probador de Estrategias y en que rangos, sin sobreoptimizar.

CODIGO:
```mql5
{codigo_mql5}
```"""
    return await _nemotron(prompt)


@mcp.tool()
async def evaluar_bot_nuevo(nombre_bot: str, especificacion: str, codigo_mql5: str = "") -> str:
    """Nemotron evalua un bot NUEVO desde el inicio, antes o justo despues de programarlo.

    nombre_bot: nombre propuesto.
    especificacion: la estrategia en palabras (mercado, temporalidad, horario, entrada, SL, TP, filtros).
    codigo_mql5: opcional, el primer borrador del codigo.
    """
    codigo = f"\nBORRADOR DE CODIGO:\n```mql5\n{codigo_mql5}\n```" if codigo_mql5 else ""
    prompt = f"""Evalua desde cero el bot nuevo "{nombre_bot}".

ESPECIFICACION:
{especificacion}
{codigo}

Entrega:
1. VEREDICTO inicial: VIABLE / VIABLE CON CAMBIOS / NO VIABLE, y por que.
2. Hipotesis de ventaja: por que podria ganar dinero y en que condiciones de mercado fallaria.
3. Ambiguedades: reglas que no son 100% mecanicas y como volverlas mecanicas.
4. Riesgo de sobreoptimizacion (numero de parametros, filtros sospechosos).
5. PLAN DE PRUEBA: periodos de backtest (incluyendo fuera de muestra), modelado de ticks recomendado en MT5, spread/comision a usar, y luego demo con 0.01.
6. CRITERIOS DE APROBACION numericos (profit factor, drawdown maximo, numero minimo de operaciones, racha perdedora maxima, consistencia por mes) para pasarlo a cuenta real o de prop firm.
7. Si hay codigo: errores y mejoras con fragmentos MQL5."""
    return await _nemotron(prompt)


@mcp.tool()
async def analizar_backtest(nombre_bot: str, reporte: str, contexto: str = "") -> str:
    """Nemotron analiza el reporte del Probador de Estrategias de MT5 (o una lista de operaciones).

    nombre_bot: nombre del bot.
    reporte: el texto del reporte (resultados, profit factor, drawdown, operaciones) o la lista de trades.
    contexto: opcional; simbolo, periodo, modelado, reglas de la prop firm, etc.
    """
    prompt = f"""Analiza el backtest del bot "{nombre_bot}".
Contexto: {contexto or "no indicado"}

REPORTE:
{reporte}

Entrega:
1. Resumen en 3 lineas: es robusto o no.
2. Metricas clave interpretadas (profit factor, expectativa por operacion, drawdown maximo y relativo, factor de recuperacion, numero de operaciones, rachas).
3. Senales de sobreoptimizacion o resultados poco fiables (pocas operaciones, modelado pobre, curva demasiado perfecta).
4. Compatibilidad con una prop firm tipica (perdida diaria, drawdown total, regla de consistencia).
5. Que cambiar en el bot o en los parametros y que prueba hacer a continuacion.
6. Calificacion final de 1 a 10."""
    return await _nemotron(prompt)


@mcp.tool()
async def preguntar_nemotron(pregunta: str, contexto: str = "") -> str:
    """Consulta libre a Nemotron (segunda opinion, ideas, dudas de MQL5, etc.)."""
    prompt = f"{pregunta}\n\nContexto adicional:\n{contexto}" if contexto else pregunta
    return await _nemotron(prompt, max_tokens=4000, temperature=0.4)


if __name__ == "__main__":
    log.info("Servidor iniciado | modelo=%s | timeout=%.0f s", MODEL, TIMEOUT_NVIDIA)
    mcp.run(transport="streamable-http")