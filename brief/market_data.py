"""Capa de datos detras de una interfaz unica (`MarketData`).

Esta es la frontera de modularidad clave: los screens dependen de la INTERFAZ, no del
proveedor. Cambiar EODHD por FMP, o agregar cripto, es escribir otro adaptador sin tocar
el resto. Incluye un MockMarketData con fixtures para correr el embudo sin claves.
"""

from __future__ import annotations

import datetime as dt
from abc import ABC, abstractmethod

from .types import InstrumentMeta


class InstrumentUnavailable(Exception):
    """El proveedor no tiene datos para ese simbolo. Los screens lo saltean."""


class MarketData(ABC):
    """Contrato que todo proveedor debe cumplir."""

    @abstractmethod
    def get_instrument(self, symbol: str) -> InstrumentMeta:
        """Precio + liquidez + apalancamiento de un instrumento."""

    @abstractmethod
    def earnings_calendar(self, day: dt.date) -> list[dict]:
        """Quien reporta. [{symbol, when('amc'|'bmo'), eps_estimate}]"""

    @abstractmethod
    def economic_calendar(self, day: dt.date) -> list[dict]:
        """Eventos macro. [{event, event_key, expected, previous}]"""

    @abstractmethod
    def technical_screen(self) -> list[dict]:
        """Nombres que pasan filtros tecnicos. [{symbol, signals{...}}]"""

    @abstractmethod
    def recent_change_pct(self, symbol: str, days: int) -> float:
        """Variacion % reciente (para detectar 'viene castigado')."""

    def daily_bars(self, symbol: str) -> list[dict]:
        """Barras EOD historicas [{date,open,high,low,close,volume}] para simular resultados."""
        raise NotImplementedError


class EODHDMarketData(MarketData):
    """Adaptador EODHD. Estructura completa; faltan claves en runtime.

    NOTA: verificar endpoints/params exactos contra la doc de EODHD al construir
    (mi corte de conocimiento es enero 2026 y estos cambian). Confirmar tambien la
    cobertura de small caps y que el calendario economico traiga 'expected'/consenso.
    """

    BASE = "https://eodhd.com/api"

    def __init__(self, api_key: str):
        if not api_key:
            raise ValueError("MARKET_DATA_API_KEY vacia: setea la clave en .env")
        self.api_key = api_key
        import requests  # import perezoso para no exigir la dep en dry-run
        self._http = requests.Session()

    def _get(self, path: str, **params) -> dict | list:
        params["api_token"] = self.api_key
        params.setdefault("fmt", "json")
        r = self._http.get(f"{self.BASE}/{path}", params=params, timeout=20)
        r.raise_for_status()
        return r.json()

    def get_instrument(self, symbol: str) -> InstrumentMeta:        # TODO endpoints reales
        raise NotImplementedError("Implementar contra EODHD /real-time y /fundamentals")

    def earnings_calendar(self, day: dt.date) -> list[dict]:
        raise NotImplementedError("Implementar contra EODHD /calendar/earnings")

    def economic_calendar(self, day: dt.date) -> list[dict]:
        raise NotImplementedError("Implementar contra EODHD /economic-events")

    def technical_screen(self) -> list[dict]:
        raise NotImplementedError("Implementar con EODHD /screener + indicadores")

    def recent_change_pct(self, symbol: str, days: int) -> float:
        raise NotImplementedError("Implementar contra EODHD /eod historico")


def _sma(closes: list[float], period: int) -> float | None:
    return sum(closes[-period:]) / period if len(closes) >= period else None


def _rsi(closes: list[float], period: int = 14) -> float | None:
    if len(closes) < period + 1:
        return None
    gains = losses = 0.0
    for i in range(-period, 0):
        ch = closes[i] - closes[i - 1]
        gains += ch if ch > 0 else 0.0
        losses += -ch if ch < 0 else 0.0
    avg_gain, avg_loss = gains / period, losses / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return round(100 - 100 / (1 + rs), 1)


