#!/usr/bin/env python3
"""Fase 2 dei dati di BookHound: per autori, libri e personaggi con gli indizi completi scarica i valori veri e i nomi in 5 lingue
(Wikidata, CC0).

Uso (da questa cartella, dopo conta_libri.py: ne riusa gli elenchi gia' scaricati in conta-cache.json):
    python estrai_libri.py --wikidata      # query.wikidata.org
    python estrai_libri.py                 # QLever
    python estrai_libri.py --selftest

Tutto resta in libri-cache.json: se una richiesta fallisce basta rilanciare, riparte da li'. Scrive libri-dati.json.
"""
import argparse, hashlib, json, os, re, sys, time
from collections import Counter

import conta_libri as conta

LINGUE = ['en', 'it', 'es', 'fr', 'de']
MASSIMO = 3     # al massimo 3 valori per indizio
# livello 1 = facile, 2 = medio, 3 = difficile: pagine Wikipedia minime per i livelli 1, 2 e 3
LIVELLI = {'autori': (40, 20, 10), 'libri': (40, 20, 10), 'personaggi': (20, 10, 5)}
# indizi che una voce deve avere (sui libri i personaggi si mostrano solo quando ci sono)
OBBLIGATORI = {'autori': ['nazionalita', 'nascita', 'luogo', 'genere', 'opere'],
               'libri': ['autore', 'anno', 'genere'],
               'personaggi': ['titolo', 'autore', 'anno', 'genere']}
# nomi degli indizi di conta_libri.py corrispondenti agli obbligatori
IN_CONTA = {'opere': 'opere famose'}
RDFS = 'PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#> '
DATE = 'PREFIX p: <http://www.wikidata.org/prop/> PREFIX psv: <http://www.wikidata.org/prop/statement/value/> '


def qid(uri):
    m = re.search(r'/entity/(Q\d+)$', uri or '')
    return m.group(1) if m else None


def anno(raw):
    m = re.match(r'^(-?\d{1,6})-', raw or '')
    return int(m.group(1)) if m else None


def data_nascita(raw, precisione):
    """'AAAA-MM-GG' se Wikidata conosce il giorno, altrimenti il solo anno; None se e' piu' vaga dell'anno."""
    if int(precisione) >= 11 and not raw.startswith('-'):
        return raw[:10]
    return anno(raw) if int(precisione) >= 9 else None


def scegli(nome, voci, presenti, uniti):
    """Voci da scaricare: [(id, pagine, livello)], dalle piu' note."""
    soglie = LIVELLI[nome]
    sel = {x for x, n in voci.items() if n >= soglie[-1]}
    for indizio in OBBLIGATORI[nome]:
        sel &= uniti[IN_CONTA.get(indizio, indizio)]
    return [(x, voci[x], next(i + 1 for i, s in enumerate(soglie) if voci[x] >= s))
            for x in sorted(sel, key=lambda x: (-voci[x], x))]


class Scarico:
    def __init__(self, cache, file_cache):
        self.cache, self.file_cache = cache, file_cache

    def righe(self, etichetta, ids, seleziona, condizione, prefissi=''):
        """Righe della query (liste nell'ordine di `seleziona`) per le voci indicate, a blocchi."""
        campi = [c.strip('?') for c in seleziona.split()]
        for i in range(0, len(ids), conta.BLOCCO):
            blocco = ' '.join('wd:' + x for x in ids[i:i + conta.BLOCCO])
            k = f'{etichetta}#{hashlib.sha1(blocco.encode()).hexdigest()[:10]}'
            q = f'{prefissi}SELECT {seleziona} WHERE {{ VALUES ?x {{ {blocco} }} {condizione} }}'
            for r in conta.esegui(self.cache, self.file_cache, k, q, campi):
                if len(r) == len(campi):
                    yield r

    def entita(self, etichetta, ids, condizione):
        """{id: [id collegati, senza ripetizioni, in ordine stabile]}"""
        out = {}
        for x, v in self.righe(etichetta, ids, '?x ?v', condizione):
            if qid(v):
                out.setdefault(qid(x), set()).add(qid(v))
        return {x: sorted(v, key=lambda q: int(q[1:])) for x, v in out.items()}

    def per_notorieta(self, etichetta, ids, condizione):
        """{id: [(pagine, id collegato)] dal piu' noto}"""
        out = {}
        for x, v, n in self.righe(etichetta, ids, '?x ?v ?n', condizione + ' ?v wikibase:sitelinks ?n .'):
            if qid(v):
                out.setdefault(qid(x), {})[qid(v)] = int(n)
        return {x: sorted(((n, q) for q, n in d.items()), key=lambda t: (-t[0], int(t[1][1:]))) for x, d in out.items()}


