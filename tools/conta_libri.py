#!/usr/bin/env python3
"""Fase 1 dei dati di BookHound: conta quanti autori, libri e personaggi di Wikidata (CC0) hanno tutti gli indizi.

Uso (da questa cartella):
    python conta_libri.py                 # tramite QLever
    python conta_libri.py --wikidata      # se QLever risponde 429: query.wikidata.org
    python conta_libri.py --selftest

Scarica tutto in conta-cache.json: se una richiesta fallisce basta rilanciare, riparte da li'.
"""
import argparse, hashlib, json, os, sys, time, urllib.parse, urllib.request

UA = 'BookHoundDataBuilder/0.1 (info.fc.developer@gmail.com)'
QLEVER, WDQS = 'https://qlever.dev/api/wikidata', 'https://query.wikidata.org/sparql'
PREFISSI = ('PREFIX wd: <http://www.wikidata.org/entity/> PREFIX wdt: <http://www.wikidata.org/prop/direct/> '
            'PREFIX wikibase: <http://wikiba.se/ontology#> ')
BLOCCO = 400
SOGLIE = [10, 20, 40]   # notorieta': numero minimo di pagine Wikipedia

# romanzo, opera letteraria, opera scritta, opera teatrale, poema, racconto, novella
TIPI_LIBRO = 'wd:Q8261 wd:Q7725634 wd:Q47461344 wd:Q25379 wd:Q5185279 wd:Q49084 wd:Q149537'
# serie di romanzi, serie di libri
TIPI_SERIE = 'wd:Q1667921 wd:Q277759'
# il libro di un personaggio: indicato sul personaggio oppure sul libro
OPERA = '(wdt:P1441|^wdt:P674)'
# scrittore, romanziere, poeta, drammaturgo, autore
MESTIERI = 'wd:Q36180 wd:Q6625963 wd:Q49757 wd:Q214917 wd:Q482980'

# per categoria: elenco delle voci, indizi (nome -> percorso Wikidata) e quelli indispensabili
CATEGORIE = {
    'autori': {
        'elenco': f'VALUES ?m {{ {MESTIERI} }} ?x wdt:P106 ?m ; wdt:P31 wd:Q5 .',
        'indizi': {'nazionalita': 'wdt:P27', 'nascita': 'wdt:P569', 'luogo': 'wdt:P19', 'genere': 'wdt:P136',
                   'opere famose': 'wdt:P800', 'premi': 'wdt:P166', 'corrente': 'wdt:P135'},
        'necessari': ['nazionalita', 'nascita', 'luogo', 'genere', 'opere famose'],
        # dato mancante sulla voce, ricavato da altre voci: indizio -> condizione su ?x
        'ricavati': {'genere': '?x ^wdt:P50/wdt:P136 ?v', 'opere famose': '?x ^wdt:P50 ?v'},
        'facoltativo': 'genere',
    },
    'libri': {
        'elenco': f'VALUES ?t {{ {TIPI_LIBRO} }} ?x wdt:P31 ?t .',
        'indizi': {'autore': 'wdt:P50', 'anno': 'wdt:P577', 'genere': 'wdt:P136', 'personaggi': 'wdt:P674',
                   'lingua': 'wdt:P407', 'ambientazione': 'wdt:P840'},
        'necessari': ['autore', 'anno', 'genere', 'personaggi'],
        'ricavati': {'personaggi': '?x ^wdt:P1441 ?v . VALUES ?k { wd:Q3658341 wd:Q15632617 } ?v wdt:P31 ?k'},
        'facoltativo': 'personaggi',
    },
    # tutto cio' che e' collegato a un libro ed e' un personaggio di fantasia (Q95074 o sottoclassi): niente luoghi e oggetti
    'personaggi': {
        'versione': '2',      # elenco cambiato: non riusa la cache della prima versione
        'soglie': [5, 10, 20],
        # elenco a pezzi (un tipo e un verso alla volta): in una query sola query.wikidata.org va fuori tempo
        'parti': [p for t in f'{TIPI_LIBRO} {TIPI_SERIE}'.split()
                  for p in (f'?w wdt:P31 {t} ; wdt:P674 ?x .', f'?x wdt:P1441 ?w . ?w wdt:P31 {t} .')],
        'classe': 'wd:Q95074',
        'indizi': {'titolo': OPERA, 'autore': f'(wdt:P170|{OPERA}/wdt:P50)', 'anno': f'{OPERA}/wdt:P577',
                   'genere': f'{OPERA}/wdt:P136', 'mestiere': 'wdt:P106'},
        'necessari': ['titolo', 'autore', 'anno', 'genere'],
    },
}
SERVER = QLEVER


def sparql(q, tries=5):
    parametri = urllib.parse.urlencode({'query': PREFISSI + q})
    url, corpo = (SERVER, parametri.encode()) if len(parametri) > 3000 else (SERVER + '?' + parametri, None)
    for n in range(tries):
        try:
            req = urllib.request.Request(url, data=corpo, headers={'User-Agent': UA, 'Accept': 'application/sparql-results+json'})
            with urllib.request.urlopen(req, timeout=600) as r:
                return json.load(r)['results']['bindings']
        except Exception as e:
            pausa = 60 * (n + 1) if '429' in str(e) else 10 * (n + 1)
            print(f'    tentativo {n + 1} fallito ({str(e)[:100]}); riprovo tra {pausa}s', file=sys.stderr)
            time.sleep(pausa)
    sys.exit('Richiesta fallita. Rilancia lo script: riparte da dove era arrivato (con 429 prova --wikidata).')


def esegui(cache, file_cache, chiave, query, campi=('x', 'n')):
    if chiave not in cache:
        print(f'  {chiave} ...', flush=True)
        cache[chiave] = [[r[c]['value'] for c in campi if c in r] for r in sparql(query)]
        if file_cache:
            json.dump(cache, open(file_cache, 'w', encoding='utf-8'))
            time.sleep(4)
    return cache[chiave]


