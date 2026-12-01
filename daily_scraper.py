import json
import os
import re
import time
from datetime import date
import requests
from bs4 import BeautifulSoup
from google import genai
from supabase import create_client

SUPABASE_URL = os.environ["SUPABASE_URL"]
SUPABASE_KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/128.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)
ai_client = genai.Client(api_key=GEMINI_API_KEY)


def clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def fetch_existing_titles() -> set[str]:
    res = supabase.table("policies").select("title").execute()
    return {
        clean_text(row.get("title", "")).lower()
        for row in (res.data or [])
        if row.get("title")
    }


def fetch_with_retry(url: str, retries: int = 2, timeout: int = 25) -> requests.Response | None:
    for attempt in range(retries + 1):
        try:
            resp = requests.get(url, headers=HEADERS, timeout=timeout)
            resp.raise_for_status()
            return resp
        except Exception as exc:
            if attempt == retries:
                print(f"[Fetch Error] {url} -> {exc}")
                return None
            time.sleep(2)
    return None


def scrape_portal(
    url: str,
    base_url: str,
    authority: str,
    country: str,
    domain: str,
    default_sector: str,
    state: str,
    keywords: tuple[str, ...],
    limit: int = 6,
) -> list[dict]:
    resp = fetch_with_retry(url)
    if not resp:
        return []

    soup = BeautifulSoup(resp.text, "html.parser")
    items = []
    seen_local = set()

    ignore_phrases = (
        "shortlisted for interview",
        "provisionally selected",
        "walk-in-interview",
        "recruitment",
        "career",
        "click here",
        "read more",
        "view all",
        "download pdf",
    )

    for a in soup.find_all("a", href=True):
        title = clean_text(a.get_text())
        lower_title = title.lower()

        if len(title) < 24 or len(title) > 250:
            continue
        if any(bad in lower_title for bad in ignore_phrases):
            continue
        if not any(kw in lower_title for kw in keywords):
            continue
        if lower_title in seen_local:
            continue

        seen_local.add(lower_title)

        href = a["href"].strip()
        if href.startswith("javascript:") or href == "#":
            continue
        if not href.startswith("http"):
            href = f"{base_url.rstrip('/')}/{href.lstrip('/')}"

        items.append({
            "title": title,
            "authority": authority,
            "sector": default_sector,
            "state": state,
            "effective_date": date.today().isoformat(),
            "status": "Active",
            "source_url": href,
            "domain": domain,
            "country": country,
        })

    return items[:limit]