def piu_frequenti(coppie):
    """[(valore, da_dove)] -> i valori piu' ricorrenti"""
    conteggio = Counter(v for v, _ in set(coppie))
    return [v for v, _ in sorted(conteggio.items(), key=lambda t: (-t[1], int(t[0][1:])))][:MASSIMO]


def autori(s, ids):
    out = {x: {} for x in ids}

    def metti(campo, dati):
        for x, v in dati.items():
            if v and campo not in out[x]:
                out[x][campo] = v[:MASSIMO]
    metti('nazionalita', s.entita('a:nazionalita', ids, '?x wdt:P27 ?v .'))
    metti('luogo', s.entita('a:luogo', ids, '?x wdt:P19 ?v .'))
    metti('genere', s.entita('a:genere', ids, '?x wdt:P136 ?v .'))
    metti('premi', s.entita('a:premi', ids, '?x wdt:P166 ?v .'))
    metti('corrente', s.entita('a:corrente', ids, '?x wdt:P135 ?v .'))
    for x, raw, precisione in s.righe('a:nascita', ids, '?x ?v ?p',
                                      '?x p:P569 ?st . ?st a wikibase:BestRank ; psv:P569 ?d . ?d wikibase:timeValue ?v ; wikibase:timePrecision ?p .', DATE):
        valore = data_nascita(raw, precisione)
        if valore is not None:
            out[qid(x)].setdefault('nascita', valore)
    metti('opere', {x: [q for _, q in v] for x, v in s.per_notorieta('a:opere', ids, '?x wdt:P800 ?v .').items()})
    # dove mancano sull'autore, si ricavano dalle sue opere
    senza = [x for x in ids if 'opere' not in out[x]]
    metti('opere', {x: [q for _, q in v] for x, v in s.per_notorieta('a:opere-ricavate', senza, '?v wdt:P50 ?x .').items()})
    senza = [x for x in ids if 'genere' not in out[x]]
    coppie = {}
    for x, v, w in s.righe('a:genere-ricavato', senza, '?x ?v ?w', '?w wdt:P50 ?x ; wdt:P136 ?v .'):
        if qid(v):
            coppie.setdefault(qid(x), []).append((qid(v), w))
    metti('genere', {x: piu_frequenti(c) for x, c in coppie.items()})
    return out


def libri(s, ids):
    out = {x: {} for x in ids}

    def metti(campo, dati, massimo=MASSIMO):
        for x, v in dati.items():
            if v:
                out[x][campo] = v[:massimo]
    for campo, prop in (('autore', 'P50'), ('genere', 'P136'), ('lingua', 'P407'), ('ambientazione', 'P840')):
        metti(campo, s.entita(f'l:{campo}', ids, f'?x wdt:{prop} ?v .'))
    for x, v in s.righe('l:anno', ids, '?x ?v', '?x wdt:P577 ?v .'):
        a = anno(v)
        if a is not None and a <= time.gmtime().tm_year:
            out[qid(x)]['anno'] = min(a, out[qid(x)].get('anno', a))
    personaggi = s.per_notorieta('l:personaggi', ids, '?x wdt:P674 ?v .')
    ricavati = s.per_notorieta('l:personaggi-ricavati', ids,
                               '?v wdt:P1441 ?x . VALUES ?k { wd:Q3658341 wd:Q15632617 } ?v wdt:P31 ?k .')
    for x in ids:
        uniti = sorted(set(personaggi.get(x, []) + ricavati.get(x, [])), key=lambda t: (-t[0], int(t[1][1:])))
        if uniti:
            out[x]['personaggi'] = [q for _, q in uniti][:MASSIMO]
    for x, testo, lingua in s.righe('l:incipit', ids, '?x ?v ?lang', '?x wdt:P1922 ?v . BIND(LANG(?v) AS ?lang)'):
        out[qid(x)].setdefault('incipit', {}).setdefault(lingua, testo)
    return out


