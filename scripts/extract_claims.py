"""Extract publication endpoints from retained run artifacts without running benchmarks."""
import csv
from functools import cache
import gzip
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean
import sys

from exp006 import paired
from substrate.proof_compilation.economics import source_cost

ROOT = Path(__file__).resolve().parents[1]

@cache
def read(path):
    raw = (ROOT / path).read_bytes()
    return json.loads(gzip.decompress(raw) if path.endswith('.gz') else raw)


def extract():
    claims = []

    def add(id_, comparison, unit, source, selector, values):
        claims.append(dict(id=id_, comparison=comparison, unit=unit, source=source,
                           sha256=sha256((ROOT / source).read_bytes()).hexdigest(),
                           selector=selector, procedure='python -B -m scripts.extract_claims --check', values=values))

    def select(id_, comparison, unit, source, *keys):
        value = read(source)
        for key in keys:
            value = value[key]
        add(id_, comparison, unit, source, '/'.join(map(str, keys)), value)

    f = 'evidence/experiment-001/summary.json'
    rows = [row for trial in read(f)['trials'] for row in trial['discovery'] if row['family'] in ('xor', 'cascade')]
    add('001', 'Library versus scratch on held-out compositions', 'oracle queries', f,
        'trials/*/discovery; filter cascade and xor; sum membership and equivalence by arm',
        {arm: dict(tasks=sum(row['arm'] == arm for row in rows), queries=sum(
            row['membership_queries'] + row['equivalence_queries'] for row in rows if row['arm'] == arm))
         for arm in ('scratch', 'library')})
    f = 'exp002-evidence/held-out-001/summary.json'
    add('002', 'Correlated founder outage', 'counts', f, 'runs; correlated profile; sum 16 seeds per policy',
        {arm: {k: sum(row[k] for row in read(f)['runs'] if row['profile'] == 'correlated' and row['policy'] == arm)
               for k in ('outage_served','outage_jobs','rare_outage_served','rare_outage_jobs','ending_durable_loss')}
         for arm in ('peer-feedback','resilient','pinned-local')})
    f = 'exp002-evidence/held-out-001/seed-127/drift-resilient.json.gz'
    trace = read(f)
    slots = {key for entries in trace['events'][0]['slots'].values() for key, _ in entries}
    add('002b', 'Essential custody slots in the retained drift example', 'capabilities', f,
        'events/0/slots unique capability digests; metrics/ending_durable_loss',
        dict(initial=len(slots), ending_loss=trace['metrics']['ending_durable_loss']))
    select('002c','Durable capability losses in the dual-disk destruction counterexample','capabilities',
           'exp002-evidence/held-out-001/summary.json','fault_cases','both-disks-destroyed','ending_durable_loss')
    select('003','Pinned cache minus mobile adaptive, mixed demand and independent faults','modeled cost units',
           'exp003-evidence/held-out-002/summary.json','paired_seed_effects','mixed/independent',
           'pinned-cache-minus-mobile-adaptive','modeled_cost')
    select('004','Adaptation main effect for abrupt reversal','modeled cost units per success',
           'exp004-evidence/held-out-001/summary.json','paired','reversal','cost_per_success','adaptation')
    f = 'exp005-evidence/held-out-001/summary.json'
    cells = read(f)['cells']
    add('005a','Continuous or selective adaptation relative to fixed','paired conditions',f,'cells/*/*/paired_elapsed_delta_ns/bootstrap_95',
        {arm:{'favors_fixed': sum(c[arm]['paired_elapsed_delta_ns']['bootstrap_95'][0] > 0 for c in cells.values()),
              'favors_adaptation': sum(c[arm]['paired_elapsed_delta_ns']['bootstrap_95'][1] < 0 for c in cells.values()),
              'total': len(cells)} for arm in ('adaptive','selective')})
    for id_, key, unit in [('005b','paired_elapsed_delta_ns','ns per request'),('005c','legacy_delta_pct','percent modeled credits')]:
        select(id_,'Continuous adaptation versus fixed, idle cached reversal at dwell 512',unit,f,'cells','idle/reuse/512','adaptive',key)
    f = 'exp006-evidence/held-out-001/summary.json'
    reps = read(f)['representations']['dense/idle']
    add('006a','Dense idle packed/deflate versus raw reference','bytes and ns',f,'representations/dense/idle',
        {k: {x: reps[k][x] for x in ('wire_bytes','actual_median','activate_ns','percent')} for k in ('reference/identity/raw','packed/identity/deflate')})
    for id_,key,unit in [('006b','evaluations','candidate evaluations'),('006c','search_wall_ns','nanoseconds')]:
        select(id_,'Retained versus fresh cumulative acquisition',unit,f,'cumulative',key)
    f = 'exp007-evidence/held-out-001/summary.json'
    select('007a','Relay smallest retained representation versus strongest conventional wire size','bytes',f,'transfer','relay','wire')
    for id_,key,unit in [('007b','distinct_evaluations','evaluations'),('007c','total_ns','nanoseconds')]:
        select(id_,'Retained components, compact objective, against fresh search',unit,f,'learning','joint-components/compact',key)
    f = 'exp008-evidence/held-out-002/summary.json'
    add('008','Forecast versus conventional on mandatory destination','paired percent',f,
        'thin/horizons/{12,36,72}/forecast/never/percent',
        {h: read(f)['thin']['horizons'][h]['forecast']['never']['percent'] for h in ('12','36','72')})
    f = 'exp009-evidence/held-out-001/summary.json'
    add('009','Forecast versus conventional at 144 episodes','paired percent',f,
        '{rpc,bulk,shift}/horizons/144/forecast/conventional/percent',
        {r: read(f)[r]['horizons']['144']['forecast']['conventional']['percent'] for r in ('rpc','bulk','shift')})
    f = 'exp010-evidence/held-out-001/summary.json'
    add('010','Combined retention against complete and conventional, 120 episodes','paired lifecycle estimates',f,
        'prefixes/120/effects/combined/{complete,conventional}',
        {a: read(f)['prefixes']['120']['effects']['combined'][a] for a in ('complete','conventional')})
    f = 'exp011-evidence/held-out-001/discovery-summary.json'
    add('011a','Unsketched behavior comparison','first solves',f,'first/behavior/details',
        {arm: {key: sum(x[key] for x in rows) for key in ('cases','solved')}
         for arm, rows in read(f)['first']['behavior']['details'].items()})
    select('011b','Factor versus exhaustive source proof on identical linked artifacts','nanoseconds',
           'exp011-evidence/held-out-001/physical-summary.json','all','source_proof_effect')
    source = 'exp011-evidence/held-out-001/manifest.json'
    blocks = [read(f'exp011-evidence/held-out-001/{name}')['rows'] for name in read(source)
              if name.startswith('physical-') and name.endswith('.json.gz')]
    rates = [[mean(source_cost(row['arms'][arm], arm) for row in block)
              for block in blocks] for arm in ('factor', 'linked')]
    add('011c', 'Factor versus exhaustive total source acquisition', 'nanoseconds', source,
        'physical-*.json.gz; sum seven measured source phases then compute paired seed effect', paired(*rates))
    f = 'evidence-012/held-out-002/discovery-summary.json'
    add('012a','Experiment 012 first encounters','first solves',f,'first',
        {arm: {key: sum(x[key] for x in rows) for key in ('cases','solved')}
         for arm, rows in read(f)['first'].items()})
    select('012b','Structural versus complete, ordinary 120 episode local lifecycle','paired percent',
           'evidence-012/held-out-002/lifecycle.json.gz','1x-local','prefixes','120','effects','structural/complete','percent')
    select('012c','Structural versus conventional, ordinary 120 episode modeled-link lifecycle','paired percent',
           'evidence-012/held-out-002/lifecycle.json.gz','1x-modeled-link','prefixes','120','effects','structural/conventional','percent')
    f = 'evidence-replication/paired-001/discovery.json'
    add('R1','Frozen replication, first encounters','first solves',f,'first',
        {a:{k:d[k] for k in ('cases','solved')} for a,d in read(f)['first'].items()})
    discovery = read(f)
    historical = [x for x in discovery['ablations'] if x['variant'] == 'add_only_historical']
    blind_cases = discovery['first']['blind']['cases']
    historical_keys = {(row['seed'], row['task']) for row in historical}
    if not historical or len(historical_keys) != len(historical) or len(historical) != blind_cases:
        raise ValueError('Historical-library ablation does not cover the blind first encounters.')
    additional = sum(not row['solved'] and row['solved_after'] for row in historical)
    lost = sum(row['solved'] and not row['solved_after'] for row in historical)
    add('R2','Historical components alone, coverage from adding the frozen library','additional first solves',f,
        'ablations/* variant=add_only_historical',
        dict(pairs=len(historical),additional=additional,lost=lost,changed=additional+lost))
    select('R5','Replication first-encounter coverage, structural versus complete under contract resampling',
           'percentage points',f,'effects','structural/complete','contract_resample_percentage_points')
    select('R3','Structural versus complete, ordinary 120 episode local lifecycle','paired percent',
           'evidence-replication/paired-001/lifecycle.json.gz','1x-local','prefixes','120','effects','structural/complete','percent')
    select('R4','Structural versus conventional, ordinary 120 episode modeled-link lifecycle','paired percent',
           'evidence-replication/paired-001/lifecycle.json.gz','1x-modeled-link','prefixes','120','effects','structural/conventional','percent')
    return claims


def main():
    claims = extract()
    directory = ROOT / 'data'
    path = directory / 'claims.json'
    if sys.argv[1:] == ['--check']:
        if json.loads(path.read_bytes()) != claims:
            raise SystemExit('Published claim values or source fingerprints differ.')
        print(f'{len(claims)} claim records match the retained or explicitly derived artifacts.')
        return
    path.write_text(json.dumps(claims, indent=2) + '\n', encoding='utf-8')
    with (directory / 'claims.csv').open('w', newline='', encoding='utf-8') as file:
        writer = csv.DictWriter(file, list(claims[0]))
        writer.writeheader()
        writer.writerows({**row,'values':json.dumps(row['values'],sort_keys=True)} for row in claims)


if __name__ == '__main__':
    main()
