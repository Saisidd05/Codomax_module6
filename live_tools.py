"""Real-time, computation, text analysis, and RAG document tools for Nexa AI."""

from __future__ import annotations

import ast
from datetime import datetime
import ipaddress
import operator
import re
from typing import Any, Callable
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

import requests

from rag.rag_service import get_rag_service

HTTP_TIMEOUT = 6
USER_AGENT = "Nexa-AI/2.3 (Capstone Assistant)"

_BINARY_OPERATORS: dict[type[ast.operator], Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPERATORS: dict[type[ast.unaryop], Any] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

WMO_WEATHER_CODES: dict[int, str] = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    56: "Light freezing drizzle",
    57: "Dense freezing drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    66: "Light freezing rain",
    67: "Heavy freezing rain",
    71: "Slight snow fall",
    73: "Moderate snow fall",
    75: "Heavy snow fall",
    77: "Snow grains",
    80: "Slight rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    85: "Slight snow showers",
    86: "Heavy snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm with slight hail",
    99: "Thunderstorm with heavy hail",
}


def _eval_ast_node(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval_ast_node(node.body)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        raise ValueError("Only numeric constants are allowed.")
    if isinstance(node, ast.BinOp):
        op_type = type(node.op)
        if op_type not in _BINARY_OPERATORS:
            raise ValueError(f"Unsupported operator: {op_type.__name__}")
        left = _eval_ast_node(node.left)
        right = _eval_ast_node(node.right)
        if op_type in (ast.Div, ast.FloorDiv, ast.Mod) and right == 0:
            raise ZeroDivisionError("Division by zero is not allowed.")
        if op_type is ast.Pow and abs(right) > 1000:
            raise ValueError("Exponent magnitude exceeds safe limit (1000).")
        return float(_BINARY_OPERATORS[op_type](left, right))
    if isinstance(node, ast.UnaryOp):
        op_type = type(node.op)
        if op_type not in _UNARY_OPERATORS:
            raise ValueError(f"Unsupported unary operator: {op_type.__name__}")
        return float(_UNARY_OPERATORS[op_type](_eval_ast_node(node.operand)))
    raise ValueError(f"Disallowed expression construct: {type(node).__name__}")


def calculate(expression: str) -> dict[str, Any]:
    """Safely evaluate an arithmetic expression (+, -, *, /, //, %, **, parentheses).

    Args:
        expression: Arithmetic expression string, e.g. '(1450 * 0.18) + 250'.
    """
    if not isinstance(expression, str) or not expression.strip():
        return {"error": "Expression must be a non-empty string."}
    cleaned = expression.strip()
    try:
        parsed = ast.parse(cleaned, mode="eval")
        val = _eval_ast_node(parsed)
        formatted: int | float = int(val) if val.is_integer() else round(val, 10)
        return {"expression": cleaned, "result": formatted}
    except Exception as exc:
        return {"error": str(exc)}


def analyze_text(text: str) -> dict[str, Any]:
    """Compute word count, character count, sentence count, and average word length.

    Args:
        text: The input text to analyze.
    """
    if not isinstance(text, str) or not text.strip():
        return {"error": "Input text must be non-empty."}
    cleaned = text.strip()
    words = re.findall(r"[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*", cleaned)
    sentences = [s.strip() for s in re.split(r"[.!?]+", cleaned) if s.strip()]
    word_count = len(words)
    avg_len = round(sum(len(w) for w in words) / word_count, 2) if word_count else 0.0
    return {
        "word_count": word_count,
        "character_count": len(cleaned),
        "character_count_no_spaces": len(re.sub(r"\s+", "", cleaned)),
        "sentence_count": len(sentences) if sentences else 1,
        "average_word_length": avg_len,
        "unique_word_count": len({w.lower() for w in words}),
    }


def search_documents(query: str, top_k: int = 4) -> dict[str, Any]:
    """Search the user's uploaded PDF and TXT documents using semantic RAG retrieval.

    Args:
        query: Question or keywords to search inside uploaded documents.
        top_k: Maximum number of relevant chunks to retrieve (1 to 8).
    """
    try:
        rag = get_rag_service()
        docs = rag.list_documents()
        if not docs:
            return {
                "found": False,
                "count": 0,
                "chunks": [],
                "message": "No documents have been uploaded to the RAG knowledge base yet.",
            }
        limit = max(1, min(int(top_k), 8))
        hits = rag.search(query=query, top_k=limit)
        if not hits:
            return {
                "found": False,
                "count": 0,
                "chunks": [],
                "message": "No relevant excerpts found in the uploaded documents.",
            }
        return {
            "found": True,
            "count": len(hits),
            "chunks": [
                {
                    "source": h.source,
                    "chunk_index": h.chunk_index,
                    "similarity": h.similarity,
                    "text": h.text,
                }
                for h in hits
            ],
        }
    except Exception as exc:
        return {"error": f"Document search failed: {exc}"}


def _is_public_ip(ip_str: str) -> bool:
    if not ip_str:
        return False
    try:
        ip_obj = ipaddress.ip_address(ip_str.strip())
        return not (ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_reserved or ip_obj.is_link_local)
    except ValueError:
        return False


def _detect_ip_location(client_ip: str = "") -> dict[str, Any]:
    url = f"https://ipwho.is/{client_ip}" if _is_public_ip(client_ip) else "https://ipwho.is/"
    res = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=HTTP_TIMEOUT)
    res.raise_for_status()
    data = res.json()
    if not data.get("success", True):
        raise ValueError(data.get("message", "Unable to detect location from IP."))
    tz_info = data.get("timezone")
    tz_id = tz_info.get("id") if isinstance(tz_info, dict) else str(tz_info or "")
    return {
        "city": data.get("city") or "",
        "region": data.get("region") or "",
        "country": data.get("country") or "",
        "latitude": data.get("latitude"),
        "longitude": data.get("longitude"),
        "timezone": tz_id,
    }


