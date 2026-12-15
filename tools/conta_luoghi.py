#!/usr/bin/env python3
"""Quanti luoghi letterari ci sono in Wikidata (CC0) per la modalita' Place ID di LitMyst?

Cerca i luoghi legati a libri e serie di libri noti (almeno 5 pagine Wikipedia):
  amb  = luogo in cui e' ambientata l'opera (P840)
  pres = luogo "presente nell'opera" (P1441): di solito luoghi di fantasia (Mordor, Hogwarts...)
e li conta per notorieta' dell'opera, separando luoghi reali (hanno le coordinate) e di fantasia.

Uso (da questa cartella):
    python conta_luoghi.py --wikidata      # query.wikidata.org
    python conta_luoghi.py                 # QLever
    python conta_luoghi.py --selftest

Tutto resta in luoghi-conta-cache.json: se una richiesta fallisce basta rilanciare, riparte da li'.
"""
import argparse, json, os, re, sys
from collections import Counter

import conta_libri as conta
import estrai_libri as E

BLOCCO_TIPI = 50                # luoghi per richiesta nel controllo dei tipi
MINIMO = 5                      # pagine Wikipedia minime dell'opera
SOGLIE = (5, 10, 20, 40)
# luogo immaginario (i codici di fantasia vanno controllati guardando gli esempi stampati)
FANTASIA = 'wd:Q3895768 wd:Q14514600 wd:Q15831596'


def raccogli(cache, fc):
    """{luogo: {opera: pagine}} e {luogo: {'amb', 'pres'}}"""
    opere, fonti = {}, {}
    for t in f'{conta.TIPI_LIBRO} {conta.TIPI_SERIE}'.split():
        for tag, cond in (('amb', f'?w wdt:P31 {t} ; wdt:P840 ?l .'), ('pres', f'?l wdt:P1441 ?w . ?w wdt:P31 {t} .')):
            q = f'SELECT DISTINCT ?w ?l ?n WHERE {{ {cond} ?w wikibase:sitelinks ?n . FILTER(?n >= {MINIMO}) }}'
            for w, l, n in conta.esegui(cache, fc, f'{tag}:{t}', q, ('w', 'l', 'n')):
                if E.qid(l) and E.qid(w):
                    opere.setdefault(E.qid(l), {})[E.qid(w)] = int(n)
                    fonti.setdefault(E.qid(l), set()).add(tag)
    return opere, fonti


def classifica(s, ids):
    """(con coordinate, geografici, di fantasia). I tipi si risalgono con P279*: e' pesante e, a blocchi grandi, il server
    taglia la risposta (IncompleteRead), quindi per quella query i blocchi sono piccoli."""
    coord = {E.qid(x) for (x,) in s.righe('c:coordinate', ids, '?x', '?x wdt:P625 ?v .')}
    grande = conta.BLOCCO
    conta.BLOCCO = BLOCCO_TIPI
    try:
        fan = {E.qid(x) for (x,) in s.righe('c:fantasia', ids, '?x', f'?x wdt:P31/wdt:P279* ?k . VALUES ?k {{ {FANTASIA} }}')}
    finally:
        conta.BLOCCO = grande
    return coord, set(), fan


