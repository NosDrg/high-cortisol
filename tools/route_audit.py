"""Compare candidate routing and generic tool availability using instructions only.

python -B tools/route_audit.py --baseline ../probe-1.5.2 --out reports/routes.json
No task environments, model calls, scoring or changes to public inputs. The two
project paths must refer to trusted local code. Data never comes from a job.
"""
import argparse
from collections import Counter, defaultdict
from importlib import import_module, util
import inspect
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
KEY = re.compile(r'"([a-zA-Z_]\w*)"(?=\s*:)')
sys.dont_write_bytecode = True


def variants(task):
    """Use script-wide, repeatable substitutions. No answer data is read."""
    # A prefix can leave a substring check intact. Test full replacement too.
    names = {v: f"field_{i}" for i, v in enumerate(sorted(set(KEY.findall(task))), 1)}
    changed = KEY.sub(lambda m: '"' + names[m[1]] + '"', task)
    output = task.replace('/app/output/answer.json', '/app/output/result.json')
    yield 'output_name', output
    yield 'key_prefix', KEY.sub(r'"new_\1"', task)
    yield 'key_replacement', changed
    yield 'warranty_book', task.replace('so_bao_hanh.xlsx', 'lich_su_bao_hanh.xlsx')
    if re.search(r"\bYC-\d+\b",task):
        yield 'ticket_prefix', re.sub(r"\bYC-", "REQ-", task)
    yield 'paraphrase', re.sub(r'\bđang chờ duyệt\b', 'đang đợi phê duyệt',
                               task.replace('Hãy xử lý', 'Vui lòng giải quyết'))
    yield 'combined', changed.replace('/app/output/answer.json','/app/output/result.json').replace(
        'so_bao_hanh.xlsx','lich_su_bao_hanh.xlsx').replace('YC-', 'REQ-')


class Version:
    """Isolate module-level imports for the two snapshots under separate names."""
    def __init__(self, root, alias):
        source = root / 'kit' / 'braindead' / '__init__.py'
        spec = util.spec_from_file_location(alias, source)
        package = util.module_from_spec(spec)
        sys.modules[alias] = package
        spec.loader.exec_module(package)
        self.version = package.__version__
        self.package = alias
        for name in ('desk', 'queue_ui', 'shop', 'mailroom', 'records', 'folder_check',
                     'actions', 'delivery', 'special'):
            setattr(self, name, import_module(alias+'.'+name))

    def route(self, task):
        # First matching candidate. No checks requiring application data.
        if self.folder_check.applies(task):
            return 'folder_check'
        doc = self.records.Workflow(SimpleNamespace(env=SimpleNamespace(task=task)))
        if doc.backup or doc.config:
            return 'records.' + ('backup' if doc.backup else 'config')
        ui = self.queue_ui.detect(task)
        if ui:
            return 'queue_ui.' + ui
        desktop = self.desk.desktop_task(task)
        if desktop:
            return 'desk.' + desktop
        request = self.shop.recognize(task)
        if request:
            return 'shop.' + request['kind']
        mail = self.mailroom.kind_for(task)
        return ('mailroom.' + mail) if mail else None

    def generic_checks(self, tasks):
        # Exercise the controller constructor with specialization disabled, if
        # that switch exists. No "holdout score" is implied by these checks.
        engine = import_module(self.package+'.engine')
        use_engine = 'general_only' in inspect.signature(engine.Engine).parameters
        if not use_engine and 'general_only' not in inspect.signature(self.delivery.Delivery).parameters:
            return None
        grouped = defaultdict(Counter)
        for task_id, task in tasks.items():
            group = grouped[task_id.rsplit('.', 1)[0]]
            group['n'] += 1
            if use_engine:
                agent = engine.Engine(client=None, models=sorted(engine.ALLOWED), environment=None,
                                      instruction=task, logs=None, context=SimpleNamespace(),
                                      general_only=True)
                env = agent.env
            else:
                env = self.actions.Container(None, task)
                self.delivery.Delivery(env, 24, general_only=True)
            available = {tool['function']['name'] for tool in env.tools}
            minimum = {'python', 'view_image', 'document', 'finish'}
            if use_engine:
                minimum.update({'work_plan','apply_rules','verify_work'})
            if self.special._desktop(task):
                minimum.add('gui')
            if '/app/output/answer.json' in task:
                minimum.add('write_json')
            group['generic_tools_present'] += int(minimum <= available)
        return dict(families=len(grouped), cases=len(tasks), constructor='Engine' if use_engine else 'Delivery',
                    generic_tools_present=sum(g['generic_tools_present'] for g in grouped.values()),
                    by_family=dict(grouped))

    def refund(self):
        result = {}
        for label in ('Hàng lỗi','Hàng bị thất lạc'):
            record = {'items': [['P-01', 60000, label]], 'reason': None}
            data = {'records': {'YC-30': {'order':'Đơn DH-9 có P-01 x 1, giá 100000 đ'}},
                    'policy':f'Lý do được hoàn tiền: {label}. Hoàn 60% giá trị hàng.'}
            try:
                self.shop.validate('refund', {'YC-30':record}, data)
            except ValueError:
                result[label] = False
            else:
                result[label] = True
        return result


