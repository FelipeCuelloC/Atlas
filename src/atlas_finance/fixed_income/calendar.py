from __future__ import annotations

import json
from datetime import date, datetime
from html.parser import HTMLParser
from urllib.parse import urljoin

from atlas_finance.fixed_income import FixedIncomeError
from atlas_finance.fixed_income.parsers import text


class DrupalSettings(HTMLParser):
    def __init__(self):
        super().__init__()
        self.capture = False
        self.parts = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "script":
            self.capture = values.get("data-drupal-selector") == "drupal-settings-json"

    def handle_endtag(self, tag):
        if tag == "script":
            self.capture = False

    def handle_data(self, data):
        if self.capture:
            self.parts.append(data)


def parse_banrep_calendar(raw: bytes) -> list[dict]:
    reader = DrupalSettings()
    try:
        reader.feed(raw.decode("utf-8"))
        settings = json.loads("".join(reader.parts))
        calendars = settings["fullCalendarView"]
        if isinstance(calendars, dict):
            calendars = list(calendars.values())
        result = {}
        for item in calendars:
            options = json.loads(item["calendar_options"])
            if options.get("timeZone") != "America/Bogota":
                raise FixedIncomeError("Calendario Banrep: zona horaria no acreditada")
            for event in options["events"]:
                title = text(event["title"])
                if "minutas" in title:
                    kind = "minutes_release"
                elif "decision" in title and "tasa" in title:
                    kind = "policy_decision"
                else:
                    continue
                start = event["start"]
                day = date.fromisoformat(start[:10])
                hour = None
                if "T" in start and not event.get("allDay"):
                    hour = datetime.fromisoformat(start).strftime("%H:%M:%S")
                url = urljoin("https://www.banrep.gov.co/", event["url"])
                if not url.startswith("https://www.banrep.gov.co/es/noticias/"):
                    raise FixedIncomeError("Evento Banrep con enlace no oficial")
                eid = str(event["eid"])
                if not eid.isdigit():
                    raise FixedIncomeError("Evento sin identificador oficial")
                normalized = {
                    "event_id": "banrep_" + eid,
                    "title": event["title"],
                    "kind": kind,
                    "event_date": day.isoformat(),
                    "event_time": hour,
                    "timezone": "America/Bogota",
                    "event_url": url,
                    "status": "scheduled",
                }
                if eid in result and result[eid] != normalized:
                    raise FixedIncomeError("Evento Banrep contradictorio en calendario")
                result[eid] = normalized
        if not result:
            raise FixedIncomeError("Calendario Banrep sin eventos reconocidos")
        return sorted(result.values(), key=lambda e: (e["event_date"], e["event_id"]))
    except (UnicodeError, ValueError, KeyError, TypeError) as exc:
        raise FixedIncomeError(f"Calendario Banrep inválido o bloqueo de acceso: {exc}") from exc
