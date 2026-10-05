from __future__ import annotations

import json
import re
from datetime import date, datetime
from html.parser import HTMLParser
from urllib.parse import urljoin

from atlas_finance.fixed_income import FixedIncomeError
from atlas_finance.fixed_income.parsers import text


class DaneCalendar(HTMLParser):
    def __init__(self):
        super().__init__()
        self.link = None
        self.parts = []
        self.events = {}

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "a" and "cal_titlelink" in values.get("class", "").split():
            self.link = values.get("href", "")
            self.parts = []

    def handle_data(self, data):
        if self.link is not None:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag != "a" or self.link is None:
            return
        title = " ".join("".join(self.parts).split())
        if text(title) == "indice de precios al consumidor (ipc)":
            match = re.fullmatch(
                r"/index.php/calendario/icalrepeat.detail/(\d{4})/(\d{2})/(\d{2})/(\d+)/-/"
                r"indice-de-precios-al-consumidor-ipc",
                self.link,
            )
            if not match:
                raise FixedIncomeError("Calendario DANE: enlace IPC no reconocido")
            year, month, day, eid = match.groups()
            event = {
                "event_id": "dane_" + eid,
                "title": title,
                "kind": "ipc_release",
                "event_date": date(int(year), int(month), int(day)).isoformat(),
                "event_time": None,
                "timezone": "America/Bogota",
                "event_url": "https://www.dane.gov.co" + self.link,
                "status": "scheduled",
            }
            if eid in self.events and self.events[eid] != event:
                raise FixedIncomeError("Calendario DANE: evento contradictorio")
            self.events[eid] = event
        self.link = None


def parse_dane_calendar(raw: bytes) -> list[dict]:
    parser = DaneCalendar()
    try:
        parser.feed(raw.decode("utf-8"))
        if not parser.events:
            raise FixedIncomeError("Calendario DANE sin evento IPC confirmado; revisar vigencia")
        return sorted(parser.events.values(), key=lambda e: (e["event_date"], e["event_id"]))
    except (UnicodeError, ValueError) as exc:
        raise FixedIncomeError(f"Calendario DANE inválido: {exc}") from exc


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
