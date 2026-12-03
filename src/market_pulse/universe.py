"""The demo stock universe.

These are FICTIONAL companies with made-up fundamentals, so nobody mistakes demo output
for real market data or advice. Swap in a real reference-data source (for example SEC
EDGAR company facts) when you plug in a real price feed.
"""

from __future__ import annotations

from dataclasses import dataclass

SECTORS = (
    "Technology", "Healthcare", "Financials", "Energy", "Consumer", "Industrials", "Utilities",
)


@dataclass(frozen=True)
class Company:
    symbol: str
    name: str
    sector: str
    shares_out_m: float   # millions of shares
    eps: float            # trailing 12-month earnings per share, USD
    dividend: float       # annual dividend per share, USD
    start_price: float
    volatility: float     # annualised


UNIVERSE: tuple[Company, ...] = (
    Company("NOVA", "Novatek Systems", "Technology", 2400, 6.10, 0.80, 182.0, 0.32),
    Company("QBIT", "Qubitline", "Technology", 610, -1.20, 0.00, 41.5, 0.65),
    Company("ARCL", "Arclight Software", "Technology", 1500, 9.80, 1.20, 151.0, 0.28),
    Company("PXEL", "Pixelforge", "Technology", 320, 2.40, 0.00, 38.2, 0.45),
    Company("HLIX", "Helix Therapeutics", "Healthcare", 880, 4.20, 1.60, 96.0, 0.30),
    Company("MEDI", "Meditrust Health", "Healthcare", 1900, 7.30, 3.10, 118.0, 0.18),
    Company("GNOM", "Genomark Bio", "Healthcare", 150, -2.10, 0.00, 22.4, 0.70),
    Company("BKRV", "Bankriver Group", "Financials", 2900, 5.60, 2.40, 61.0, 0.22),
    Company("LDGR", "Ledgerly", "Financials", 420, 3.10, 0.50, 74.0, 0.38),
    Company("PTRO", "Petrova Energy", "Energy", 3100, 8.90, 3.60, 104.0, 0.27),
    Company("SOLR", "Solaris Grid", "Energy", 700, 1.10, 0.20, 29.5, 0.55),
    Company("EMBR", "Emberline Energy", "Energy", 60, 1.40, 0.30, 18.5, 0.50),
    Company("CRTE", "Crate & Cart", "Consumer", 1300, 4.40, 1.40, 88.0, 0.24),
    Company("BREW", "Brewhaus Brands", "Consumer", 510, 2.90, 1.90, 47.0, 0.20),
    Company("TRAK", "Trakline Rail", "Industrials", 980, 6.70, 2.20, 132.0, 0.21),
    Company("AERO", "Aerowind Dynamics", "Industrials", 260, 5.40, 0.60, 71.0, 0.35),
    Company("VOLT", "Voltline Utilities", "Utilities", 1100, 3.80, 2.90, 64.0, 0.14),
    Company("KSTR", "Kestrel Power", "Utilities", 45, 1.90, 1.10, 31.0, 0.18),
)

BY_SYMBOL = {c.symbol: c for c in UNIVERSE}
