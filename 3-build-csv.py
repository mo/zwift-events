#!/usr/bin/env python3
import csv
import json
import os
import re
import shutil
import unicodedata
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from shared import is_interesting
from event_needs import EVENT_NEEDS, MANUAL_COMPLETIONS

CET = ZoneInfo('Europe/Paris')

# ZwiftInsider drops the "Watopia " prefix from route slugs
URL_SLUG_OVERRIDES = {
    'London PRL Full':        'the-prl-full',
    'London PRL Half':        'the-prl-half',
    'Watopia Figure 8':       'figure-8',
    'Watopia Flat Route':     'flat-route',
    'Watopia Hilly Route':    'hilly-route',
    'Watopia Mountain 8':     'mountain-8',
    'Watopia Mountain Route': 'mountain-route',
    'Watopia Pretzel':        'the-pretzel',
}

def route_url(name):
    if name in URL_SLUG_OVERRIDES:
        return f'https://zwiftinsider.com/route/{URL_SLUG_OVERRIDES[name]}/'
    slug = unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode().lower()
    slug = re.sub(r"[^a-z0-9 -]", '', slug)  # strip apostrophes, etc.
    slug = re.sub(r' +', '-', slug.strip())
    return f'https://zwiftinsider.com/route/{slug}/'

def fmt_time(iso):
    dt = datetime.fromisoformat(iso.replace('Z', '+00:00'))
    return dt.astimezone(CET).strftime('%Y-%m-%d %H:%M')

with open('events.json') as f:
    events = json.load(f)

with open('game.json') as f:
    game = json.load(f)

RIDERS = ['martin', 'nils', 'magnus']

completed_by_rider = {}
for rider in RIDERS:
    try:
        with open(f'completed-routes-{rider}.json') as f:
            completed_by_rider[rider] = json.load(f)
    except FileNotFoundError:
        # Fall back to the legacy single-rider file (martin's list).
        with open('completed-routes.json') as f:
            completed_by_rider[rider] = json.load(f)

try:
    with open('route-events.json') as f:
        route_events = json.load(f)
except FileNotFoundError:
    route_events = {}

count_time = datetime.now(timezone.utc)

def recent_event_count(route_name, days=90):
    cutoff = count_time - timedelta(days=days)
    entries = route_events.get(route_name, [])
    return sum(
        1 for e in entries
        if datetime.fromisoformat(e['eventStart'].replace('Z', '+00:00')) >= cutoff
    )

def load_ride_history(rider):
    try:
        with open(f'ride-history-{rider}.json') as f:
            return [ride for day in json.load(f) for ride in day['rides']]
    except FileNotFoundError:
        return []

route_by_name = {r['name']: r for r in game['ROUTES']['ROUTE']}

def completion_time(need, rides):
    """startTime of the first ride in the window that finished need['route'], or None.

    A ride counts if Zwift logged the route-completion moment, or if it was a
    group ride on the route that Zwift marked as completed (a late join within
    the first 30 minutes still counts). Zwift skips the moment when the rider
    already has the badge, so a ride on the route at least as long as the
    route also counts (with 3% slack, since the history stores distances
    rounded to 0.1 km). A Zwiftmas route also counts if Zwift unlocked a
    Zwiftmas reward on the ride (rewards come for finishing Zwiftmas routes).
    """
    route_km = float(route_by_name.get(need['route'], {}).get('distanceInMeters', 0)) / 1000
    for ride in sorted(rides, key=lambda r: r.get('startTime', '')):
        if ride.get('routeName') != need['route'] or 'startTime' not in ride:
            continue
        start = datetime.fromisoformat(ride['startTime'].replace('Z', '+00:00'))
        if not need['start'] <= start < need['end']:
            continue
        got_moment = any(m['type'] == 'route' and m['text'] == need['route'] for m in ride.get('notableMoments', []))
        got_reward = need['event'] == 'Zwiftmas' and any(
            m['type'] == 'unlock' and m['text'].startswith('Unlock: ZWIFTMAS') for m in ride.get('notableMoments', []))
        if got_moment or got_reward or ride.get('eventCompleted') or (route_km and ride.get('distanceKm', 0) >= 0.97 * route_km):
            return ride['startTime']
    return None