class FreeEODHDMarketData(MarketData):
    """Adaptador para el plan GRATIS de EODHD: solo precios EOD + real-time.

    Los calendarios/screener/tecnicos estan bloqueados (403) en free, asi que:
      - earnings/economic calendar devuelven [] (las lentes macro/catalizador no producen).
      - el screen tecnico se calcula NOSOTROS desde el historico EOD de un universo chico
        (para no pasarnos del limite de llamadas diarias del plan free).
    Es un paso temporal hasta pasar a un plan pago (FMP recomendado).
    """

    BASE = "https://eodhd.com/api"

    # Universo chico y liquido (cabe en el limite de llamadas del free). Compromiso temporal.
    FREE_UNIVERSE = ["AAPL", "MSFT", "NVDA", "AMZN", "META", "TSLA", "AMD", "XLF", "SPY", "QQQ"]
    _LEVERAGED = {"FAS": 3.0, "TQQQ": 3.0, "SOXL": 3.0}
    _ETFS = {"XLF", "SPY", "QQQ", "FAS", "TQQQ", "SOXL", "XLE", "XLK"}

    def __init__(self, api_key: str):
        if not api_key:
            raise ValueError("MARKET_DATA_API_KEY vacia: setea la clave en .env")
        self.api_key = api_key
        import requests
        self._http = requests.Session()
        self._eod_cache: dict[str, list[dict]] = {}

    def _eod(self, symbol: str) -> list[dict]:
        if symbol not in self._eod_cache:
            import datetime as _dt
            today = _dt.date.today()
            r = self._http.get(
                f"{self.BASE}/eod/{symbol}.US",
                params={"api_token": self.api_key, "fmt": "json",
                        "from": (today - _dt.timedelta(days=90)).isoformat(), "to": today.isoformat()},
                timeout=20,
            )
            r.raise_for_status()
            self._eod_cache[symbol] = r.json()
        return self._eod_cache[symbol]

    def get_instrument(self, symbol: str) -> InstrumentMeta:
        bars = self._eod(symbol)
        if not bars:
            raise InstrumentUnavailable(symbol)
        last = bars[-1]
        price = float(last["close"])
        return InstrumentMeta(
            symbol=symbol, price=price,
            spread=max(0.01, round(price * 0.0005, 2)),   # free no da bid/ask: estimacion conservadora
            avg_daily_volume=float(last.get("volume", 0) or 0),
            leverage_factor=self._LEVERAGED.get(symbol, 1.0),
            sector=None, is_etf=symbol in self._ETFS,
        )

    def earnings_calendar(self, day) -> list[dict]:
        return []   # bloqueado en plan free

    def economic_calendar(self, day) -> list[dict]:
        return []   # bloqueado en plan free

    def technical_screen(self) -> list[dict]:
        out: list[dict] = []
        for sym in self.FREE_UNIVERSE:
            try:
                bars = self._eod(sym)
            except Exception:
                continue
            closes = [float(b["close"]) for b in bars]
            highs = [float(b["high"]) for b in bars]
            if len(closes) < 21:
                continue
            ma20 = _sma(closes, 20)
            rsi = _rsi(closes, 14)
            recent_high = max(highs[-20:-1])     # maximo de los 20 previos (sin hoy)
            close = closes[-1]
            # Solo RUPTURA (close en tendencia y cerca/encima del maximo reciente).
            # El setup 'continuacion' se descarto: el backtest mostro que perdia plata.
            if ma20 and close > ma20 and close >= recent_high * 0.99:
                out.append({"symbol": sym, "signals": {
                    "setup": "breakout", "close": round(close, 2), "ma20": round(ma20, 2),
                    "rsi": rsi, "recent_high": round(recent_high, 2)}})
        return out

    def recent_change_pct(self, symbol: str, days: int) -> float:
        bars = self._eod(symbol)
        if len(bars) <= days:
            return 0.0
        old, new = float(bars[-days - 1]["close"]), float(bars[-1]["close"])
        return round(100 * (new - old) / old, 1) if old else 0.0

    def daily_bars(self, symbol: str) -> list[dict]:
        return self._eod(symbol)


