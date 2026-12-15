#!/usr/bin/env python3
"""Trasforma libri-dati.json (output di estrai_libri.py) nei file compatti che l'app scarica, con manifest e impronte.

Uso (dalla cartella tools):
    python pubblica_libri.py                 # legge libri-dati.json, scrive ../generated/wikidata-libri/
    python pubblica_libri.py --selftest

File prodotti (cartella generated/wikidata-libri/):
    autori.json, libri.json, personaggi.json   elenchi di voci con gli indizi (chiavi corte, liste senza ripetizioni)
    nomi.json                                  nomi in en/it/es/fr/de delle persone, luoghi, generi e opere collegati
    manifest.json                              versione, data, conteggi, byte e sha256 di ogni file
Le entita' sono indicate con il codice Wikidata (Q...): i nomi uguali non si confondono.
Voce: i = codice, l = pagine Wikipedia, lv = livello (1 facile, 2 medio, 3 difficile), n = nome [en, it, es, fr, de].
"""
import argparse, hashlib, json, os

LINGUE = ['en', 'it', 'es', 'fr', 'de']
LIVELLI = {1: 'facile', 2: 'medio', 3: 'difficile'}
# chiave corta -> (indizio, tipo): lista = codici (nomi in nomi.json), v = valore com'e'
CAMPI = {
    'autori': {'naz': ('nazionalita', 'lista'), 'nas': ('nascita', 'v'), 'luo': ('luogo', 'lista'), 'gen': ('genere', 'lista'),
               'ope': ('opere', 'lista'), 'pre': ('premi', 'lista'), 'cor': ('corrente', 'lista')},
    'libri': {'aut': ('autore', 'lista'), 'a': ('anno', 'v'), 'gen': ('genere', 'lista'), 'per': ('personaggi', 'lista'),
              'lin': ('lingua', 'lista'), 'amb': ('ambientazione', 'lista'), 'inc': ('incipit', 'v')},
    'personaggi': {'tit': ('titolo', 'lista'), 'aut': ('autore', 'lista'), 'a': ('anno', 'v'), 'gen': ('genere', 'lista'), 'mes': ('mestiere', 'lista')},
}


def nome5(n):
    """Nomi come lista [en, it, es, fr, de]; le lingue uguali all'inglese o mancanti diventano '' (l'app ripiega sull'inglese)."""
    en = n.get('en', '')
    return [en] + [n.get(l, '') if n.get(l, '') != en else '' for l in LINGUE[1:]]


def pulisci(d):
    """Restituisce (liste per categoria, codici delle entita' usate)."""
    out, usati = {}, set()
    for nome, voci in d['voci'].items():
        lista = []
        for v in voci:
            r = {'i': v['i'], 'l': v['l'], 'lv': v['lv'], 'n': nome5(v['n'])}
            for chiave, (indizio, tipo) in CAMPI[nome].items():
                val = v['v'].get(indizio)
                if val in (None, [], {}):
                    continue
                if tipo == 'lista':
                    usati.update(val)
                r[chiave] = val
            lista.append(r)
        out[nome] = lista
    return out, usati


def nomi_file(d, usati):
    return {q: nome5(d['entita'][q]) for q in sorted(usati, key=lambda q: int(q[1:])) if d['entita'].get(q, {}).get('en')}


def scrivi(cartella, liste, nomi, creato):
    os.makedirs(cartella, exist_ok=True)
    file_ = []
    for nome, dati in dict(liste, nomi=nomi).items():
        blob = json.dumps(dati, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        open(os.path.join(cartella, nome + '.json'), 'wb').write(blob)
        file_.append({'nome': nome + '.json', 'byte': len(blob), 'sha256': hashlib.sha256(blob).hexdigest()})
    versione = hashlib.sha256(''.join(f['sha256'] for f in file_).encode()).hexdigest()[:12]
    manifest = {'versione': versione, 'creato': creato, 'fonte': 'Wikidata (CC0 1.0), https://www.wikidata.org',
                'voci': {k: len(v) for k, v in liste.items()}, 'nomi': len(nomi), 'file': file_}
    open(os.path.join(cartella, 'manifest.json'), 'w', encoding='utf-8').write(json.dumps(manifest, ensure_ascii=False, indent=1) + '\n')
    return manifest


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--dati', default='libri-dati.json')
    ap.add_argument('--out', default=os.path.join('..', 'generated', 'wikidata-libri'))
    ap.add_argument('--selftest', action='store_true')
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    d = json.load(open(a.dati, encoding='utf-8'))
    liste, usati = pulisci(d)
    manifest = scrivi(a.out, liste, nomi_file(d, usati), d['creato'])
    print('Pubblicato in', a.out, '- versione', manifest['versione'])
    for f in manifest['file']:
        print(f"  {f['nome']}: {f['byte'] / 1e6:.2f} MB")
    print('  voci:', manifest['voci'], '- nomi:', manifest['nomi'])


def selftest():
    assert nome5({'en': 'Rome', 'it': 'Roma', 'es': 'Roma', 'fr': 'Rome', 'de': 'Rom'}) == ['Rome', 'Roma', 'Roma', '', 'Rom']
    d = {'creato': '2026-01-01',
         'entita': {'Q1': {'en': 'Italy', 'it': 'Italia'}, 'Q2': {'en': 'Novel'}, 'Q3': {'it': 'senza inglese'}},
         'voci': {'autori': [{'i': 'Q10', 'l': 50, 'lv': 1, 'n': {'en': 'Dante', 'it': 'Dante'}, 'v': {'nazionalita': ['Q1'], 'nascita': 1265, 'genere': ['Q2', 'Q3']}}],
                  'libri': [{'i': 'Q11', 'l': 20, 'lv': 2, 'n': {'en': 'Inferno'}, 'v': {'autore': ['Q10'], 'anno': 1320, 'incipit': {'it': 'Nel mezzo'}}}],
                  'personaggi': []}}
    d['entita']['Q10'] = {'en': 'Dante'}
    liste, usati = pulisci(d)
    assert liste['autori'][0] == {'i': 'Q10', 'l': 50, 'lv': 1, 'n': ['Dante', '', '', '', ''], 'naz': ['Q1'], 'nas': 1265, 'gen': ['Q2', 'Q3']}, liste
    assert liste['libri'][0]['inc'] == {'it': 'Nel mezzo'} and liste['libri'][0]['aut'] == ['Q10']
    n = nomi_file(d, usati)
    assert set(n) == {'Q1', 'Q2', 'Q10'} and n['Q1'] == ['Italy', 'Italia', '', '', '']     # Q3 non ha il nome inglese: fuori
    m = scrivi('/tmp/libri-pub-selftest', liste, n, '2026-01-01')
    assert m['voci'] == {'autori': 1, 'libri': 1, 'personaggi': 0} and len(m['versione']) == 12 and len(m['file']) == 4
    print('ok')


if __name__ == '__main__':
    main()
