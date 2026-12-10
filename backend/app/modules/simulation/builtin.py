"""Built-in scenarios: the cinematic 'Global Crisis' demo (#148, #151)."""

from __future__ import annotations


def _interp(lat1, lon1, lat2, lon2, t: float):
    return (lat1 + (lat2 - lat1) * t, lon1 + (lon2 - lon1) * t)


def global_crisis_script() -> dict:
    """A 120-second global crisis playback: satellite anomalies (#143),
    synthetic camera network alerts (#144), global incidents (#145),
    virtual asset movement (#146), emergency scenario beats (#148)."""
    steps: list[dict] = []

    # T+0: situation opens — satellite feed anomaly over the Pacific
    steps.append(
        {
            "at": 0,
            "events": [
                {
                    "type": "sim_satellite",
                    "severity": "info",
                    "title": "Recon pass started: sector PAC-7",
                    "description": "Simulated satellite feed acquiring sector.",
                    "lat": 12.5,
                    "lon": 160.0,
                },
                {
                    "type": "sim_incident",
                    "severity": "moderate",
                    "title": "Unregistered signal detected — Pacific sector",
                    "description": "Synthetic intelligence: anomalous transmission.",
                    "lat": 13.1,
                    "lon": 161.2,
                },
            ],
        }
    )

    # T+10..T+50: asset ALPHA moves toward the signal (virtual asset movement #146)
    asset_start = (14.0, 155.0)
    asset_end = (13.2, 160.8)
    for i in range(5):
        t = (i + 1) / 5
        lat, lon = _interp(*asset_start, *asset_end, t)
        steps.append(
            {
                "at": 10 + i * 10,
                "events": [
                    {
                        "type": "sim_asset",
                        "severity": "info",
                        "title": f"ASSET-ALPHA position update ({int(t * 100)}%)",
                        "description": "Virtual asset en route to anomaly source.",
                        "lat": round(lat, 3),
                        "lon": round(lon, 3),
                        "raw": {"asset_id": "ALPHA", "progress": round(t, 2)},
                    }
                ],
            }
        )

    # T+30: synthetic camera network picks up vehicle activity (#144)
    steps.append(
        {
            "at": 30,
            "events": [
                {
                    "type": "sim_camera",
                    "severity": "minor",
                    "title": "CAM-SIM-04: convoy movement at cordon",
                    "description": "Synthetic camera network: multiple vehicles.",
                    "lat": 13.15,
                    "lon": 161.0,
                }
            ],
        }
    )

    # T+45: escalation — global security incident (#145)
    steps.append(
        {
            "at": 45,
            "events": [
                {
                    "type": "sim_incident",
                    "severity": "severe",
                    "title": "Escalation: armed incident at signal origin",
                    "description": "Global security incident simulated for demonstration.",
                    "lat": 13.1,
                    "lon": 161.2,
                },
                {
                    "type": "sim_emergency",
                    "severity": "severe",
                    "title": "Emergency protocol BRAVO declared",
                    "description": "Simulated emergency scenario activation.",
                    "lat": 13.1,
                    "lon": 161.2,
                },
            ],
        }
    )

    # T+60: second theater opens in Europe — cross-region tracking
    steps.append(
        {
            "at": 60,
            "events": [
                {
                    "type": "sim_incident",
                    "severity": "moderate",
                    "title": "Linked activity: Rotterdam port (correlated)",
                    "description": "Cross-region synthetic incident, correlated with PAC-7.",
                    "lat": 51.9,
                    "lon": 4.4,
                }
            ],
        }
    )

    # T+70..T+100: asset BRAVO shadows the Rotterdam site
    for i in range(3):
        t = (i + 1) / 3
        lat, lon = _interp(52.0, 3.8, 51.9, 4.4, t)
        steps.append(
            {
                "at": 70 + i * 15,
                "events": [
                    {
                        "type": "sim_asset",
                        "severity": "info",
                        "title": f"ASSET-BRAVO shadowing site ({int(t * 100)}%)",
                        "description": "Virtual asset tracking correlated site.",
                        "lat": round(lat, 3),
                        "lon": round(lon, 3),
                        "raw": {"asset_id": "BRAVO", "progress": round(t, 2)},
                    }
                ],
            }
        )

    # T+90: satellite constellation confirms both sites (#143)
    steps.append(
        {
            "at": 90,
            "events": [
                {
                    "type": "sim_satellite",
                    "severity": "moderate",
                    "title": "Constellation confirm: two sites active",
                    "description": "Simulated multi-satellite confirmation.",
                    "lat": 32.0,
                    "lon": 80.0,
                }
            ],
        }
    )

    # T+110: resolution
    steps.append(
        {
            "at": 110,
            "events": [
                {
                    "type": "sim_incident",
                    "severity": "info",
                    "title": "Sites secured — scenario complete",
                    "description": "Global crisis simulation finished.",
                    "lat": 13.1,
                    "lon": 161.2,
                }
            ],
        }
    )

    return {"duration_seconds": 120, "steps": steps}


BUILTIN_SCENARIOS: list[dict] = [
    {
        "key": "global-crisis",
        "name": "Global Crisis Demo",
        "description": (
            "120s cinematic playback: satellite anomalies, virtual asset movement, "
            "synthetic camera network, cross-region incidents (#143-#148)."
        ),
        "script": global_crisis_script(),
    },
]