def _event_key(event_name: str) -> str | None:
    """Mapea el nombre de un evento economico a un tema -> ETFs (sin predecir direccion)."""
    e = event_name.lower()
    if any(k in e for k in ("interest rate", "fed ", "fomc", "federal funds")):
        return "rates_up"            # pone a las financieras (XLF/FAS) en foco
    if any(k in e for k in ("cpi", "inflation", "ppi", "pce")):
        return "inflation_hot"       # energia / oro en foco
    if any(k in e for k in ("nonfarm", "payroll", "unemployment", "gdp", "ism")):
        return "growth_risk_on"      # tecnologia en foco
    return None


class FMPMarketData(MarketData):
    """Adaptador de FMP (plan Premium) usando la API nueva 'stable'.

    Desbloquea las TRES lentes con datos reales: precios + earnings + calendario economico,
    y un universo grande via screener (incluye small caps liquidas).
    """

    BASE = "https://financialmodelingprep.com/stable"
    UNIVERSE_SIZE = 200
    _LEVERAGED = {"FAS": 3.0, "TQQQ": 3.0, "SOXL": 3.0}
    _ETFS = {"XLF", "SPY", "QQQ", "FAS", "TQQQ", "SOXL", "XLE", "XLK",
             "XLU", "TLT", "XLRE", "GLD", "XLP", "KRE"}

    def __init__(self, api_key: str):
        if not api_key:
            raise ValueError("MARKET_DATA_API_KEY vacia: setea la clave en .env")
        self.api_key = api_key
        import requests
        self._http = requests.Session()
        self._bars_cache: dict[str, list[dict]] = {}
        self._universe: list[str] | None = None

    def _get(self, path: str, **params):
        import time
        import requests
        params["apikey"] = self.api_key
        url = f"{self.BASE}/{path}"
        last_exc = None
        for attempt in range(4):   # reintentos: la red puede tardar en levantar al despertar la Mac
            try:
                r = self._http.get(url, params=params, timeout=30)
                r.raise_for_status()
                return r.json()
            except requests.exceptions.RequestException as e:
                last_exc = e
                if attempt < 3:
                    time.sleep(3 * (attempt + 1))
        # Error sanitizado: NUNCA incluir la url/clave en el mensaje (se escribe al log).
        raise RuntimeError(f"FMP no respondió tras 4 intentos en '{path}' ({type(last_exc).__name__})")

    def universe(self) -> list[str]:
        if self._universe is None:
            rows = self._get("company-screener", marketCapMoreThan=300_000_000,
                             volumeMoreThan=1_000_000, isActivelyTrading="true",
                             isEtf="false", isFund="false", limit=self.UNIVERSE_SIZE)
            self._universe = [r["symbol"] for r in rows if r.get("symbol")]
        return self._universe

    def daily_bars(self, symbol: str) -> list[dict]:
        if symbol not in self._bars_cache:
            import datetime as _dt
            today = _dt.date.today()
            data = self._get("historical-price-eod/full", symbol=symbol,
                             **{"from": (today - _dt.timedelta(days=160)).isoformat(),
                                "to": today.isoformat()})
            bars = data if isinstance(data, list) else data.get("historical", [])
            self._bars_cache[symbol] = sorted(bars, key=lambda b: b["date"])  # ascendente
        return self._bars_cache[symbol]

    def get_instrument(self, symbol: str) -> InstrumentMeta:
        q = self._get("quote", symbol=symbol)
        if not q:
            raise InstrumentUnavailable(symbol)
        row = q[0]
        price = float(row["price"])
        return InstrumentMeta(
            symbol=symbol, price=price,
            spread=max(0.01, round(price * 0.0005, 2)),
            avg_daily_volume=float(row.get("volume") or 0),
            leverage_factor=self._LEVERAGED.get(symbol, 1.0),
            sector=row.get("exchange"), is_etf=symbol in self._ETFS,
        )

    def earnings_calendar(self, day) -> list[dict]:
        uni = set(self.universe())   # solo nombres liquidos del universo (evita cientos de llamadas)
        rows = self._get("earnings-calendar", **{"from": day.isoformat(), "to": day.isoformat()})
        return [{"symbol": r["symbol"], "when": "amc", "eps_estimate": r.get("epsEstimated")}
                for r in rows if r.get("symbol") in uni]

    def economic_calendar(self, day) -> list[dict]:
        rows = self._get("economic-calendar", **{"from": day.isoformat(), "to": day.isoformat()})
        out = []
        for r in rows:
            if r.get("country") != "US" or r.get("impact") not in ("High", "Medium"):
                continue
            key = _event_key(r.get("event", ""))
            if key:
                out.append({"event": r["event"], "event_key": key,
                            "expected": r.get("estimate"), "previous": r.get("previous")})
        return out

    def technical_screen(self) -> list[dict]:
        out = []
        for sym in self.universe():
            try:
                bars = self.daily_bars(sym)
            except Exception:
                continue
            closes = [float(b["close"]) for b in bars]
            highs = [float(b["high"]) for b in bars]
            if len(closes) < 21:
                continue
            ma20, rsi = _sma(closes, 20), _rsi(closes, 14)
            recent_high, close = max(highs[-20:-1]), closes[-1]
            if ma20 and close > ma20 and close >= recent_high * 0.99:   # solo ruptura
                out.append({"symbol": sym, "signals": {
                    "setup": "breakout", "close": round(close, 2), "ma20": round(ma20, 2),
                    "rsi": rsi, "recent_high": round(recent_high, 2)}})
        return out

    def recent_change_pct(self, symbol: str, days: int) -> float:
        bars = self.daily_bars(symbol)
        if len(bars) <= days:
            return 0.0
        old, new = float(bars[-days - 1]["close"]), float(bars[-1]["close"])
        return round(100 * (new - old) / old, 1) if old else 0.0


