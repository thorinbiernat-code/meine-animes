"""Holt für alle Katalog-Animes Bewertung und Zusammenhänge (Staffeln, Filme, OVAs) von AniList.
Schreibt covers/scores.json und covers/groups.json. Läuft wöchentlich per GitHub Actions."""
import json, time, urllib.request, urllib.error, sys

API = 'https://graphql.anilist.co'
Q = '''query($i:[Int]){Page(perPage:50){media(id_in:$i,type:ANIME){id format episodes status averageScore meanScore
 title{romaji} startDate{year month day} relations{edges{relationType node{id type}}}}}}'''
QR = '''query($i:[Int]){Page(perPage:25){media(id_in:$i,type:ANIME){id recommendations(perPage:8,sort:RATING_DESC){nodes{rating mediaRecommendation{id}}}}}}'''
GROUP_REL = {'PREQUEL', 'SEQUEL', 'PARENT', 'SIDE_STORY', 'SUMMARY'}


def post(ids, q=None):
    body = json.dumps({'query': q or Q, 'variables': {'i': ids}}).encode()
    for attempt in range(8):
        req = urllib.request.Request(API, data=body, headers={'Content-Type': 'application/json', 'Accept': 'application/json', 'User-Agent': 'meine-animes-update'})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)['data']['Page']['media']
        except urllib.error.HTTPError as e:
            wait = int(e.headers.get('Retry-After') or 30) if e.code == 429 else 15
            print('HTTP', e.code, 'warte', wait, file=sys.stderr)
            time.sleep(wait + 1)
        except Exception as e:
            print('Fehler', e, file=sys.stderr)
            time.sleep(15)
    raise SystemExit('AniList nicht erreichbar')


def main():
    cat = json.load(open('covers/cat-index.json', encoding='utf8'))
    ids = sorted(int(k) for k in cat if k.isdigit())
    info = {}
    for n in range(0, len(ids), 50):
        for m in post(ids[n:n + 50]):
            info[m['id']] = m
        time.sleep(2.2)
        if n % 1000 == 0:
            print(n, '/', len(ids), flush=True)
    if len(info) < len(ids) * 0.9:
        raise SystemExit(f'zu wenig Daten ({len(info)} von {len(ids)}), nichts geschrieben')
    # Nachbarn außerhalb des Katalogs (z. B. Staffel 3) mitladen: deren Verknüpfungen hängen Filme an die Reihe
    extra = {}
    nb = sorted({e['node']['id'] for m in info.values() for e in ((m.get('relations') or {}).get('edges') or [])
                 if e['relationType'] in GROUP_REL and e['node']['type'] == 'ANIME' and e['node']['id'] not in info})
    for n in range(0, len(nb), 50):
        for m in post(nb[n:n + 50]):
            extra[m['id']] = m
        time.sleep(2.2)
    print('Nachbarn:', len(extra), flush=True)
    scores = {str(i): (m.get('averageScore') or m.get('meanScore')) for i, m in info.items() if m.get('averageScore') or m.get('meanScore')}
    # Gruppen: Staffeln, Filme und OVAs, die über Vorgänger/Nachfolger/Nebengeschichte zusammenhängen
    parent = {i: i for i in info}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for i, m in list(info.items()) + list(extra.items()):
        for e in (m.get('relations') or {}).get('edges') or []:
            j = e['node']['id']
            # auch über Teile hinweg, die nicht im Katalog stehen (z. B. Staffel 2 verbindet Staffel 1 und den Film)
            if e['relationType'] in GROUP_REL and e['node']['type'] == 'ANIME':
                a, b = find(i), find(j)
                if a != b:
                    parent[b] = a
    groups = {}
    for i in info:
        groups.setdefault(find(i), []).append(i)
    key = lambda i: ((info[i]['startDate'] or {}).get('year') or 9999, (info[i]['startDate'] or {}).get('month') or 13, (info[i]['startDate'] or {}).get('day') or 32, i)
    out = {}
    for g in groups.values():
        if len(g) < 2:
            continue
        g.sort(key=key)
        tv = [i for i in g if info[i]['format'] in ('TV', 'TV_SHORT', 'ONA')]
        root = (tv or g)[0]
        out[str(root)] = [[i, info[i]['format'] or '', info[i]['title']['romaji'] or '', info[i]['episodes'], info[i]['status'] or '',
                           (info[i]['startDate'] or {}).get('year'), (info[i]['startDate'] or {}).get('month')] for i in g]
    # Empfehlungen: "Wer das mochte, mag auch" (nur Titel aus dem Katalog)
    recs = {}
    for n in range(0, len(ids), 25):
        for m in post(ids[n:n + 25], QR):
            r = [x['mediaRecommendation']['id'] for x in ((m.get('recommendations') or {}).get('nodes') or [])
                 if x.get('mediaRecommendation') and (x.get('rating') or 0) > 0 and x['mediaRecommendation']['id'] in info]
            if r:
                recs[str(m['id'])] = r
        time.sleep(2.2)
    json.dump(recs, open('covers/recs.json', 'w', encoding='utf8'), separators=(',', ':'))
    json.dump(scores, open('covers/scores.json', 'w', encoding='utf8'), separators=(',', ':'))
    json.dump(out, open('covers/groups.json', 'w', encoding='utf8'), ensure_ascii=False, separators=(',', ':'))
    print('Bewertungen:', len(scores), 'Gruppen:', len(out), 'Empfehlungen:', len(recs))


main()
