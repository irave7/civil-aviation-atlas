"""Generate explicitly illustrative, runway-relative airport terminals for the unresolved records only."""
import csv
import json
import math
import re
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
catalog = here / 'Catalogs'
data = here.parent / 'App/Resources'
def read(path):
    return json.loads(path.read_text())

outlines = read(Path(sys.argv[1]) / 'Templates/BlenderSite-Templates.json')
airports = {a['id']: a for a in read(data / 'airport-data.json')['airports']}
runways = read(data / 'airport-runway-supplements.json')['airports']
runways.update(read(catalog / 'airport-runway-additions.json')['airports'])
# Illustrative template, width/depth multiplier, lateral offset, along-strip offset.
# The first two dimensions are artistic proportions, not measurements of a footprint.
presets = {
    'SZH': (2, .65, .96, -405, -155), 'ZAT': (3, .88, .72, -440, 10),
    'ZWLT': (1, 1.06, 1.0, 410, 66), 'AAC': (1, 1.3, 1.1, 405, -115),
    'ADJ': (2, .82, .92, -378, 70), 'DZA': (2, .6, .9, 263, -90),
    'HSS': (1, 1.2, 1.1, 350, 105), 'HWR': (1, .86, .84, -320, -200),
    'ISL': (5, 1.4, 1.3, -630, 110), 'KSA': (1, .74, .72, -190, 85),
    'LBV': (3, .9, .76, -415, -140), 'MQF': (2, .71, 1.1, 330, -90),
    'MWZ': (2, .92, 1.12, 380, 180), 'OSM': (2, .91, 1.02, 405, -45),
    'RSI': (5, 1, 1, -550, -130), 'SUV': (1, 1.1, 1.12, -300, 80)
}
features = {}
for row in csv.DictReader((catalog / 'airport-coverage.csv').open(encoding='utf-8-sig')):
    code = row['id']
    if row.get('status') != 'missing':
        continue
    choice, sx, sy, lateral, along = presets[code]
    pattern = outlines['template-%02d' % choice]
    a = airports[code]
    strips = runways.get(code) or a.get('runways') or []
    r = max(strips, key=lambda t: t['lengthM'], default={})
    match = re.match(r'\d+',r.get('id',''))
    theta = math.radians(r.get('heading') or (int(match[0])*10 if match else 90))
    u, v = math.sin(theta), -math.cos(theta)
    def position(x,z):
        right = lateral - math.copysign(1,lateral) * z * sy
        front = along + x*sx
        east, south = front*u - right*v, front*v + right*u
        return [round(r.get('lat',a['lat']) - south/110750,8),
                round(r.get('lon',a['lon']) + east/(111319.49*math.cos(math.radians(a['lat']))),8)]
    points = [position(x,z) for x,z in pattern['outline']]
    features[code] = [dict(id='illustrative-'+code, kind='terminal', name='航站楼 · 布局示意',
                           provenance='illustrative', area=True, points=points)]
assert features, 'Missing status data or no remaining illustrations required'
(catalog/'airport-terminal-illustrations.json').write_text(json.dumps(
    dict(updatedAt='2026-12-12', airports=features), ensure_ascii=False, indent=2)+'\n')
print('Illustrations:', sorted(features))
