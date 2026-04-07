"""Symbol helpers: Alpaca crypto pairs use a slash (e.g. BTC/USD), equities do not."""


def is_crypto_symbol(symbol: str) -> bool:
    s = (symbol or "").strip()
    return "/" in s


def normalize_symbol(symbol: str) -> str:
    """Uppercase tickers; preserves slashes for crypto."""
    s = (symbol or "").strip()
    if not s:
        return s
    return s.upper()


def compact_instrument_id(symbol: str) -> str:
    """Alpaca positions often use BTCUSD; orders use BTC/USD."""
    return (symbol or "").upper().replace("/", "").replace("-", "")


def symbols_same_instrument(a: str, b: str) -> bool:
    return compact_instrument_id(a) == compact_instrument_id(b)


def quote_symbol_for_data(symbol: str) -> str:
    """Alpaca positions may use BTCUSD; bar/crypto APIs expect BTC/USD."""
    s = normalize_symbol(symbol)
    if is_crypto_symbol(s):
        return s
    su = s.upper().replace("-", "")
    if su.endswith("USD") and len(su) > 3:
        base = su[:-3]
        if base.isalnum():
            return f"{base}/USD"
    return s
