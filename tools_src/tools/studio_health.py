"""Read-only source and registry preflight for the entire Studio."""
import argparse, ast, json, os, re, sys
from pathlib import Path


def build_readiness():
    """Fast path for the desktop opening screen. No source scan, hashing or build."""
    try:
        if __package__:
            from . import build_all_exes as builder
        else:
            import build_all_exes as builder
        if getattr(sys, "frozen", False):
            # The bundled interpreter is separate from the Python used to package tools.
            report = builder.guard.preflight(builder.DEFAULT_OUT)
            report["environment_note"] = "The workbench builder checks PyInstaller in its own Python environment."
            return report
        return builder.preflight()
    except (ImportError, OSError, RuntimeError, ValueError, AttributeError) as exc:
        return {"ok": False, "reasons": [f"Build checks unavailable. {exc}"], "volumes": []}


def missing_data(root, text):
    """Files a registry "data" text names that do not exist. It may list several files and add notes in words;
    a path with a <placeholder> only needs its folder."""
    if (root/text.replace('\\','/')).is_file(): return []
    paths=re.findall(r'(?:data|tools|docs)[\\/](?:<[^>]*>|[^\s,;()<>])+',text)
    if not paths: return [text]
    out=[]
    for p in paths:
        q=root/p.split('<')[0].replace('\\','/')
        if '<' in p: ok=(q if p.split('<')[0][-1] in '\\/' else q.parent).is_dir()
        else: ok=q.exists()
        if not ok: out.append(p)
    return out

def inspect(root):
    root=Path(root).resolve(); tools=root/'tools'; entries=[]; seen=set()
    for p in sorted((tools/'registry').glob('*.json')):
        errors=[]
        try:
            d=json.loads(p.read_text(encoding='utf-8-sig')); ident=d['id']
            if ident in seen: errors.append('duplicate ID')
            seen.add(ident)
            if isinstance(d.get('data'),str) and d['data'] and not d.get('data_optional'):
                errors+=[f'data missing: {p}' for p in missing_data(root,d['data'])]
            for field in ('script','core','icon'):
                value=d.get(field)
                if isinstance(value,str) and value:
                    q=root/value.replace('\\','/')
                    if not q.is_file(): errors.append(f'{field} missing: {value}')
            for value in d.get('helpers',[]):
                if not any((base/value.replace('\\','/')).exists() for base in (tools,root)): errors.append(f'helper missing: {value}')
        except (ValueError,KeyError,TypeError,OSError) as exc:
            ident=p.stem; errors.append(str(exc))
        entries.append({'id':ident,'issues':errors})
    syntax=[]; count=0
    for p in sorted(tools.rglob('*')):
        if p.suffix not in ('.py','.pyw') or not p.is_file(): continue
        count+=1
        try: ast.parse(p.read_bytes(),filename=str(p.relative_to(root)))
        except (SyntaxError,ValueError,OSError) as exc: syntax.append({'file':str(p.relative_to(root)),'error':str(exc)})
    try:
        from tool_upgrade_tracker import scan as scan_upgrade_tracker
    except ImportError:
        from tools.tool_upgrade_tracker import scan as scan_upgrade_tracker
    upgrade_tracking = scan_upgrade_tracker(root)
    return {'registry_entries':len(entries),'source_files':count,'build_readiness':build_readiness(),
            'entries':entries,'syntax_errors':syntax,
            'upgrade_tracking':upgrade_tracking,'native_runtime_verified':False}

def check_game_compatibility(root, run_tests_on_change=True, **paths):
    """Explicit, read-only game/version check used by Studio Health and Auto Tester."""
    try:
        from bo7_native.version_compatibility import check_versions
    except ImportError:
        from tools.bo7_native.version_compatibility import check_versions
    return check_versions(root, run_tests_on_change=run_tests_on_change, **paths)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--output', type=Path)
    parser.add_argument('--build-check', action='store_true', help='Check EXE readiness only. Exit 75 on hold.')
    args = parser.parse_args()
    report = build_readiness() if args.build_check else inspect(args.root)
    result = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(result, encoding='utf-8')
    else:
        print(result)
    if args.build_check:
        return 0 if report['ok'] else 75
    return int(bool(report['syntax_errors'] or any(e['issues'] for e in report['entries'])))
if __name__=='__main__': raise SystemExit(main())
