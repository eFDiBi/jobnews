"""Backtest helpers: web enrichment + rescoring of the top-N jobs and the Markdown report."""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

EnrichFn = Callable[..., Awaitable[List[Dict[str, str]]]]

REPORT_SUFFIX = "Reporte_Calibracion_Backtest.md"


def sort_rows(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Scored rows by score desc (stable); rows without a numeric score go last."""
    scored = [r for r in rows if isinstance(r.get("score"), (int, float))]
    unscored = [r for r in rows if not isinstance(r.get("score"), (int, float))]
    scored.sort(key=lambda r: r["score"], reverse=True)
    return scored + unscored


async def enrich_and_rescore(
    brain: Any,
    cv_master: Dict[str, Any],
    rows: List[Dict[str, Any]],
    enrich_top: int,
    min_score: int,
    enrich_fn: EnrichFn,
) -> List[Dict[str, Any]]:
    """Read the full web description of the top ``enrich_top`` rows, then rescore them.

    ``rows`` must be sorted by score desc. Mirrors the legacy script: a failed rescore
    keeps the initial data; closed postings sort first, then by score desc.
    """
    scored = [r for r in rows if isinstance(r.get("score"), (int, float))]
    if enrich_top <= 0 or not scored:
        return rows
    top = scored[:enrich_top]
    jobs_to_visit = [
        {
            "company": r["company"],
            "role_title": r["role_title"],
            "url": r.get("url", ""),
            "raw_description": r.get("raw_description", ""),
        }
        for r in top
    ]
    enriched = await enrich_fn(jobs_to_visit, max_to_visit=enrich_top)
    for row, job in zip(top, enriched):
        row["web_enriched"] = job.get("enriched") == "true"
        row["is_closed"] = job.get("is_closed") == "true"
        if job.get("hiring_team_json"):
            row["hiring_team"] = json.loads(job["hiring_team_json"])
        note = job.get("web_status_note", "")
        if note:
            row["details"] = f"{note} | {row.get('details', '')}"
    try:
        logger.info("[Backtest] Re-scoring top %d after web read...", len(enriched))
        re_evals = await asyncio.to_thread(brain.evaluate_jobs_batch, cv_master, enriched, min_score)
        for row, job, ev in zip(top, enriched, re_evals):
            note = job.get("web_status_note", "")
            row["score"] = ev.score
            if row["is_closed"]:
                row["decision"] = "ignored"
            else:
                row["decision"] = "found" if ev.score >= min_score else "ignored"
            row["location_modality"] = ev.location_modality_details
            row["details"] = f"{note} {ev.job_key_extract}".strip() if note else ev.job_key_extract
            row["reasons"] = list(ev.match_reasons)
            row["red_flags"] = list(ev.red_flags) + (
                ["Vacante cerrada en el portal (No longer accepting applications)."]
                if row["is_closed"]
                else []
            )
    except Exception as exc:
        logger.warning(
            "[Backtest] Re-scoring of the top %d failed and is skipped (initial data kept): %s",
            len(enriched), str(exc)[:180],
        )
    # Legacy ordering: closed postings first, then score desc (reverse of (not closed, score)).
    return sorted(
        scored, key=lambda r: (not r.get("is_closed", False), r["score"]), reverse=True
    ) + [r for r in rows if r not in scored]


def render_report(rows: List[Dict[str, Any]], query: str, min_score: int) -> str:
    """Markdown ranking report (same layout as the legacy script)."""
    ranked = [r for r in rows if isinstance(r.get("score"), (int, float))]
    matches = [r for r in ranked if r["score"] >= min_score and not r.get("is_closed")]
    lines = [
        "# Reporte de Calibración Histórica (Backtest Gmail Alerts)",
        "",
        f"- **Query utilizada:** `{query}`",
        f"- **Total vacantes únicas analizadas:** {len(ranked)}",
        f"- **Vacantes abiertas que superaron umbral ({min_score}/100):** {len(matches)}",
        "",
        "## Ranking de Vacantes Evaluadas (De mayor a menor Score)",
        "",
    ]
    for idx, r in enumerate(ranked, start=1):
        if r.get("is_closed"):
            badge = "CERRADA"
        elif r["score"] >= min_score:
            badge = "MATCH"
        else:
            badge = "IGNORED"
        web_tag = " [Web Leída]" if r.get("web_enriched") else ""
        lines.append(f"### {idx}. [{badge} — {r['score']}/100]{web_tag} {r['role_title']} @ {r['company']}")
        if r.get("url"):
            lines.append(f"- **Link:** {r['url']}")
        if r.get("location_modality"):
            lines.append(f"- **Ubicación / Modalidad:** {r['location_modality']}")
        if r.get("hiring_team"):
            lines.append(
                "- **Hiring Team:** "
                + " | ".join(f"[{h['name']}]({h['url']})" for h in r["hiring_team"])
            )
        if r.get("details"):
            lines.append(f"- **Detalles:** {r['details']}")
        lines.append("- **Razones:** " + " | ".join(r.get("reasons", [])))
        if r.get("red_flags"):
            lines.append("- **Red Flags:** " + " | ".join(r["red_flags"]))
        lines.append("")
    return "\n".join(lines)


def write_report(
    rows: List[Dict[str, Any]],
    query: str,
    min_score: int,
    output_dir: Path,
    now: Optional[datetime] = None,
) -> Path:
    """Write the report under ``output_dir`` as ``YYYYMMDD_HHMM_Reporte_Calibracion_Backtest.md``."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = (now or datetime.now()).strftime("%Y%m%d_%H%M")
    path = output_dir / f"{stamp}_{REPORT_SUFFIX}"
    path.write_text(render_report(rows, query, min_score), encoding="utf-8")
    logger.info("[Backtest] Report saved to: %s", path)
    return path
