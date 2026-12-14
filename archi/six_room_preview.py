"""Read-only measured North+West preview. No writer, signer or export."""
from collections import defaultdict, deque
from copy import deepcopy
from hashlib import sha256
from itertools import combinations
import cadquery as cq
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepCheck import BRepCheck_Analyzer
from courtyard_ring import solids, _solid
from intake import InputError
from north_split_adapter import Refused, render_checked, json_bytes
from north_split_save import source, exact_match
from section_view import cut_section
from west_split_review import derive
SCHEMA = 'courtyard-north-west-six-room-preview.v1'
LAYERS = {'walk_wall_north', 'walk_wall_west', 'room_divider_north_split', 'room_divider_west_split'}

def common(a, b):
    l, h = (a.BoundingBox(), b.BoundingBox())
    if any((min(getattr(l, k + 'max'), getattr(h, k + 'max')) - max(getattr(l, k + 'min'), getattr(h, k + 'min')) <= 1e-07 for k in 'xyz')):
        return 0.0
    c = BRepAlgoAPI_Common(a.wrapped, b.wrapped)
    if not c.IsDone():
        raise Refused('The kernel could not verify occupied overlap.')
    return sum((v.Volume() for v in cq.Shape.cast(c.Shape()).Solids()))

def match(a, b):
    both = common(a, b)
    return abs(a.Volume() - both) < 0.01 and abs(b.Volume() - both) < 0.01

def counts(book):
    return {k: len(book[k]) for k in ('rooms', 'walls', 'portals', 'panels')}

def compose(src, nb, n, w, *, wings=('north', 'west')):
    parent = src['model']
    if tuple(wings) != ('north', 'west') or parent['input']['entry_side'] != 'south':
        raise Refused('This proof only combines two different implemented wings, North and West, on the same South-entry source.')
    if nb['project_id'] != src['id'] or nb['revision'] != src['revision'] or json_bytes(nb['model']) != json_bytes(parent) or (not src['policy']['exterior_locked']):
        raise Refused('Both measured edits must share the exact locked source, not branch or follow-on graphs.')
    north, ns = render_checked(nb, n)
    west, ws = derive(src, w)
    before = solids(parent)
    new_bodies = dict(before)
    merged = deepcopy(parent)
    for side, record, parts in (('north', north['graph'], ns), ('west', west, ws)):
        room, portal, host, divider = (f'room_{side}', f'portal_{side}', f'walk_wall_{side}', f'room_divider_{side}_split')
        if set(parts) != set(before) | {divider} or not all((match(before[k], parts[k]) for k in before if k != host)):
            raise Refused('A source adapter attempted to alter another wing or the envelope.')
        if json_bytes(record['court']) != json_bytes(parent['court']) or json_bytes(record['panels']) != json_bytes(parent['panels']):
            raise Refused('Each source adapter must preserve the original court and panels.')
        room_rows = [r for r in record['rooms'] if r['id'].startswith(room + '_')]
        access_rows = [r for r in record['portals'] if r['id'].startswith(portal + '_')]
        div, = [r for r in record['walls'] if r['id'] == divider]
        if len(room_rows) != 2 or len(access_rows) != 2 or any((p['host'] != host for p in access_rows)):
            raise Refused('Expected two actual rooms and two access cuts on one independent measured host.')
        merged['rooms'] = [r for r in merged['rooms'] if r['id'] != room] + deepcopy(room_rows)
        merged['portals'] = [p for p in merged['portals'] if p['id'] != portal] + deepcopy(access_rows)
        merged['walls'].append(deepcopy(div))
        new_bodies[host], new_bodies[divider] = (parts[host], parts[divider])
    merged['schema'] = SCHEMA
    merged['base'] = {'revision': src['revision'], 'sha256': sha256(json_bytes(parent)).hexdigest()}
    merged['exterior_locked'] = True
    merged['retired'] = {'rooms': ['room_north', 'room_west'], 'portals': ['portal_north', 'portal_west']}
    merged['circulation']['portal_connections'] = [{'portal': p['id'], 'nodes': p['nodes']} for p in merged['portals']]
    if len({r['name'].casefold() for r in merged['rooms']}) != 6:
        raise Refused('Room names must be globally distinct across both separate adapters.')
    return (merged, new_bodies, before)