def valuta(opere, fonti, coord, geo, fan):
    """{luogo: 'reale' (ha coordinate) | 'fantasia' | 'altro' (senza coordinate: imperi storici, regioni, pianeti...)} per i luoghi validi: tutti quelli con P840, e con P1441 solo se sono luoghi."""
    out = {}
    for x in opere:
        luogo = 'amb' in fonti[x] or x in coord or x in geo or x in fan
        if not luogo:
            continue
        out[x] = 'fantasia' if x in fan else ('reale' if x in coord else 'altro')
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--wikidata', action='store_true')
    ap.add_argument('--selftest', action='store_true')
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    conta.SERVER = conta.WDQS if a.wikidata else conta.QLEVER
    fc = 'luoghi-conta-cache.json'
    cache = json.load(open(fc, encoding='utf-8')) if os.path.exists(fc) else {}
    opere, fonti = raccogli(cache, fc)
    ids = sorted(opere, key=lambda q: int(q[1:]))
    print(f'\n{len(ids)} luoghi candidati (opere con almeno {MINIMO} pagine)')
    s = E.Scarico(cache, fc)
    coord, geo, fan = classifica(s, ids)
    tipo = valuta(opere, fonti, coord, geo, fan)
    print('\nRIASSUNTO (luoghi per notorieta\' dell\'opera piu\' nota)')
    for soglia in SOGLIE:
        sel = {x for x in tipo if max(opere[x].values()) >= soglia}
        due = {x for x in sel if sum(1 for n in opere[x].values() if n >= soglia) >= 2}
        print(f'  opere con almeno {soglia} pagine: {len(sel)} luoghi (reali {sum(1 for x in sel if tipo[x] == "reale")}, '
              f'fantasia {sum(1 for x in sel if tipo[x] == "fantasia")}, altro {sum(1 for x in sel if tipo[x] == "altro")}); con almeno 2 opere: {len(due)}')
    print(f'  solo da "presente nell\'opera": {sum(1 for x in tipo if fonti[x] == {"pres"})}')
    top = sorted(tipo, key=lambda x: (-max(opere[x].values()), int(x[1:])))
    esempi = [x for x in top if tipo[x] == 'fantasia'][:25] + [x for x in top if tipo[x] == 'reale'][:15]
    et = E.nomi(s, sorted(esempi, key=lambda q: int(q[1:])))
    nome = lambda x: et.get(x, {}).get('it') or et.get(x, {}).get('en') or x
    print('  esempi di fantasia: ' + ', '.join(nome(x) for x in esempi[:25]))
    print('  esempi reali: ' + ', '.join(nome(x) for x in esempi[25:]))
    json.dump({x: {'tipo': tipo[x], 'opere': opere[x], 'fonti': sorted(fonti[x])} for x in tipo},
              open('luoghi-conta.json', 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('Salvato luoghi-conta.json')


def selftest():
    U = 'http://www.wikidata.org/entity/'

    def finta(q):
        campi = [c.strip('?') for c in q.split('SELECT', 1)[1].split('WHERE')[0].replace('DISTINCT', '').split()]
        if 'wikibase:sitelinks' in q and 'Q8261 ' in q.split('}')[0] + ' ':
            if 'P840' in q:
                righe = [('Q10', 'Q1', '50'), ('Q11', 'Q2', '8')]
            else:
                righe = [('Q12', 'Q3', '30'), ('Q13', 'Q4', '30')]    # Q3 fantasia, Q4 un personaggio
            return [{'w': {'value': U + w}, 'l': {'value': U + l}, 'n': {'value': n}} for w, l, n in righe]
        if 'wikibase:sitelinks' in q:
            return []
        ids = re.findall(r'wd:(Q\d+)', q.split('}')[0])
        sono = {'P625': {'Q1'}, 'Q2221906': {'Q1'}, 'Q3895768': {'Q3'}}
        chiave = next((k for k in sono if k in q), None)
        return [{'x': {'value': U + x}} for x in ids if chiave and x in sono[chiave]]
    conta.sparql = finta
    cache = {}
    opere, fonti = raccogli(cache, None)
    assert opere == {'Q1': {'Q10': 50}, 'Q2': {'Q11': 8}, 'Q3': {'Q12': 30}, 'Q4': {'Q13': 30}}, opere
    coord, geo, fan = classifica(E.Scarico(cache, None), sorted(opere))
    assert coord == {'Q1'} and fan == {'Q3'}, (coord, fan)
    assert valuta(opere, fonti, coord, geo, fan) == {'Q1': 'reale', 'Q2': 'altro', 'Q3': 'fantasia'}
    print('ok')


if __name__ == '__main__':
    main()
