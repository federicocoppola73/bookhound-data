#!/usr/bin/env python3
"""Dati dei luoghi per la modalita' Place ID di LitMyst: per ogni luogo in cui e' ambientato almeno un libro (campo 'amb' di
libri.json) scarica tipo, nazione, continente, territorio, coordinate, abitanti, pagine Wikipedia e nomi in 5 lingue (Wikidata, CC0).

Uso (da questa cartella):
    python estrai_luoghi.py --wikidata      # query.wikidata.org
    python estrai_luoghi.py                 # QLever
    python estrai_luoghi.py --selftest

Legge ../generated/wikidata-libri/libri.json (altro percorso con --libri). Tutto resta in luoghi-cache.json: se una richiesta
fallisce basta rilanciare, riparte da li'. Scrive luoghi-dati.json.
"""
import argparse, json, os, re, sys, time
from collections import Counter

import conta_libri as conta
import estrai_libri as E

LIBRI = os.path.join('..', 'generated', 'wikidata-libri', 'libri.json')
# luogo immaginario, luogo di fantasia: se i codici non coincidono, 'fantasia' resta vuoto e basta guardare coordinate e nazione
FANTASIA = 'wd:Q3895768 wd:Q14514600'
CAMPI = (('tipo', 'P31'), ('nazione', 'P17'), ('continente', 'P30'), ('dentro', 'P131'))


def luoghi_dei_libri(percorso):
    """{luogo: [libri]} dai libri pubblicati"""
    d = json.load(open(percorso, encoding='utf-8'))
    d = d if isinstance(d, list) else list(d.values())
    out = {}
    for libro in d:
        for q in libro.get('amb', []):
            out.setdefault(q, []).append(libro['i'])
    return out


def punto(testo):
    m = re.match(r'^Point\((-?[\d.]+) (-?[\d.]+)\)$', testo or '')
    return [round(float(m.group(2)), 3), round(float(m.group(1)), 3)] if m else None    # [latitudine, longitudine]