def audit(graph, body, before, baseline):
    if not counts(graph) == {'rooms': 6, 'walls': 14, 'portals': 7, 'panels': 8}:
        raise Refused('The combined rooms or native walk, court and clear openings could not be verified.')
    if not (graph['input'] == baseline['input'] and graph['court'] == baseline['court'] and (graph['panels'] == baseline['panels'])):
        raise Refused('The combined rooms or native walk, court and clear openings could not be verified.')
    if not all((r in graph['walls'] for r in baseline['walls'])):
        raise Refused('The combined rooms or native walk, court and clear openings could not be verified.')
    if not all((r in graph['portals'] for r in baseline['portals'] if r['id'] not in graph['retired']['portals'])):
        raise Refused('The combined rooms or native walk, court and clear openings could not be verified.')
    if not all((match(body[k], s) for k, s in before.items() if k not in LAYERS)):
        raise Refused('The combined rooms or native walk, court and clear openings could not be verified.')
    if not (len(body) == 22 and len(before) == 20 and all((BRepCheck_Analyzer(s.wrapped, True).IsValid() for s in body.values()))):
        raise Refused('The combined rooms or native walk, court and clear openings could not be verified.')
    if not all((common(a, b) < 0.01 for a, b in combinations(body.values(), 2))):
        raise Refused('The combined rooms or native walk, court and clear openings could not be verified.')
    rooms = {r['id']: r['rect_mm'] for r in graph['rooms']}
    for u, v in combinations(rooms.values(), 2):
        if not (max(u[0], v[0]) >= min(u[2], v[2]) or max(u[1], v[1]) >= min(u[3], v[3])):
            raise Refused('The combined rooms or native walk, court and clear openings could not be verified.')
    walk = {r['id']: r['rect_mm'] for r in graph['circulation']['bands']}
    wall = {r['id']: r['rect_mm'] for r in graph['walls']}
    air = lambda box: sum((common(box, s) for s in body.values()))
    court = graph['court']['rect_mm']
    bottom = min((p['bottom_mm'] for p in graph['panels']))
    top = max((p['bottom_mm'] + p['thickness_mm'] for p in graph['panels']))
    if not air(_solid(court, bottom, top - bottom)) < 0.01:
        raise Refused('The combined rooms or native walk, court and clear openings could not be verified.')
    route = defaultdict(set)

    def edge(a, b):
        route[a].add(b)
        route[b].add(a)
    for a, b in graph['circulation']['connections']:
        r, q = (walk[a], walk[b])
        x, y, X, Y = (max(r[0], q[0]), max(r[1], q[1]), min(r[2], q[2]), min(r[3], q[3]))
        if x == X and Y - y > 40:
            cy = (y + Y) / 2
            corridor = [x - 20, cy - 20, x + 20, cy + 20]
        elif y == Y and X - x > 40:
            cx = (x + X) / 2
            corridor = [cx - 20, y - 20, cx + 20, y + 20]
        else:
            raise Refused('Expected neighboring walk bands to connect along a true face.')
        if not air(_solid(corridor, 995, 10)) < 0.01:
            raise Refused('The combined rooms or native walk, court and clear openings could not be verified.')
        edge(a, b)
    spokes = {}
    for p in graph['portals']:
        mark, dest = p['nodes']
        r = rooms[mark]
        a, b = p['station_mm']
        x, y, X, Y = wall[p['host']]
        q = [a, y - 5, b, Y + 5] if p['axis'] == 'x' else [x - 5, a, X + 5, b]
        if not air(_solid(q, 0.1, p['height_mm'] - 0.2)) < 0.01:
            raise Refused('The combined rooms or native walk, court and clear openings could not be verified.')
        center = (a + b) / 2
        sides = ((center, y - 2), (center, Y + 2)) if p['axis'] == 'x' else ((x - 2, center), (X + 2, center))
        contains = lambda rect, pt: rect[0] < pt[0] < rect[2] and rect[1] < pt[1] < rect[3]
        if not sum((contains(r, pt) for pt in sides)) == 1:
            raise Refused('The combined rooms or native walk, court and clear openings could not be verified.')
        if dest != 'outdoors':
            if not sum((contains(walk[dest], pt) for pt in sides)) == 1:
                raise Refused('The combined rooms or native walk, court and clear openings could not be verified.')
        elif not (p['host'] == 'outside_south' and any((pt[1] < 0 for pt in sides))):
            raise Refused('The combined rooms or native walk, court and clear openings could not be verified.')
        edge(mark, dest)
        if p['host'] in ('walk_wall_north', 'walk_wall_west'):
            narrow = [(a + b) / 2 - 1, y, (a + b) / 2 + 1, Y] if p['axis'] == 'x' else [x, (a + b) / 2 - 1, X, (a + b) / 2 + 1]
            if not common(_solid(narrow, p['height_mm'] + 0.1, 1), body[p['host']]) > 0.01:
                raise Refused('The combined rooms or native walk, court and clear openings could not be verified.')
            spokes[p['id']] = [p['host'], dest, b - a, p['height_mm']]
    pending = deque(['outdoors'])
    visited = set()
    while pending:
        n = pending.popleft()
        if n in visited:
            continue
        visited.add(n)
        pending.extend(route[n] - visited)
    if not set(rooms) | set(walk) | {'outdoors'} == visited:
        raise Refused('The combined rooms or native walk, court and clear openings could not be verified.')
    changes = {}
    for k in sorted(LAYERS):
        s = body[k]
        prev = before.get(k)
        shared = common(s, prev) if prev is not None else 0.0
        changes[k] = [round(s.Volume() - shared, 3), round(prev.Volume() - shared, 3) if prev is not None else 0]
        if not changes[k] != [0, 0]:
            raise Refused('The combined rooms or native walk, court and clear openings could not be verified.')
    cut = cut_section(body, axis='z', coordinate_mm=1000, revision=graph['base']['revision'])
    for k in ('walk_wall_north', 'walk_wall_west'):
        if not sum((r['layer'] == k for r in cut['paths'])) == 3:
            raise Refused('The combined rooms or native walk, court and clear openings could not be verified.')
    return {'body_count': len(body), 'rooms': sorted(rooms), 'door_access': spokes, 'walk_graph': {k: sorted(v) for k, v in sorted(route.items())}, 'material_change_mm3': {'order': 'added, removed', **changes}, 'occupied_section_mm2': cut['section_area_mm2'], 'court_rect_mm': court}

