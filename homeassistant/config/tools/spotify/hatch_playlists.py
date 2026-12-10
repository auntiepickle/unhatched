#!/usr/bin/env python3
"""--tracks: also list each playlist's tracks (name, uri, duration_s), for the story generator.
List the Spotify account's playlists whose name starts with "Hatch" (case-insensitive), for the Hatch Spotify
picker. Runs inside the HA container (command_line sensor) and uses the Spotify integration's own access token from
.storage (HA keeps it fresh; it is never printed). Output: {"playlists": [{"name", "uri", "tracks"}...], "error": ""}."""
import json, sys, urllib.request
out = {'playlists': [], 'error': ''}
try:
    e = [x for x in json.load(open('/config/.storage/core.config_entries'))['data']['entries'] if x['domain'] == 'spotify'][0]
    h = {'Authorization': 'Bearer ' + e['data']['token']['access_token']}
    url = 'https://api.spotify.com/v1/me/playlists?limit=50'
    while url:
        r = json.load(urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=15))
        for p in r.get('items') or []:
            if p and str(p.get('name', '')).strip().lower().startswith('hatch'):
                item = {'name': p['name'].strip(), 'uri': p['uri'], 'tracks': (p.get('tracks') or {}).get('total')}
                if '--tracks' in sys.argv:
                    t = json.load(urllib.request.urlopen(urllib.request.Request(
                        f"https://api.spotify.com/v1/playlists/{p['id']}/tracks?limit=100&fields=items(track(name,uri,duration_ms,artists(name)))",
                        headers=h), timeout=15))
                    # 2026-11-10: podcast episodes come back with artists [{"name": null}] - a None in the join was a
                    # TypeError that silently dropped every Spotify story collection
                    item['items'] = [{'name': x['track'].get('name') or '?', 'uri': x['track']['uri'],
                                      'duration_s': round((x['track'].get('duration_ms') or 0) / 1000),
                                      'artists': ', '.join(a['name'] for a in (x['track'].get('artists') or []) if a and a.get('name'))}
                                     for x in t.get('items') or [] if x.get('track') and x['track'].get('uri')]
                out['playlists'].append(item)
        url = r.get('next')
    out['playlists'].sort(key=lambda p: p['name'].lower())
except Exception as ex:
    out['error'] = type(ex).__name__
print(json.dumps(out))