def personaggi(s, ids):
    out = {x: {} for x in ids}
    opera = conta.OPERA
    tutte = s.per_notorieta('p:opere', ids, f'?x {opera} ?v .')
    # tipo, autore, anno e genere si chiedono direttamente alle opere: unire tutto in una query manda in errore il server
    opere_ids = sorted({q for v in tutte.values() for _, q in v}, key=lambda q: int(q[1:]))
    tipi = set(f'{conta.TIPI_LIBRO} {conta.TIPI_SERIE}'.replace('wd:', '').split())
    sono_libri = {qid(w) for w, t in s.righe('p:opere-tipo', opere_ids, '?x ?t', '?x wdt:P31 ?t .') if qid(t) in tipi}
    dati = {}
    for campo, percorso in (('autore', 'wdt:P50'), ('anno', 'wdt:P577'), ('genere', 'wdt:P136')):
        for w, v in s.righe(f'p:opera-{campo}', opere_ids, '?x ?v', f'?x {percorso} ?v .'):
            valore = anno(v) if campo == 'anno' else qid(v)
            if campo == 'anno' and valore is not None and valore > time.gmtime().tm_year:
                continue
            if valore is not None:
                dati.setdefault((qid(w), campo), set()).add(valore)
    creatori = s.entita('p:creatore', ids, '?x wdt:P170 ?v .')
    mestieri = s.entita('p:mestiere', ids, '?x wdt:P106 ?v .')
    for x in ids:
        v = personaggio([q for _, q in tutte.get(x, []) if q in sono_libri], creatori.get(x, []), dati)
        if v is None:
            continue
        if x in mestieri:
            v['mestiere'] = mestieri[x][:MASSIMO]
        out[x] = v
    return out


def personaggio(libri_, creatori, dati):
    """Indizi di un personaggio dai suoi libri (dal piu' noto). None se e' nato fuori dai libri (fumetto, film...)."""
    if not libri_:
        return {}
    autori_ = set().union(*(dati.get((w, 'autore'), set()) for w in libri_))
    creatori = set(creatori)
    if creatori and autori_ and not creatori & autori_:
        return None     # chi l'ha creato non ha scritto nessuno dei libri in cui compare
    anni = {w: min(dati[(w, 'anno')]) for w in libri_ if (w, 'anno') in dati}
    dal_primo = sorted(libri_, key=lambda w: anni.get(w, 10 ** 6))
    v = {}
    autore = creatori or next((dati[(w, 'autore')] for w in dal_primo if (w, 'autore') in dati), set())
    if autore:
        v['autore'] = sorted(autore, key=lambda q: int(q[1:]))[:MASSIMO]
    if anni:
        v['anno'] = min(anni.values())
    genere = next((dati[(w, 'genere')] for w in libri_ if (w, 'genere') in dati), None)
    if genere:
        v['genere'] = sorted(genere, key=lambda q: int(q[1:]))[:MASSIMO]
    # titoli candidati: prima i libri dell'autore indicato; quelli che svelano il nome si scartano piu' avanti
    # solo libri dello stesso autore (niente fanfiction e libri altrui), dal piu' noto
    v['titolo'] = [w for w in libri_ if dati.get((w, 'autore'), set()) & autore]
    return v


CATEGORIE = {'autori': autori, 'libri': libri, 'personaggi': personaggi}
# voci tolte a mano: non sono libri da quiz
ESCLUSI = {'Q7813'}     # Dichiarazione universale dei diritti umani
CON_ENTITA = {'nazionalita', 'luogo', 'genere', 'premi', 'corrente', 'opere', 'autore', 'lingua', 'ambientazione', 'personaggi',
              'titolo', 'mestiere'}