def gather_all_candidates() -> list[dict]:
    candidates = []

    # ==========================================================
    # 1. SUSTAINABILITY & ESG (India + UAE)
    # ==========================================================
    candidates += scrape_portal(
        url="https://cpcb.nic.in/plastic-waste/",
        base_url="https://cpcb.nic.in",
        authority="CPCB",
        country="India",
        domain="sustainability_esg",
        default_sector="EPR & Environmental Rules",
        state="All India",
        keywords=("epr", "plastic", "pwm", "pibo", "waste", "esg", "emission", "circular", "notification", "guideline"),
    )
    candidates += scrape_portal(
        url="https://www.moccae.gov.ae/en/media-center/news-and-media",
        base_url="https://www.moccae.gov.ae",
        authority="MOCCAE",
        country="UAE",
        domain="sustainability_esg",
        default_sector="Environmental & Circular Economy",
        state="Federal (All Emirates)",
        keywords=("plastic", "waste", "epr", "recycl", "circular", "environment", "sustainability", "climate", "resolution"),
    )

    # ==========================================================
    # 2. RENEWABLE ENERGY (India + UAE)
    # ==========================================================
    candidates += scrape_portal(
        url="https://www.seci.co.in/latest-news",
        base_url="https://www.seci.co.in",
        authority="SECI",
        country="India",
        domain="renewable_energy",
        default_sector="Tenders & Policy Guidelines",
        state="All India",
        keywords=("solar", "wind", "hybrid", "bess", "storage", "green", "hydrogen", "tariff", "rfs", "guideline", "empanelment"),
    )
    candidates += scrape_portal(
        url="https://mnre.gov.in/",
        base_url="https://mnre.gov.in",
        authority="MNRE",
        country="India",
        domain="renewable_energy",
        default_sector="Government Notifications",
        state="All India",
        keywords=("solar", "wind", "almm", "green hydrogen", "bioenergy", "renewable", "policy", "guideline", "order", "scheme"),
    )
    candidates += scrape_portal(
        url="https://www.moei.gov.ae/en/media-center/news",
        base_url="https://www.moei.gov.ae",
        authority="MoEI",
        country="UAE",
        domain="renewable_energy",
        default_sector="Clean Energy & Grid",
        state="Federal (All Emirates)",
        keywords=("energy", "solar", "clean", "renewable", "hydrogen", "net zero", "grid", "strategy", "sustainability"),
    )

    # ==========================================================
    # 3. MANUFACTURING & CHEMICALS (India + UAE)
    # ==========================================================
    candidates += scrape_portal(
        url="https://www.bis.gov.in/",
        base_url="https://www.bis.gov.in",
        authority="BIS",
        country="India",
        domain="manufacturing_chemicals",
        default_sector="Quality Control & Standards",
        state="All India",
        keywords=("qco", "quality control", "chemical", "standard", "manufacturing", "notification", "order", "polymer"),
    )
    candidates += scrape_portal(
        url="https://moiat.gov.ae/en/media-center/news",
        base_url="https://moiat.gov.ae",
        authority="MoIAT",
        country="UAE",
        domain="manufacturing_chemicals",
        default_sector="Industrial & ICV Rules",
        state="Federal (All Emirates)",
        keywords=("industrial", "icv", "manufacturing", "standard", "chemical", "factory", "operation 300bn", "compliance"),
    )

    # ==========================================================
    # 4. FINANCE & FINTECH (India + UAE)
    # ==========================================================
    candidates += scrape_portal(
        url="https://www.rbi.org.in/Scripts/NotificationUser.aspx",
        base_url="https://www.rbi.org.in",
        authority="RBI",
        country="India",
        domain="finance_fintech",
        default_sector="Banking & FinTech Directives",
        state="All India",
        keywords=("fintech", "payment", "digital lending", "kyc", "cyber", "nbfc", "master direction", "directions", "fema"),
    )
    candidates += scrape_portal(
        url="https://www.centralbank.ae/en/news-and-publications/news-and-insights/",
        base_url="https://www.centralbank.ae",
        authority="CBUAE",
        country="UAE",
        domain="finance_fintech",
        default_sector="Financial & Open Finance Rules",
        state="Federal (All Emirates)",
        keywords=("open finance", "fintech", "aml", "payment", "regulation", "virtual", "bank", "sandbox", "circular"),
    )

    # ==========================================================
    # 5. PHARMA & BIOTECH (India + UAE)
    # ==========================================================
    candidates += scrape_portal(
        url="https://cdsco.gov.in/opencms/opencms/en/Notifications/Public-Notices/",
        base_url="https://cdsco.gov.in",
        authority="CDSCO",
        country="India",
        domain="pharma_biotech",
        default_sector="Drug & GMP Notifications",
        state="All India",
        keywords=("drug", "pharma", "schedule m", "gmp", "clinical", "medical device", "biotech", "notice", "circular"),
    )
    candidates += scrape_portal(
        url="https://mohap.gov.ae/en/media-center/news",
        base_url="https://mohap.gov.ae",
        authority="MoHAP / EDE",
        country="UAE",
        domain="pharma_biotech",
        default_sector="Pharma & Healthcare Compliance",
        state="Federal (All Emirates)",
        keywords=("drug", "pharma", "medical", "healthcare", "clinical", "biotech", "registration", "regulation"),
    )

    # ==========================================================
    # 6. AI & TECHNOLOGY (India + UAE)
    # ==========================================================
    candidates += scrape_portal(
        url="https://www.meity.gov.in/",
        base_url="https://www.meity.gov.in",
        authority="MeitY",
        country="India",
        domain="ai_technology",
        default_sector="AI & Data Protection",
        state="All India",
        keywords=("ai", "artificial intelligence", "dpdp", "data", "cyber", "cert-in", "it rules", "advisory", "digital"),
    )
    candidates += scrape_portal(
        url="https://www.digitaldubai.ae/newsroom",
        base_url="https://www.digitaldubai.ae",
        authority="Digital Dubai",
        country="UAE",
        domain="ai_technology",
        default_sector="AI & Data Governance",
        state="Dubai",
        keywords=("ai", "artificial intelligence", "data", "cyber", "digital", "governance", "seal", "policy", "standard"),
    )

    return candidates


