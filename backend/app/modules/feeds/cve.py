"""Public CVE threat intelligence feed (#90, #95).

NVD 2.0 API (no key): pulls CVEs published/modified in the last 24h and
normalizes them into `cve` events. Polls conservatively (NVD rate limits).
"""

import logging
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import utcnow
from app.models.event import Event
from app.modules.feeds.base import FeedCollector

logger = logging.getLogger(__name__)

API_URL = "https://services.nvd.nist.gov/rest/json/cves/2.0"
_RESULTS_PER_PAGE = 50


class CVEFeed(FeedCollector):
    key = "nvd-cve"
    name = "NVD CVE Threat Feed"
    source_type = "public"
    interval_setting = "feed_cve_interval"

    async def collect(self, session: AsyncSession) -> list[Event]:
        # NVD indexes by published date; fetch the last 24h window.
        end = datetime.now(timezone.utc)
        start = end - timedelta(hours=24)
        params = {
            "pubStartDate": start.strftime("%Y-%m-%dT%H:%M:%S.000"),
            "pubEndDate": end.strftime("%Y-%m-%dT%H:%M:%S.000"),
            "resultsPerPage": _RESULTS_PER_PAGE,
        }
        async with httpx.AsyncClient(timeout=45) as client:
            response = await client.get(API_URL, params=params)
            if response.status_code == 403:
                response.raise_for_status()
            response.raise_for_status()
            data = response.json()

        events: list[Event] = []
        for item in data.get("vulnerabilities", []):
            cve = item.get("cve", {})
            cve_id = cve.get("id")
            if not cve_id:
                continue
            metrics = (cve.get("metrics") or {})
            cvss_v31 = (metrics.get("cvssMetricV31") or [{}])[0].get("cvssData", {})
            score = cvss_v31.get("baseScore")
            severity = "info"
            if score is not None:
                severity = (
                    "critical" if score >= 9.0
                    else "severe" if score >= 7.0
                    else "moderate" if score >= 4.0
                    else "minor"
                )
            descriptions = cve.get("descriptions") or []
            description = next(
                (d.get("value") for d in descriptions if d.get("lang") == "en"), ""
            )
            published = cve.get("published")
            occurred_at = (
                datetime.fromisoformat(published.replace("Z", "+00:00")).replace(tzinfo=None)
                if published
                else utcnow()
            )
            events.append(
                Event(
                    source_key=self.key,
                    type="cve",
                    severity=severity,
                    title=f"{cve_id}: {description[:80]}",
                    description=description[:500],
                    occurred_at=occurred_at,
                    confidence=0.95,
                    dedup_key=f"nvd:{cve_id}",
                    raw={
                        "cve_id": cve_id,
                        "cvss_score": score,
                        "cvss_vector": cvss_v31.get("vectorString"),
                        "url": f"https://nvd.nist.gov/vuln/detail/{cve_id}",
                    },
                )
            )
        return events
