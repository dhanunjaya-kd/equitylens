"""One name per industry. Fund houses print AMFI's industry list, but with their own case, dashes and '&'/'and'
("IT - Software", "IT-SOFTWARE", "It Software"), and some still use older names ("Banking", "Software").
Labels are only renamed when they plainly mean the same AMFI industry; anything else is kept as printed."""
from __future__ import annotations

import re

AMFI = [
    "Aerospace & Defense", "Agricultural Food & other Products", "Agricultural, Commercial & Construction Vehicles",
    "Auto Components", "Automobiles", "Banks", "Beverages", "Capital Markets", "Cement & Cement Products",
    "Chemicals & Petrochemicals", "Cigarettes & Tobacco Products", "Commercial Services & Supplies", "Construction",
    "Consumable Fuels", "Consumer Durables", "Diversified", "Diversified FMCG", "Diversified Metals", "Electrical Equipment",
    "Engineering Services", "Entertainment", "Fertilizers & Agrochemicals", "Finance", "Financial Technology (Fintech)",
    "Food Products", "Gas", "Healthcare Equipment & Supplies", "Healthcare Services", "Household Products",
    "Industrial Manufacturing", "Industrial Products", "Insurance", "IT - Hardware", "IT - Services", "IT - Software",
    "Leisure Services", "Media", "Metals & Minerals Trading", "Minerals & Mining", "Non - Ferrous Metals", "Ferrous Metals",
    "Oil", "Other Construction Materials", "Other Consumer Services", "Other Utilities", "Paper, Forest & Jute Products",
    "Personal Products", "Petroleum Products", "Pharmaceuticals & Biotechnology", "Power", "Printing & Publication",
    "Realty", "Retailing", "Telecom - Equipment & Accessories", "Telecom - Services", "Textiles & Apparels",
    "Transport Infrastructure", "Transport Services",
]

OLD = {
    "banking": "Banks", "bank": "Banks", "privatesectorbank": "Banks", "publicsectorbank": "Banks", "banksprivate": "Banks",
    "software": "IT - Software", "itsoftwareservices": "IT - Software", "computerssoftware": "IT - Software", "itconsulting": "IT - Services",
    "pharmaceuticals": "Pharmaceuticals & Biotechnology", "pharma": "Pharmaceuticals & Biotechnology",
    "auto": "Automobiles", "automobile": "Automobiles", "autoancillaries": "Auto Components", "autocomponentsequipments": "Auto Components",
    "financenbfc": "Finance", "nbfc": "Finance", "financialservices": "Finance", "housingfinance": "Finance",
    "cement": "Cement & Cement Products", "cementproducts": "Cement & Cement Products",
    "telecomservices": "Telecom - Services", "telecommunicationservices": "Telecom - Services",
    "petroleumproduct": "Petroleum Products", "refineries": "Petroleum Products",     "fmcg": "Diversified FMCG",
    "constructionproject": "Construction", "constructionprojects": "Construction",
    "nonferrousmetal": "Non - Ferrous Metals", "ferrousmetal": "Ferrous Metals",
    "chemicals": "Chemicals & Petrochemicals", "pesticides": "Fertilizers & Agrochemicals", "fertilisers": "Fertilizers & Agrochemicals",
    "fertilizers": "Fertilizers & Agrochemicals", "aerospacedefence": "Aerospace & Defense", "defence": "Aerospace & Defense",
    "textileproducts": "Textiles & Apparels", "textiles": "Textiles & Apparels", "hotelsresortsotherrecreationalactivities": "Leisure Services",
    "realestate": "Realty",
}


def key(s: str) -> str:
    s = (s or "").lower().replace("&", "and")
    s = re.sub(r"\band\b", "", s)
    return re.sub(r"[^a-z0-9]", "", s)


_BY_KEY = {key(n): n for n in AMFI}
_BY_KEY.update({k: v for k, v in OLD.items()})


def normalize(label: str) -> str:
    raw = re.sub(r"\s+", " ", (label or "").strip())
    if not raw:
        return ""
    k = key(raw)
    if k in _BY_KEY:
        return _BY_KEY[k]
    if k.endswith("s") and k[:-1] in _BY_KEY:
        return _BY_KEY[k[:-1]]
    if k + "s" in _BY_KEY:
        return _BY_KEY[k + "s"]
    return raw.title() if raw.isupper() and len(raw) > 4 else raw
