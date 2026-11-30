import json
import os
import re
import requests
from bs4 import BeautifulSoup
from google import genai
from supabase import create_client

SUPABASE_URL = os.environ["SUPABASE_URL"]
SUPABASE_KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
}

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)
ai_client = genai.Client(api_key=GEMINI_API_KEY)


def clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def fetch_existing_titles() -> set[str]:
    res = supabase.table("policies").select("title").execute()
    return {clean_text(row.get("title", "")).lower() for row in (res.data or []) if row.get("title")}


def scrape_generic_portal(
    url: str,
    base_url: str,
    authority: str,
    country: str,
    domain: str,
    default_sector: str,
    state: str,
    keywords: tuple[str, ...],
    limit: int = 8,
) -> list[dict]:
    items = []
    try:
        resp = requests.get(url, headers=HEADERS, timeout=25)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        seen_local = set()

        for a in soup.find_all("a", href=True):
            title = clean_text(a.get_text())
            if len(title) < 22 or len(title) > 240:
                continue
            if not any(k in title.lower() for k in keywords):
                continue
            if title.lower() in seen_local:
                continue
            seen_local.add(title.lower())

            href = a["href"].strip()
            if not href.startswith("http"):
                href = f"{base_url.rstrip('/')}/{href.lstrip('/')}"

            sector = "EPR Regulations" if "epr" in title.lower() else default_sector
            items.append({
                "title": title,
                "authority": authority,
                "sector": sector,
                "state": state,
                "status": "Active",
                "source_url": href,
                "domain": domain,
                "country": country,
            })
    except Exception as exc:
        print(f"[{country} | {authority}] Warning scraping {url}: {exc}")

    return items[:limit]


def gather_all_candidates() -> list[dict]:
    india_re_kw = ("solar", "wind", "hybrid", "bess", "storage", "green", "tariff", "rfs", "mnre", "seci", "policy", "guideline", "order")
    india_plastic_kw = ("epr", "plastic", "pwm", "pibo", "pwp", "recycler", "waste", "notification", "guideline", "circular")
    uae_plastic_kw = ("plastic", "waste", "epr", "recycl", "circular", "environment", "single-use", "packaging", "law", "resolution", "sustainability")
    uae_re_kw = ("energy", "solar", "clean", "renewable", "hydrogen", "net zero", "grid", "sustainability", "efficiency", "policy", "strategy")

    candidates = []

    # --- INDIA: Renewable Energy ---
    candidates += scrape_generic_portal(
        url="https://www.seci.co.in/latest-news",
        base_url="https://www.seci.co.in",
        authority="SECI",
        country="India",
        domain="renewable_energy",
        default_sector="Tenders & Notifications",
        state="All India",
        keywords=india_re_kw,
    )
    candidates += scrape_generic_portal(
        url="https://mnre.gov.in/",
        base_url="https://mnre.gov.in",
        authority="MNRE",
        country="India",
        domain="renewable_energy",
        default_sector="Government Notifications",
        state="All India",
        keywords=india_re_kw,
    )

    # --- INDIA: Plastic Recycling ---
    candidates += scrape_generic_portal(
        url="https://cpcb.nic.in/plastic-waste/",
        base_url="https://cpcb.nic.in",
        authority="CPCB",
        country="India",
        domain="plastic_recycling",
        default_sector="Government Notifications",
        state="All India",
        keywords=india_plastic_kw,
    )
    candidates += scrape_generic_portal(
        url="https://epr.cpcb.gov.in/",
        base_url="https://epr.cpcb.gov.in",
        authority="CPCB",
        country="India",
        domain="plastic_recycling",
        default_sector="EPR Regulations",
        state="All India",
        keywords=india_plastic_kw,
    )

    # --- UAE: Plastic Recycling, EPR & Waste Management ---
    candidates += scrape_generic_portal(
        url="https://www.moccae.gov.ae/en/media-center/news.aspx",
        base_url="https://www.moccae.gov.ae",
        authority="MOCCAE",
        country="UAE",
        domain="plastic_recycling",
        default_sector="Waste Management Rules",
        state="Federal (All Emirates)",
        keywords=uae_plastic_kw,
    )
    candidates += scrape_generic_portal(
        url="https://www.dm.gov.ae/",
        base_url="https://www.dm.gov.ae",
        authority="Dubai Municipality",
        country="UAE",
        domain="plastic_recycling",
        default_sector="Government Notifications",
        state="Dubai",
        keywords=uae_plastic_kw,
    )

    # --- UAE: Renewable & Clean Energy ---
    candidates += scrape_generic_portal(
        url="https://www.moei.gov.ae/en/media-center/news",
        base_url="https://www.moei.gov.ae",
        authority="MoEI",
        country="UAE",
        domain="renewable_energy",
        default_sector="Government Notifications",
        state="Federal (All Emirates)",
        keywords=uae_re_kw,
    )

    return candidates


def summarize_policy(item: dict) -> tuple[str, str]:
    jurisdiction_context = (
        "Indian enterprises (developers, IPPs, EPCs for renewable_energy; PIBOs, recyclers/PWPs, packaging firms for plastic_recycling)"
        if item["country"] == "India"
        else "UAE businesses & free-zone enterprises (clean energy developers, C&I solar adopters for renewable_energy; FMCG importers, retailers, waste management & recycling operators for plastic_recycling, noting MOCCAE, Tadweer PRO, and Dubai/Abu Dhabi municipal compliance)"
    )

    prompt = f"""
You are a B2B regulatory intelligence analyst.
Analyze this policy item:
Country: {item['country']}
Domain: {item['domain']}
Authority: {item['authority']}
Title: {item['title']}
Source URL: {item['source_url']}

Return ONLY valid JSON with two keys:
- "summary": 2 concise sentences explaining what this regulation or notification covers in plain English.
- "market_impact": 2 concise sentences explaining operational, compliance, or commercial impact for {jurisdiction_context}.
"""
    try:
        response = ai_client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
        )
        raw = (response.text or "").strip()
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.DOTALL).strip()
        parsed = json.loads(raw)
        summary = clean_text(parsed.get("summary", "")) or item["title"]
        market_impact = clean_text(parsed.get("market_impact", "")) or "Review official notification for compliance requirements and timelines."
        return summary, market_impact
    except Exception as exc:
        print(f"[Gemini] Fallback summary for '{item['title']}': {exc}")
        return (
            f"Official update issued by {item['authority']} ({item['country']}) regarding {item['title']}.",
            "Check official notification details to assess compliance deadlines and operational impact.",
        )


def run():
    existing_titles = fetch_existing_titles()
    candidates = gather_all_candidates()
    inserted = 0

    for item in candidates:
        key = clean_text(item["title"]).lower()
        if key in existing_titles:
            continue

        summary, market_impact = summarize_policy(item)
        row = {
            **item,
            "summary": summary,
            "market_impact": market_impact,
        }
        supabase.table("policies").insert(row).execute()
        existing_titles.add(key)
        inserted += 1
        print(f"Inserted [{item['country']} | {item['domain']}]: {item['title']}")

    print(f"Sync complete. New policies inserted: {inserted}")


if __name__ == "__main__":
    run()