def raccogli(cache, file_cache, nome, cat):
    """(voci {id: pagine}, {indizio: id che lo hanno}, lo stesso con i dati ricavati)"""
    soglie = cat.get('soglie', SOGLIE)
    chiave = nome + cat.get('versione', '')
    def righe(etichetta, ids, seleziona, condizione):
        for i in range(0, len(ids), BLOCCO):
            blocco = ' '.join('wd:' + x for x in ids[i:i + BLOCCO])
            k = f'{chiave}:{etichetta}#{hashlib.sha1(blocco.encode()).hexdigest()[:10]}'
            q = f'SELECT DISTINCT {seleziona} WHERE {{ VALUES ?x {{ {blocco} }} {condizione} }}'
            yield from esegui(cache, file_cache, k, q)

    def qid(uri):
        return uri.rsplit('/', 1)[-1]

    voci = {}
    for n_parte, parte in enumerate(cat.get('parti') or [cat['elenco']]):
        etichetta = f'{chiave}:elenco#{n_parte}' if 'parti' in cat else f'{chiave}:elenco'
        q = (f'SELECT DISTINCT ?x ?n WHERE {{ {parte} ?x wikibase:sitelinks ?n . '
             f'FILTER(?n >= {soglie[0]}) }}')
        voci.update({qid(x): int(n) for x, n in esegui(cache, file_cache, etichetta, q)})
    if 'classe' in cat:
        # tiene solo le voci il cui tipo e' la classe o una sua sottoclasse
        q = f'SELECT DISTINCT ?x WHERE {{ ?x wdt:P279* {cat["classe"]} }}'
        classi = {qid(r[0]) for r in esegui(cache, file_cache, f'{chiave}:classi', q)}
        buone = {qid(x) for x, c in righe('tipo', sorted(voci), '?x ?n', '?x wdt:P31 ?n') if qid(c) in classi}
        voci = {x: n for x, n in voci.items() if x in buone}
    ids = sorted(voci)

    def cerca(etichetta, condizione):
        return {qid(r[0]) for r in righe(etichetta, ids, '?x', condizione)}

    presenti = {indizio: cerca(indizio, f'?x {percorso} ?v') for indizio, percorso in cat['indizi'].items()}
    uniti = dict(presenti)
    for indizio, condizione in cat.get('ricavati', {}).items():
        uniti[indizio] = presenti[indizio] | cerca(indizio + ' ricavato', condizione)
    return voci, presenti, uniti


def conta(cache, file_cache, nome, cat):
    """{soglia: (totale, {indizio: quante}, complete)}"""
    soglie = cat.get('soglie', SOGLIE)
    voci, presenti, uniti = raccogli(cache, file_cache, nome, cat)

    def complete(sel, dati, necessari):
        for indizio in necessari:
            sel = sel & dati[indizio]
        return len(sel)

    out = {}
    ridotti = [i for i in cat['necessari'] if i != cat.get('facoltativo')]
    for s in soglie:
        sel = {x for x, n in voci.items() if n >= s}
        out[s] = (len(sel), {i: len(sel & p) for i, p in presenti.items()}, complete(sel, presenti, cat['necessari']),
                  {i: len(sel & uniti[i]) for i in cat.get('ricavati', {})},
                  complete(sel, uniti, cat['necessari']), complete(sel, uniti, ridotti))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--wikidata', action='store_true')
    ap.add_argument('--selftest', action='store_true')
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    global SERVER
    SERVER = WDQS if a.wikidata else QLEVER
    file_cache = 'conta-cache.json'
    cache = json.load(open(file_cache, encoding='utf-8')) if os.path.exists(file_cache) else {}
    risultati = {nome: conta(cache, file_cache, nome, cat) for nome, cat in CATEGORIE.items()}
    for nome, soglie in risultati.items():
        print(f'\n== {nome} == (indispensabili: {", ".join(CATEGORIE[nome]["necessari"])})')
        facoltativo = CATEGORIE[nome].get('facoltativo')
        for s, (tot, per, complete, ricavati, con, senza) in soglie.items():
            print(f'  almeno {s} pagine Wikipedia: {tot} voci, COMPLETE {complete}')
            print('     ' + ', '.join(f'{i} {n}' for i, n in per.items()))
            if ricavati:
                print('     con i dati ricavati: ' + ', '.join(f'{i} {n}' for i, n in ricavati.items()) + f' -> COMPLETE {con}')
                print(f'     e senza richiedere {facoltativo}: COMPLETE {senza}')


def selftest():
    global sparql

    def finta(q):
        uri = 'http://www.wikidata.org/entity/'
        if 'P279*' in q:
            return [{'x': {'value': uri + 'Q95074'}}]
        if 'wdt:P31 ?n' in q:
            return [{'x': {'value': uri + x}, 'n': {'value': uri + 'Q95074'}} for x in ('Q1', 'Q2')]
        if '?n' in q:
            return [{'x': {'value': 'http://www.wikidata.org/entity/Q1'}, 'n': {'value': '50'}},
                    {'x': {'value': 'http://www.wikidata.org/entity/Q2'}, 'n': {'value': '12'}}]
        return [{'x': {'value': 'http://www.wikidata.org/entity/Q1'}}]
    sparql = finta
    for nome, cat in CATEGORIE.items():
        r = conta({}, None, nome, cat)
        alta = cat.get('soglie', SOGLIE)
        assert r[alta[0]][0] == 2 and r[alta[0]][2] == 1 and r[alta[-1]][0] == 1, (nome, r)
    print('ok')


if __name__ == '__main__':
    main()