def event_completions(rider):
    """(event, route) -> completion startTime, or 'manual', for each completed need."""
    manual = MANUAL_COMPLETIONS.get(rider, set())
    rides = load_ride_history(rider)
    completions = {}
    for need in EVENT_NEEDS:
        key = (need['event'], need['route'])
        done = 'manual' if key in manual else completion_time(need, rides)
        if done:
            completions[key] = done
    return completions

completions_by_rider = {rider: event_completions(rider) for rider in RIDERS}

def open_event_needs(rider):
    done = completions_by_rider[rider]
    return [need for need in EVENT_NEEDS if (need['event'], need['route']) not in done]

def iso_utc(dt):
    return dt.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

def write_event_needs_json(path):
    """Per-event route list with each rider's completion, for site/events.html."""
    events_out = {}
    for need in EVENT_NEEDS:
        ev = events_out.setdefault(need['event'], {'event': need['event'], 'end': iso_utc(need['end']), 'routes': []})
        ev['routes'].append({
            'route': need['route'],
            'url': route_url(need['route']),
            'start': iso_utc(need['start']),
            'completed': {
                rider: completions_by_rider[rider].get((need['event'], need['route']))
                for rider in RIDERS
            },
        })
    with open(path, 'w') as f:
        json.dump({'riders': RIDERS, 'events': list(events_out.values())}, f, indent=2, ensure_ascii=False)
    print(f'Wrote {path}')

write_event_needs_json(os.path.join('site', 'event-needs.json'))

def event_need_for(event, route_name, needs):
    """eNEED label(s) of the challenges this planned ride counts for, or ''."""
    start = datetime.fromisoformat(event.get('eventStart', '').replace('Z', '+00:00'))
    return ' + '.join(
        need['label'] for need in needs
        if need['route'] == route_name and need['start'] <= start < need['end']
    )

all_completed_by_rider = {rider: set(routes) for rider, routes in completed_by_rider.items()}

def canonical_route_name(route_name):
    if route_name == "Watopia Flat Route":
        return "Flat Route"
    if route_name == "Watopia Hilly Route":
        return "Hilly Route"
    return route_name

def is_completed(route_name, all_completed):
    return route_name in all_completed

route_map = {r['signature']: r for r in game['ROUTES']['ROUTE']}

EVENT_TYPE_LABELS = {
    'GROUP_RIDE': 'RIDE',
    'GROUP_WORKOUT': 'WRKO',
}

FIELDS = ['start', 'eventName', 'routeName', 'routeLength', 'routeElevation', 'routeBadge', 'eventType',
          'routeMap', 'duration', 'length', 'elevPerKm', 'events3M', 'events6M', 'laps', 'ruleSet', 'routeUrl',
          'eventOnly', 'xp', 'hasRouteBadge', 'eventNeed']

# note that "Repack Rush" is a very special route that you can get an achievement for even though it doesn't really
# have a normal route badge. Also there is a special case for "Handful of Gravel" vs "Handful of Gravel (cycling)".
def has_route_badge(route):
    loc_key = route.get('locKey', '')
    return (
        'xp' in route
        and int(route.get('sports', '0')) & 1
        and route.get('zwiftEventOnly') != '1'
        and loc_key.startswith('LOC_ROUTE_')
        and 'PORTAL' not in loc_key
    )

MAP_TO_WORLD = {
    'WATOPIA': 'Watopia',
    'LONDON': 'London',
    'RICHMOND': 'Richmond',
    'NEWYORK': 'New York',
    'INNSBRUCK': 'Innsbruck',
    'FRANCE': 'France',
    'PARIS': 'Paris',
    'MAKURIISLANDS': 'Makuri Islands',
    'SCOTLAND': 'Scotland',
    'YORKSHIRE': 'Yorkshire',
    'CRITCITY': 'Crit City',
    'BOLOGNATT': 'Bologna TT',
    'GRAVEL MOUNTAIN': 'Gravel Mountain',
}