def run(root, baseline):
    old, new = Version(baseline,'_routes_base'), Version(root,'_routes_current')
    tasks = {f.parent.name:f.read_text('utf-8-sig') for f in
             sorted((root/'kit/tasks/public').glob('*/instruction.md'))}
    if not tasks:
        raise RuntimeError('No public instructions found')
    for name, task in tasks.items():
        if (baseline/'kit/tasks/public'/name/'instruction.md').read_text('utf-8-sig') != task:
            raise ValueError('Instruction mismatch: '+name)
    all_pairs = {name:(old.route(t),new.route(t)) for name,t in tasks.items()}
    matched = {name for name,(a,b) in all_pairs.items() if a}
    rows = {}
    for name in sorted(matched):
        task = tasks[name]
        original, current = all_pairs[name]
        for change, revised in variants(task):
            if revised == task:
                continue
            details = rows.setdefault(change,dict(n=0, before_lost=[], after_lost=[], after_different=[], shop_read_only=[]))
            details['n'] += 1
            before_variant, after_variant = old.route(revised),new.route(revised)
            if before_variant != original:
                details['before_lost'].append(name)
            # Compare against the baseline route, avoiding a denominator change
            # if a formerly supported case is no longer routed on original text.
            if current != original or after_variant != original:
                details['after_lost'].append(name)
            if after_variant and after_variant.startswith('shop.') and new.shop.recognize(revised).get('read_only'):
                details['shop_read_only'].append(name)
            if after_variant and after_variant != original:
                details['after_different'].append(name)
    counts = {k:{field:(v if isinstance(v,int) else len(v)) for field,v in row.items()}
              for k,row in rows.items()}
    return dict(
        scope='Six candidate detectors only. Lost means original route not retained. '
              'A general fallback is not a failure. No actions, model calls or scores. '
              'The generic constructor check groups all masked examples by family. '
              'This is not leave-one-type-out task evaluation.',
        detectors=['folder_check','records','queue_ui','desk','shop','mailroom'],
        before=old.version, after=new.version, tasks=len(tasks),
        before_detected=len(matched), after_detected=sum(bool(b) for a,b in all_pairs.values()),
        original_route_changes=[name for name,(a,b) in all_pairs.items() if a!=b],
        variants=counts, refund_acceptance=dict(before=old.refund(), after=new.refund()),
        generic_constructor=new.generic_checks(tasks), details=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline',type=Path,required=True, help='Trusted older project containing kit/')
    parser.add_argument('--out',type=Path,help='Optional JSON report, use a new filename')
    args = parser.parse_args()
    report = run(ROOT,args.baseline.resolve())
    if args.out:
        args.out.parent.mkdir(parents=True,exist_ok=True)
        with args.out.open('x',encoding='utf8') as out:
            json.dump(report,out,ensure_ascii=False,indent=2)
    print('Compare',report['before'],report['after'],'detected',
          report['before_detected'],report['after_detected'],'of',report['tasks'])
    print('Mutation                 changed   lost before   lost after   other route')
    for mutation,row in report['variants'].items():
        print(f'{mutation:<24}{row["n"]:>8}{row["before_lost"]:>14}'
              f'{row["after_lost"]:>13}{row["after_different"]:>14}')
    generic = report['generic_constructor']
    if not generic or generic["cases"]!=100 or generic["generic_tools_present"]!=generic["cases"]:
        raise SystemExit("Incomplete public routing or missing generic tools")
    print('Refund label accepted:',report['refund_acceptance'])
    if generic:
        print('Generic tool availability:',generic['generic_tools_present'],'of',
              generic['cases'],'cases across',generic['families'],'families')


if __name__ == '__main__':
    main()

