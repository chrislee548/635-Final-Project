"""Suggest neuron groups using endpoint proximity and graph traversal."""
from itertools import combinations
from math import dist, isfinite

import pandas as pd

COORDS = ['StartX', 'StartY', 'StartZ', 'EndX', 'EndY', 'EndZ']


def suggest_groups(file, threshold):
    """Return a complete mapping and proximity edges for one SNT export.

    Threshold is expressed in the coordinate units, not necessarily µm.
    Connected components are suggestions, not verified neuron identities.
    """
    if not isfinite(threshold) or threshold <= 0:
        raise ValueError('Threshold must be finite and positive.')
    raw = pd.read_csv(file, dtype=str, keep_default_na=False)
    missing = set(['PathID', *COORDS]) - set(raw.columns)
    if missing:
        raise ValueError('Missing columns: ' + ', '.join(sorted(missing)))
    ids = raw['PathID'].str.strip().tolist()
    if not ids or '' in ids or len(set(ids)) != len(ids):
        raise ValueError('Path IDs must be nonempty and unique.')
    coordinates = raw[COORDS].apply(pd.to_numeric, errors='coerce')
    endpoints = {}
    for path, row in zip(ids, coordinates.itertuples(index=False, name=None)):
        if not all(isfinite(x) for x in row):
            raise ValueError(f'Invalid coordinates for path {path}.')
        endpoints[path] = (row[:3], row[3:])

    # Connect paths when any pair of their endpoints is sufficiently close.
    graph = {path: [] for path in ids}
    edges = []
    for a, b in combinations(ids, 2):
        distance = min(dist(x, y) for x in endpoints[a] for y in endpoints[b])
        if distance <= threshold:
            graph[a].append(b)
            graph[b].append(a)
            edges.append((a, b, distance))

    # Iterative DFS finds each connected component, including isolated paths.
    assigned = {}
    count = 0
    for path in ids:
        if path in assigned:
            continue
        count += 1
        label = f'S{count}'
        stack = [path]
        assigned[path] = label
        while stack:
            current = stack.pop()
            for neighbor in graph[current]:
                if neighbor not in assigned:
                    assigned[neighbor] = label
                    stack.append(neighbor)
    mapping = pd.DataFrame({'PathID': ids, 'Neuron': [assigned[p] for p in ids]})
    return mapping, pd.DataFrame(edges, columns=['PathA', 'PathB', 'Distance'])


def compare_assignments(suggested, manual):
    """Count pairwise agreements without relying on matching group names."""
    def labels(frame):
        """Validate and index assignment labels by path ID."""
        ids = frame['PathID'].astype(str).str.strip()
        names = frame['Neuron'].astype(str).str.strip()
        if ids.duplicated().any() or ids.eq('').any() or names.eq('').any():
            raise ValueError('Assignments must have unique IDs and labels.')
        return dict(zip(ids, names))
    a, b = labels(suggested), labels(manual)
    if a.keys() != b.keys():
        raise ValueError('Mappings must contain the same path IDs.')
    counts = dict(true_positive=0, false_positive=0, false_negative=0,
                  true_negative=0)
    for x, y in combinations(a, 2):
        predicted, actual = a[x] == a[y], b[x] == b[y]
        key = ('true_positive' if actual else 'false_positive') if predicted else (
            'false_negative' if actual else 'true_negative')
        counts[key] += 1
    return counts
