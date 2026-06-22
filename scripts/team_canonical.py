"""
Franchise rename mapping for IPL teams.
Same franchise, different name across seasons — canonicalize to the current name.
Genuinely different franchises (Deccan Chargers vs SRH, Gujarat Lions vs GT) are NOT mapped.
"""

_RENAME: dict[str, str] = {
    "Delhi Daredevils":            "Delhi Capitals",
    "Kings XI Punjab":             "Punjab Kings",
    "Royal Challengers Bangalore": "Royal Challengers Bengaluru",
    "Rising Pune Supergiant":      "Rising Pune Supergiants",
}


def canonicalize(name: str | None) -> str | None:
    if name is None:
        return None
    return _RENAME.get(name, name)