def _geocode_location(location: str) -> dict[str, Any]:
    res = requests.get(
        "https://geocoding-api.open-meteo.com/v1/search",
        params={"name": location, "count": 1, "language": "en", "format": "json"},
        headers={"User-Agent": USER_AGENT},
        timeout=HTTP_TIMEOUT,
    )
    res.raise_for_status()
    results = res.json().get("results") or []
    if not results:
        raise ValueError(f"Could not find coordinates for '{location}'.")
    hit = results[0]
    return {
        "city": hit.get("name") or location,
        "region": hit.get("admin1") or "",
        "country": hit.get("country") or "",
        "latitude": hit["latitude"],
        "longitude": hit["longitude"],
        "timezone": hit.get("timezone") or "auto",
    }


def build_live_tools(
    *,
    client_ip: str = "",
    client_timezone: str = "",
    client_city: str = "",
    client_lat: float | None = None,
    client_lon: float | None = None,
) -> tuple[list[Callable[..., dict[str, Any]]], dict[str, Callable[..., dict[str, Any]]]]:
    """Build per-request tool callables bound to the user's location/timezone context."""

    def get_current_datetime(timezone_name: str = "") -> dict[str, Any]:
        """Get the exact current date, day of week, and local time.

        Args:
            timezone_name: Optional IANA timezone like 'Asia/Kolkata', 'America/New_York', or 'UTC'.
                Leave empty to use the user's current timezone.
        """
        tz_name = (timezone_name or client_timezone or "").strip()
        if not tz_name:
            try:
                tz_name = _detect_ip_location(client_ip).get("timezone", "")
            except Exception:
                tz_name = ""

        try:
            if tz_name:
                now = datetime.now(ZoneInfo(tz_name))
                resolved_tz = tz_name
            else:
                now = datetime.now().astimezone()
                resolved_tz = str(now.tzinfo or "local")
        except Exception:
            now = datetime.now().astimezone()
            resolved_tz = str(now.tzinfo or "local")

        return {
            "iso_datetime": now.isoformat(),
            "date": now.strftime("%Y-%m-%d"),
            "day_of_week": now.strftime("%A"),
            "time_24h": now.strftime("%H:%M:%S"),
            "time_12h": now.strftime("%I:%M %p"),
            "timezone": resolved_tz,
        }

    def get_live_weather(location: str = "") -> dict[str, Any]:
        """Fetch real-time current weather conditions for a city or the user's current location.

        Args:
            location: City or region name (e.g., 'Chennai', 'London', 'New York').
                Leave empty when the user asks for weather 'now' or 'here' without naming a city.
        """
        try:
            query = (location or "").strip()
            if query:
                geo = _geocode_location(query)
                source_note = "geocoded_query"
            elif client_city.strip():
                geo = _geocode_location(client_city.strip())
                source_note = "profile_city"
            elif client_lat is not None and client_lon is not None:
                geo = {
                    "city": "Your current location",
                    "region": "",
                    "country": "",
                    "latitude": client_lat,
                    "longitude": client_lon,
                    "timezone": client_timezone or "auto",
                }
                source_note = "browser_geolocation"
            else:
                geo = _detect_ip_location(client_ip)
                source_note = "ip_geolocation"

            weather_res = requests.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": geo["latitude"],
                    "longitude": geo["longitude"],
                    "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
                    "timezone": geo.get("timezone") or "auto",
                },
                headers={"User-Agent": USER_AGENT},
                timeout=HTTP_TIMEOUT,
            )
            weather_res.raise_for_status()
            payload = weather_res.json()
            current = payload.get("current") or {}
            temp_c = current.get("temperature_2m")
            feels_c = current.get("apparent_temperature")
            code = int(current.get("weather_code", -1))

            return {
                "location": ", ".join(p for p in [geo.get("city"), geo.get("region"), geo.get("country")] if p),
                "location_source": source_note,
                "observed_at": current.get("time"),
                "timezone": payload.get("timezone"),
                "condition": WMO_WEATHER_CODES.get(code, f"Weather code {code}"),
                "temperature_c": temp_c,
                "temperature_f": round((temp_c * 9 / 5) + 32, 1) if isinstance(temp_c, (int, float)) else None,
                "feels_like_c": feels_c,
                "humidity_percent": current.get("relative_humidity_2m"),
                "wind_speed_kmh": current.get("wind_speed_10m"),
            }
        except Exception as exc:
            return {"error": f"Unable to fetch live weather: {exc}"}

    def search_live_news(query: str, max_results: int = 5) -> dict[str, Any]:
        """Search live recent news headlines on any topic.

        Args:
            query: Search keywords for current news (e.g., 'AI breakthroughs', 'India economy').
            max_results: Maximum number of headlines to return (1 to 8).
        """
        try:
            limit = max(1, min(int(max_results), 8))
            res = requests.get(
                "https://news.google.com/rss/search",
                params={"q": query, "hl": "en-US", "gl": "US", "ceid": "US:en"},
                headers={"User-Agent": USER_AGENT},
                timeout=HTTP_TIMEOUT,
            )
            res.raise_for_status()
            root = ET.fromstring(res.text)
            items = []
            for item in root.findall(".//item")[:limit]:
                items.append(
                    {
                        "title": item.findtext("title") or "",
                        "published": item.findtext("pubDate") or "",
                        "link": item.findtext("link") or "",
                    }
                )
            return {"query": query, "count": len(items), "headlines": items}
        except Exception as exc:
            return {"error": f"Unable to fetch live news: {exc}"}

    def get_exchange_rate(
        base_currency: str = "USD",
        target_currency: str = "INR",
        amount: float = 1.0,
    ) -> dict[str, Any]:
        """Get real-time currency exchange rates and convert an amount.

        Args:
            base_currency: 3-letter ISO currency code to convert from (e.g., 'USD', 'EUR').
            target_currency: 3-letter ISO currency code to convert to (e.g., 'INR', 'GBP').
            amount: Numeric amount to convert.
        """
        try:
            base = base_currency.strip().upper()
            target = target_currency.strip().upper()
            res = requests.get(
                f"https://open.er-api.com/v6/latest/{base}",
                headers={"User-Agent": USER_AGENT},
                timeout=HTTP_TIMEOUT,
            )
            res.raise_for_status()
            data = res.json()
            rates = data.get("rates") or {}
            if target not in rates:
                return {"error": f"Unsupported target currency '{target}'."}
            rate = float(rates[target])
            return {
                "base": base,
                "target": target,
                "rate": rate,
                "amount": amount,
                "converted_amount": round(amount * rate, 4),
                "updated_utc": data.get("time_last_update_utc"),
            }
        except Exception as exc:
            return {"error": f"Unable to fetch exchange rate: {exc}"}

    def get_crypto_price(coin_id: str = "bitcoin", vs_currency: str = "usd") -> dict[str, Any]:
        """Get real-time cryptocurrency price and 24-hour percentage change.

        Args:
            coin_id: CoinGecko coin id such as 'bitcoin', 'ethereum', or 'solana'.
            vs_currency: Quote currency such as 'usd', 'inr', or 'eur'.
        """
        try:
            coin = coin_id.strip().lower()
            vs = vs_currency.strip().lower()
            res = requests.get(
                "https://api.coingecko.com/api/v3/simple/price",
                params={"ids": coin, "vs_currencies": vs, "include_24hr_change": "true"},
                headers={"User-Agent": USER_AGENT},
                timeout=HTTP_TIMEOUT,
            )
            res.raise_for_status()
            data = res.json()
            if coin not in data or vs not in data[coin]:
                return {"error": f"Price not found for '{coin}' in '{vs}'."}
            return {
                "coin": coin,
                "currency": vs.upper(),
                "price": data[coin][vs],
                "change_24h_percent": round(float(data[coin].get(f"{vs}_24h_change", 0.0)), 2),
            }
        except Exception as exc:
            return {"error": f"Unable to fetch crypto price: {exc}"}

    def search_wikipedia(query: str) -> dict[str, Any]:
        """Look up factual background or recent summary information on Wikipedia.

        Args:
            query: Topic, person, place, or concept to look up.
        """
        try:
            search_res = requests.get(
                "https://en.wikipedia.org/w/api.php",
                params={"action": "query", "list": "search", "srsearch": query, "srlimit": 1, "format": "json"},
                headers={"User-Agent": USER_AGENT},
                timeout=HTTP_TIMEOUT,
            )
            search_res.raise_for_status()
            hits = (search_res.json().get("query") or {}).get("search") or []
            if not hits:
                return {"query": query, "result": "No Wikipedia article found."}
            title = hits[0]["title"]
            summary_res = requests.get(
                f"https://en.wikipedia.org/api/rest_v1/page/summary/{requests.utils.quote(title)}",
                headers={"User-Agent": USER_AGENT},
                timeout=HTTP_TIMEOUT,
            )
            summary_res.raise_for_status()
            s = summary_res.json()
            return {
                "title": s.get("title", title),
                "description": s.get("description", ""),
                "extract": s.get("extract", ""),
                "url": ((s.get("content_urls") or {}).get("desktop") or {}).get("page", ""),
            }
        except Exception as exc:
            return {"error": f"Unable to search Wikipedia: {exc}"}

    tools = [
        get_current_datetime,
        get_live_weather,
        search_live_news,
        get_exchange_rate,
        get_crypto_price,
        search_wikipedia,
        calculate,
        analyze_text,
        search_documents,
    ]
    registry = {fn.__name__: fn for fn in tools}
    return tools, registry