def summarize_policy(item: dict) -> tuple[str, str]:
    sector_audience = {
        "sustainability_esg": "sustainability teams, PIBOs, waste operators, and ESG compliance leaders",
        "renewable_energy": "solar/wind developers, IPPs, EPC contractors, and corporate clean-energy buyers",
        "manufacturing_chemicals": "industrial manufacturers, chemical importers, plant EHS heads, and quality managers",
        "finance_fintech": "banks, NBFCs, payment aggregators, FinTech founders, and risk/AML compliance officers",
        "pharma_biotech": "pharmaceutical manufacturers, QA/RA heads, biotech firms, and medical device importers",
        "ai_technology": "AI product teams, SaaS companies, DPOs, and enterprise technology leaders",
    }.get(item["domain"], "enterprise compliance and operations leaders")

    prompt = f"""
You are a senior B2B regulatory intelligence analyst covering {item['country']}.
Analyze this regulatory update:
- Country: {item['country']}
- Sector Domain: {item['domain']}
- Authority: {item['authority']}
- Title: {item['title']}
- Official URL: {item['source_url']}

Return ONLY valid JSON with two keys:
1. "summary": 2 crisp, plain-English sentences explaining what this notification, circular, or policy introduces.
2. "market_impact": 2 crisp sentences explaining the concrete operational, compliance, or commercial impact for {sector_audience} in {item['country']}.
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
        market_impact = (
            clean_text(parsed.get("market_impact", ""))
            or f"Review official {item['authority']} guidance to assess applicability and compliance timelines."
        )
        return summary, market_impact
    except Exception as exc:
        print(f"[Gemini Fallback] {item['title'][:50]} -> {exc}")
        return (
            f"Official update issued by {item['authority']} ({item['country']}) regarding {item['title']}.",
            f"Organizations operating in {item['country']} should review this notice for compliance obligations and deadlines.",
        )


def run():
    existing_titles = fetch_existing_titles()
    candidates = gather_all_candidates()
    india_inserted = 0
    uae_inserted = 0
    errors = []

    for item in candidates:
        key = clean_text(item["title"]).lower()
        if key in existing_titles:
            continue

        try:
            summary, market_impact = summarize_policy(item)
            row = {
                **item,
                "summary": summary,
                "market_impact": market_impact,
            }
            supabase.table("policies").insert(row).execute()
            existing_titles.add(key)

            if item["country"] == "UAE":
                uae_inserted += 1
            else:
                india_inserted += 1

            print(f"[INSERTED] {item['country']} | {item['domain']} | {item['title']}")
            time.sleep(0.5)  # Gentle rate-limit buffer for Gemini free tier
        except Exception as exc:
            err_msg = f"{item['authority']}: {exc}"
            errors.append(err_msg)
            print(f"[INSERT ERROR] {err_msg}")

    # Record daily heartbeat in sync_logs so Supabase stays active & auditable
    try:
        supabase.table("sync_logs").insert({
            "status": "partial" if errors else "success",
            "india_inserted": india_inserted,
            "uae_inserted": uae_inserted,
            "notes": (
                f"Checked {len(candidates)} items across 6 sectors (India & UAE). "
                + (f"Errors: {len(errors)}" if errors else "All clean.")
            ),
        }).execute()
    except Exception as exc:
        print(f"[Sync Log Warning] {exc}")

    print(
        f"Sync finished | Candidates checked: {len(candidates)} | "
        f"India inserted: {india_inserted} | UAE inserted: {uae_inserted}"
    )


if __name__ == "__main__":
    run()
