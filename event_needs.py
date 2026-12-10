"""Hardcoded "event needs": routes a Zwift challenge/series (Power Play,
Zwiftmas, ...) asks you to complete within a time window.

Not to be confused with the planned group rides that the rest of the code
calls "events". A planned ride gets eventNeed when its route is one of these
routes and it starts inside that route's window (window start inclusive, end
exclusive). The rider must also not have completed the route inside the
window yet. This applies even if the rider already has the route badge.

Times are UTC. Completions are detected from ride-history-<rider>.json (see
completed_in_window in 3-build-csv.py). That data can lag behind or miss
rides, so MANUAL_COMPLETIONS lists completions to trust regardless.
"""
from datetime import datetime, timedelta, timezone


def _utc(s):
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)


# The events page (site/events.html) lists events in this order.
EVENT_NEEDS = []

# 24 Days of Zwiftmas, https://zwiftinsider.com/24-days-of-zwiftmas/ . Day N's
# route unlocks Dec N at 8am PST (16:00 UTC = 17:00 CET), and only rides on
# or after the unlock count. Every route stays open until 8am PST on Dec 25.
ZWIFTMAS_FIRST_UNLOCK = _utc('2026-12-01T16:00')
ZWIFTMAS_END = _utc('2026-12-25T16:00')
for day, route in enumerate([
    'Tempus Fugit',
    'Classique',  # "London Classique" in the Zwiftmas announcements
    'Fine and Sandy',
    'Grand Central Circuit',
    'The Epiloch',
    'Croissant',
    'Cobbled Climbs',
    'Innsbruckring',
    'Lutece Express',
    'Beach Island Loop',
    'Greater London Flat',
    'Neon Flats',
    'Lady Liberty',
    'Dùn Dash',
    'Three Village Loop',
    'Richmond Circuit',
    'Tour Of Tewit Well',
    'Hilly Route',
    'London Flat',
    "Sprinter's Playground",
    'Park Perimeter Loop',
    'Outer Scotland',
    'Two Village Loop',
    'Volcano Flat',
]):
    EVENT_NEEDS.append({
        'event': 'Zwiftmas',
        'label': 'zwiftmas',
        'route': route,
        'start': ZWIFTMAS_FIRST_UNLOCK + timedelta(days=day),
        'end': ZWIFTMAS_END,
    })

# Power Play, https://zwiftinsider.com/power-play/ . Each stage opens at
# 17:00 UTC on its start date. Make-up week ends 16:00 UTC on Dec 21.
POWER_PLAY_END = _utc('2026-12-21T16:00')
for route, start in [
    ('Watts the Limit',          '2026-11-16'),
    ('Sacré Trois!',             '2026-11-23'),
    ('Hilltop Hustle',           '2026-11-30'),
    ('4 x 4 Min Lightning Laps', '2026-12-07'),
]:
    EVENT_NEEDS.append({
        'event': 'Power Play',
        'label': 'power',  # shown in the eNEED column
        'route': route,
        'start': _utc(start + 'T17:00'),
        'end': POWER_PLAY_END,
    })

# rider -> set of (event, route) completed within the window that the ride
# history does not show, e.g. {'martin': {('Zwiftmas', 'Tempus Fugit')}}.
MANUAL_COMPLETIONS = {
    'nils': {
        # Ridden 2026-12-04, but the ride history only shows 4.1 km of the route.
        ('Zwiftmas', 'Tempus Fugit'),
        # Late join to a 70 min group workout on 2026-12-08. The GPS track
        # crosses the finish line, which is all Zwiftmas needs, but Zwift
        # logged no route moment and percentageCompleted 0 (the workout was
        # left early).
        ('Zwiftmas', 'Cobbled Climbs'),
        # Ridden 2026-12-10 and Zwift unlocked the Zwiftmas socks on it, but
        # the ride history shows only 11.6 of 12.8 km and no route moment
        # (Nils already had the route badge, so none was awarded).
        ('Zwiftmas', 'Beach Island Loop'),
    },
}
