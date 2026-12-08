"""Taqwim (تقويم, calendar): a person's calendars and to-dos (docs/calendar.md).

``ics`` reads and writes iCalendar, ``remote`` fetches an ICS feed and talks to one
CalDAV calendar through ``net_guard``, ``store`` keeps each person's sources,
cached events and to-dos in ``private/<sha256(owner)>/calendar.sqlite3``, and
``service`` puts them together for the routes and the agent's tools.
"""