class MockMarketData(MarketData):
    """Fixtures para correr el embudo de punta a punta sin claves (dry-run)."""

    _INSTRUMENTS = {
        "FAS": InstrumentMeta("FAS", 102.5, 0.05, 3_000_000, leverage_factor=3.0, sector="financials", is_etf=True),
        "XLF": InstrumentMeta("XLF", 42.1, 0.01, 40_000_000, sector="financials", is_etf=True),
        "META": InstrumentMeta("META", 480.0, 0.10, 15_000_000, sector="technology"),
        "JMIA": InstrumentMeta("JMIA", 7.8, 0.04, 2_500_000, sector="consumer"),
        "PENNY": InstrumentMeta("PENNY", 1.2, 0.30, 200_000, sector="misc"),  # debajo del piso de liquidez
    }

    def get_instrument(self, symbol: str) -> InstrumentMeta:
        try:
            return self._INSTRUMENTS[symbol]
        except KeyError:
            raise InstrumentUnavailable(symbol)

    def earnings_calendar(self, day: dt.date) -> list[dict]:
        return [{"symbol": "META", "when": "amc", "eps_estimate": 4.9}]

    def economic_calendar(self, day: dt.date) -> list[dict]:
        return [{"event": "FOMC Rate Decision", "event_key": "rates_up", "expected": "+0.25%", "previous": "0.00%"}]

    def technical_screen(self) -> list[dict]:
        return [
            {"symbol": "JMIA", "signals": {"setup": "breakout", "above_ma20": True, "rsi": 61}},
            {"symbol": "PENNY", "signals": {"setup": "breakout", "above_ma20": True, "rsi": 70}},
        ]

    def recent_change_pct(self, symbol: str, days: int) -> float:
        return {"META": -18.0, "JMIA": 6.0, "PENNY": 40.0}.get(symbol, 0.0)