def nomi(s, ids):
    """{id: {lingua: nome}}; 'mul' (nome uguale in tutte le lingue) vale per le lingue che mancano."""
    filtro = ', '.join(f'"{l}"' for l in LINGUE + ['mul'])
    out = {}
    for x, testo, lingua in s.righe('nomi', ids, '?x ?l ?lang',
                                    f'?x rdfs:label ?l . FILTER(LANG(?l) IN ({filtro})) BIND(LANG(?l) AS ?lang)', RDFS):
        out.setdefault(qid(x), {})[lingua] = testo
    for n in out.values():
        comune = n.pop('mul', None)
        if comune:
            for l in LINGUE:
                n.setdefault(l, comune)
    return out


def estrai(cache_conta, file_conta, s):
    scelte, valori = {}, {}
    for nome, funzione in CATEGORIE.items():
        voci, presenti, uniti = conta.raccogli(cache_conta, file_conta, nome, conta.CATEGORIE[nome])
        scelte[nome] = scegli(nome, voci, presenti, uniti)
        print(f'\n== {nome}: {len(scelte[nome])} voci da scaricare ==')
        valori[nome] = funzione(s, [x for x, _, _ in scelte[nome]])
    tutti = set()
    for nome, per_voce in valori.items():
        tutti |= set(per_voce)
        tutti |= {q for v in per_voce.values() for campo, lista in v.items() if campo in CON_ENTITA for q in lista}
    print(f'\n== nomi: {len(tutti)} ==')
    et = nomi(s, sorted(tutti, key=lambda q: int(q[1:])))

    risultato, usate = {}, set()
    for nome, per_voce in valori.items():
        risultato[nome] = []
        for x, pagine, livello in scelte[nome]:
            v = {}
            for campo, val in per_voce[x].items():
                if campo in CON_ENTITA:
                    val = [q for q in val if 'en' in et.get(q, {})]
                if val not in (None, [], {}):
                    v[campo] = val
            if x in ESCLUSI or 'en' not in et.get(x, {}) or any(c not in v for c in OBBLIGATORI[nome]):
                continue
            for campo in SVELABILI[nome]:
                restano = [q for q in v.get(campo, []) if not svela(et[x], et[q])]
                if restano:
                    v[campo] = restano
                else:
                    v.pop(campo, None)
            if nome == 'personaggi' and 'titolo' in v:
                v['titolo'] = v['titolo'][:1]
            if nome == 'libri' and 'autore' not in v:
                continue
            usate.update(q for campo, val in v.items() if campo in CON_ENTITA for q in val)
            risultato[nome].append({'i': x, 'l': pagine, 'lv': livello, 'n': et[x], 'v': v})
    return {'creato': time.strftime('%Y-%m-%d'), 'fonte': 'Wikidata (CC0 1.0), https://www.wikidata.org', 'voci': risultato,
            'entita': {q: et[q] for q in sorted(usate, key=lambda q: int(q[1:]))}}


def svela(risposta, indizio):
    """True se un nome contiene l'altro, a parole intere, in una qualsiasi lingua."""
    def pulito(t):
        return ' ' + ' '.join(re.findall(r'\w+', t.casefold())) + ' '
    a, b = ({pulito(t) for t in n.values()} for n in (risposta, indizio))
    return any(len(min(x, y, key=len)) > 5 and (x in y or y in x) for x in a for y in b)


# indizi da cui si toglie cio' che svela la risposta (se non resta nulla, la voce si tiene senza quell'indizio)
SVELABILI = {'autori': ['opere'], 'libri': ['personaggi', 'autore'], 'personaggi': ['titolo']}