for rider in RIDERS:
    all_completed = all_completed_by_rider[rider]
    out_dir = os.path.join('site', rider)
    os.makedirs(out_dir, exist_ok=True)

    needs = open_event_needs(rider)
    print(f'{rider}: {len(needs)} open event needs')

    rows_written = 0
    with open(os.path.join(out_dir, 'upcoming-banded.csv'), 'w', newline='') as f:
        writer = csv.writer(f)
        for event in events:
            if not is_interesting(event):
                continue
            route = route_map.get(str(event.get('routeId', '')), {})
            route_name = route.get('name', '')
            subgroups = event.get('eventSubgroups', [])
            all_rules = set(event.get('rulesSet', []))
            for sg in subgroups:
                all_rules.update(sg.get('rulesSet', []))
            rules = '|'.join(sorted(all_rules))
            raw_type = event.get('eventType', '')
            event_type = EVENT_TYPE_LABELS.get(raw_type, raw_type)
            route_length_km = round(float(route.get('distanceInMeters', 0)) / 1000, 1)
            route_elev_m = round(float(route.get('ascentInMeters', 0)))
            elev_per_km = round(route_elev_m / route_length_km, 1) if route_length_km else ''
            writer.writerow([
                fmt_time(event.get('eventStart', '')),
                event.get('name', ''),
                route_name,
                route_length_km,
                route_elev_m,
                '' if is_completed(route_name, all_completed) else 'n/a' if not has_route_badge(route) else 'NEED',
                event_type,
                route.get('map', ''),
                event.get('durationInSeconds', 0) // 60,
                round(event.get('distanceInMeters', 0) / 1000, 1),
                elev_per_km,
                recent_event_count(route_name),
                recent_event_count(route_name, 180),
                event.get('laps', ''),
                rules,
                route_url(route_name),
                'yes' if route.get('eventOnly') == '1' else '',
                route.get('xp', ''),
                'yes' if has_route_badge(route) else '',
                event_need_for(event, route_name, needs),
            ])
            rows_written += 1

    print(f'Wrote {rows_written} rows to {out_dir}/upcoming-banded.csv')

    # --- badges.json ---

    worlds = {}
    for r in game['ROUTES']['ROUTE']:
        if not has_route_badge(r):
            continue
        map_key = r.get('map', '')
        world = MAP_TO_WORLD.get(map_key, map_key)
        if not world:
            continue
        route_name = r['name']
        worlds.setdefault(world, []).append({
            'name': route_name,
            'completed': route_name in all_completed,
            'distanceKm': round(float(r.get('distanceInMeters', 0)) / 1000, 1),
            'elevationM': round(float(r.get('ascentInMeters', 0))),
            'events3M': recent_event_count(route_name),
            'events6M': recent_event_count(route_name, 180),
            'url': route_url(route_name),
        })

    badges = []
    for world, routes in worlds.items():
        routes_sorted = sorted(routes, key=lambda r: r['name'])
        completed_count = sum(1 for r in routes_sorted if r['completed'])
        badges.append({
            'world': world,
            'completedCount': completed_count,
            'totalCount': len(routes_sorted),
            'routes': routes_sorted,
        })

    badges.sort(key=lambda w: w['completedCount'], reverse=True)

    with open(os.path.join(out_dir, 'badges.json'), 'w') as f:
        json.dump(badges, f, indent=2, ensure_ascii=False)

    print(f'Wrote {out_dir}/badges.json ({len(badges)} worlds)')

    # --- per-rider pages (identical copies rendered from templates) ---
    shutil.copy('templates/upcoming.html', os.path.join(out_dir, 'index.html'))
    shutil.copy('templates/badges.html', os.path.join(out_dir, 'badges.html'))
    shutil.copy('templates/history.html', os.path.join(out_dir, 'history.html'))

    # Copy ride history JSON
    history_file = f'ride-history-{rider}.json'
    if os.path.exists(history_file):
        shutil.copy(history_file, os.path.join(out_dir, 'history.json'))
        print(f'Copied {history_file} to {out_dir}/history.json')

    print(f'Rendered {out_dir}/index.html + {out_dir}/badges.html + {out_dir}/history.html from templates/')