def estrai(s, per_luogo, minimo):
    ids = sorted((x for x, libri in per_luogo.items() if len(libri) >= minimo), key=lambda q: int(q[1:]))
    print(f'\n== luoghi: {len(ids)} (con almeno {minimo} libri) ==')
    v = {x: {} for x in ids}
    for campo, prop in CAMPI:
        for x, lista in s.entita(f'u:{campo}', ids, f'?x wdt:{prop} ?v .').items():
            v[x][campo] = lista[:E.MASSIMO]
    for x, testo in s.righe('u:coordinate', ids, '?x ?v', '?x wdt:P625 ?v .'):
        p = punto(testo)
        if p:
            v[E.qid(x)].setdefault('coordinate', p)
    for x, n in s.righe('u:abitanti', ids, '?x ?v', '?x wdt:P1082 ?v .'):
        try:
            v[E.qid(x)]['abitanti'] = max(v[E.qid(x)].get('abitanti', 0), int(float(n)))
        except ValueError:
            pass
    pagine = {E.qid(x): int(n) for x, n in s.righe('u:pagine', ids, '?x ?n', '?x wikibase:sitelinks ?n .')}
    for (x,) in s.righe('u:fantasia', ids, '?x', f'?x wdt:P31/wdt:P279* ?k . VALUES ?k {{ {FANTASIA} }}'):
        v[E.qid(x)]['fantasia'] = True
    tutti = set(ids) | {q for d in v.values() for c, _ in CAMPI for q in d.get(c, [])}
    print(f'\n== nomi: {len(tutti)} ==')
    et = E.nomi(s, sorted(tutti, key=lambda q: int(q[1:])))
    voci, usate = [], set()
    for x in ids:
        if 'en' not in et.get(x, {}):
            continue
        d = {}
        for campo, val in v[x].items():
            if campo in dict(CAMPI):
                val = [q for q in val if 'en' in et.get(q, {})]
            if val not in (None, [], {}):
                d[campo] = val
        usate.update(q for c, _ in CAMPI for q in d.get(c, []))
        voci.append({'i': x, 'n': et[x], 'p': pagine.get(x, 0), 'libri': per_luogo[x], 'v': d})
    voci.sort(key=lambda t: (-len(t['libri']), -t['p'], int(t['i'][1:])))
    return {'creato': time.strftime('%Y-%m-%d'), 'fonte': 'Wikidata (CC0 1.0), https://www.wikidata.org', 'voci': voci,
            'entita': {q: et[q] for q in sorted(usate, key=lambda q: int(q[1:]))}}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--wikidata', action='store_true')
    ap.add_argument('--selftest', action='store_true')
    ap.add_argument('--libri', default=LIBRI)
    ap.add_argument('--minimo', type=int, default=1, help='libri minimi per luogo (default 1: si sceglie dopo, guardando i numeri)')
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    conta.SERVER = conta.WDQS if a.wikidata else conta.QLEVER
    per_luogo = luoghi_dei_libri(a.libri)
    dati = estrai(E.Scarico(E.apri('luoghi-cache.json'), 'luoghi-cache.json'), per_luogo, a.minimo)
    json.dump(dati, open('luoghi-dati.json', 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    voci = dati['voci']
    print('\nRIASSUNTO')
    print(f'  {len(voci)} luoghi; con almeno 2 libri {sum(1 for t in voci if len(t["libri"]) >= 2)}, con almeno 3 {sum(1 for t in voci if len(t["libri"]) >= 3)}')
    for campo in ('tipo', 'nazione', 'continente', 'coordinate', 'abitanti', 'fantasia'):
        print(f'  con {campo}: {sum(1 for t in voci if campo in t["v"])}')
    print('  tipi piu\' frequenti: ' + ', '.join(f'{dati["entita"][q]["it"] or dati["entita"][q]["en"]} {n}'
          for q, n in Counter(q for t in voci for q in t['v'].get('tipo', [])).most_common(15)))
    print('Salvato luoghi-dati.json')


def selftest():
    assert punto('Point(12.5 41.9)') == [41.9, 12.5] and punto('x') is None
    E_ = 'http://www.wikidata.org/entity/'

    def finta(q):
        ids = re.findall(r'wd:(Q\d+)', q.split('}')[0])
        campi = [c.strip('?') for c in q.split('SELECT', 1)[1].split('WHERE')[0].replace('DISTINCT', '').split()]
        righe = []
        for x in ids:
            if 'rdfs:label' in q:
                valori = {'l': 'nome ' + x, 'lang': 'mul'}
            elif 'P625' in q:
                valori = {'v': 'Point(12.5 41.9)'}
            elif 'P1082' in q:
                valori = {'v': '2800000'}
            elif 'sitelinks' in q:
                valori = {'n': '90'}
            elif 'P279*' in q:
                continue
            else:
                valori = {'v': E_ + 'Q515'}
            valori['x'] = E_ + x
            righe.append({c: {'value': valori[c]} for c in campi if c in valori})
        return righe
    conta.sparql = finta
    d = estrai(E.Scarico({}, None), {'Q220': ['Q1', 'Q2'], 'Q84': ['Q3']}, 1)
    a = d['voci'][0]
    assert a['i'] == 'Q220' and a['libri'] == ['Q1', 'Q2'] and a['p'] == 90
    assert a['v']['coordinate'] == [41.9, 12.5] and a['v']['abitanti'] == 2800000 and a['v']['tipo'] == ['Q515']
    assert 'fantasia' not in a['v'] and d['entita']['Q515']['de'] == 'nome Q515'
    assert len(estrai(E.Scarico({}, None), {'Q220': ['Q1', 'Q2'], 'Q84': ['Q3']}, 2)['voci']) == 1
    print('ok')


if __name__ == '__main__':
    main()