def apri(nome):
    return json.load(open(nome, encoding='utf-8')) if os.path.exists(nome) else {}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--wikidata', action='store_true')
    ap.add_argument('--selftest', action='store_true')
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    conta.SERVER = conta.WDQS if a.wikidata else conta.QLEVER
    dati = estrai(apri('conta-cache.json'), 'conta-cache.json', Scarico(apri('libri-cache.json'), 'libri-cache.json'))
    json.dump(dati, open('libri-dati.json', 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('\nRIASSUNTO')
    for nome, voci in dati['voci'].items():
        livelli = Counter(v['lv'] for v in voci)
        print(f'  {nome}: {len(voci)} voci (facile {livelli[1]}, medio {livelli[2]}, difficile {livelli[3]})')
    incipit = [v['v']['incipit'] for v in dati['voci']['libri'] if 'incipit' in v['v']]
    lingue = Counter(l for i in incipit for l in i)
    print(f'  libri con incipit: {len(incipit)} ({", ".join(f"{l} {n}" for l, n in lingue.most_common(6))})')
    print(f'  {len(dati["entita"])} nomi collegati')
    print('Salvato libri-dati.json')


def selftest():
    E = 'http://www.wikidata.org/entity/'
    assert data_nascita('1564-04-23T00:00:00Z', '11') == '1564-04-23' and data_nascita('1564-01-01T00:00:00Z', '9') == 1564
    assert data_nascita('-0700-01-01T00:00:00Z', '11') == -700 and data_nascita('1500-01-01T00:00:00Z', '7') is None
    assert scegli('personaggi', {'Q1': 30, 'Q2': 6, 'Q3': 4},
                  *[{i: {'Q1', 'Q2', 'Q3'} for i in OBBLIGATORI['personaggi']}] * 2) == [('Q1', 30, 1), ('Q2', 6, 3)]

    def finta(q):
        ids = re.findall(r'wd:(Q\d+)', q.split('}')[0])
        campi = q.split('SELECT', 1)[1].split('WHERE')[0].replace('DISTINCT', '').split()
        campi = [c.strip('?') for c in campi]
        righe = []
        for x in ids:
            if 'wdt:P31 ?t' in q:
                valori = {'t': E + 'Q8261'}
            elif 'rdfs:label' in q:
                valori = {'l': 'nome ' + x, 'lang': 'mul'}
            elif 'timeValue' in q:
                valori = {'v': '1900-05-02T00:00:00Z', 'p': '11'}
            elif 'wdt:P1922' in q:
                valori = {'v': "C'era una volta", 'lang': 'it'}
            elif 'wdt:P577' in q:
                valori = {'v': '1950-01-01T00:00:00Z', 'w': E + 'Q900'}
            else:
                valori = {'v': E + 'Q900', 'w': E + 'Q900', 'n': '30'}
            valori['x'] = E + x
            righe.append({c: {'value': valori[c]} for c in campi})
        return righe
    conta.sparql = finta
    conta.raccogli = lambda *a: ({'Q1': 50, 'Q2': 12}, *[{i: {'Q1', 'Q2'} for c in OBBLIGATORI.values() for i in
                                                          [IN_CONTA.get(x, x) for x in c]}] * 2)
    d = estrai({}, None, Scarico({}, None))
    assert [len(v) for v in d['voci'].values()] == [2, 2, 2], d
    a, l, p = (d['voci'][n][0] for n in ('autori', 'libri', 'personaggi'))
    assert a['v']['nascita'] == '1900-05-02' and a['v']['opere'] == ['Q900'] and a['lv'] == 1 and a['n']['it'] == 'nome Q1'
    assert l['v']['anno'] == 1950 and l['v']['incipit'] == {'it': "C'era una volta"} and l['v']['personaggi'] == ['Q900']
    assert p['v']['titolo'] == ['Q900'] and p['v']['anno'] == 1950 and d['entita']['Q900']['de'] == 'nome Q900'
    assert svela({'en': 'Harry Potter'}, {'it': 'Harry Potter e la pietra filosofale', 'en': 'x'})
    assert svela({'en': 'Count Dracula'}, {'en': 'Dracula'}) and not svela({'en': 'Emma'}, {'en': 'Gemma Bovery'})
    d2 = {('Q5', 'autore'): {'Q1'}, ('Q5', 'anno'): {1902}, ('Q5', 'genere'): {'Q7'}, ('Q6', 'autore'): {'Q1'}, ('Q6', 'anno'): {1887}}
    r = personaggio(['Q5', 'Q6'], ['Q1'], d2)
    assert r['anno'] == 1887 and r['autore'] == ['Q1'] and r['titolo'] == ['Q5', 'Q6'], r
    assert personaggio(['Q5'], ['Q99'], d2) is None
    print('ok')


if __name__ == '__main__':
    main()