def review(root, pid, request, lock):
    if not isinstance(request, dict) or set(request) != {'north', 'west'} or (not all((isinstance(v, dict) for v in request.values()))):
        raise InputError('Provide the two exact current measured North and West drafts only.')
    with lock:
        start = source(root, pid, request['north'])
    head, base, packet, _ = start
    try:
        typed, shapes, original = compose(head, base, packet, request['west'])
        audit(typed, shapes, original, head['model'])
        cut = cut_section(shapes, axis='z', coordinate_mm=1000, revision=head['revision'])
    except (Refused, ValueError, RuntimeError) as exc:
        if isinstance(exc, InputError):
            raise
        raise InputError(str(exc)) from None
    with lock:
        exact_match(source(root, pid, request['north']), start)
    cut.pop('source_revision')
    cut.update(scope='unsaved_six_room_candidate', base_revision=head['revision'])
    doors = [p for p in typed['portals'] if p['host'] in {'walk_wall_north', 'walk_wall_west'}]
    return {'kind': 'six_room_north_west_preview', 'committed': False, 'revision': head['revision'], 'project_id': pid, 'rooms': typed['rooms'], 'doors': doors, 'court': typed['court'], 'walk': typed['circulation']['bands'], 'section': cut, 'changed_layers': sorted(LAYERS)}
