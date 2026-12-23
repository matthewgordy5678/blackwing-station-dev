"""Looks for mistakes that only show when somebody presses the button: names that do not exist, methods a window does not have,
calls with the wrong number of arguments, and texts whose %s do not match. Reads the sources only; starts and writes nothing.

    py -3.12 tools/bw_code_check.py              all tools
    py -3.12 tools/bw_code_check.py perk_maker.pyw map_port/gate.py

Exit code 0 = nothing found, 1 = at least one finding. (12-22: it found the step of the perk wizard that stopped with an error.)
"""
import ast
import builtins
import glob
import os
import re
import symtable
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FOLDERS = ('*.py', '*.pyw', 'map_port/*.py', 'startroom/*.py', 'own_map/*.py', 'tester/*.py', 'bw_port/*.py')
KNOWN = set(dir(builtins)) | {'__file__', '__name__', '__doc__', '__spec__', '__path__', '__package__', '__loader__', '__annotations__', 'WindowsError'}
# not programs: one is a sketch of game script written in Python's shape, one needs a function that was never made (nothing uses it)
SKIP = {'bw_dynamic_collision.py', 'kilo_smz_gate.py'}
SPEC = re.compile(r'%(\([^)]*\))?[-#0 +]*(\*|\d+)?(?:\.(\*|\d+))?[hlL]?([a-zA-Z%])')


def sources(root=HERE):
    return [f.replace(os.sep, '/') for p in FOLDERS for f in sorted(glob.glob(os.path.join(root, p)))]


def top_names(tree):
    """{name: definition or None} a module has"""
    out = {}

    def visit(n):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out[n.name] = n
            return
        if isinstance(n, ast.Lambda):
            return
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            for a in n.names:
                out[(a.asname or a.name).split('.')[0]] = None
        elif isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            out.setdefault(n.id, None)
        elif isinstance(n, ast.ExceptHandler) and n.name:
            out[n.name] = None
        for c in ast.iter_child_nodes(n):
            visit(c)
    for n in tree.body:
        visit(n)
    for n in ast.walk(tree):
        if isinstance(n, ast.Global):
            for x in n.names:
                out.setdefault(x, None)
    return out


class Check:
    def __init__(self, root=HERE, files=None):
        self.root = root.replace(os.sep, '/').rstrip('/')
        self.found, self.trees, self.tops, self.star, self.mods, self.classes, self.count = [], {}, {}, set(), {}, {}, {}
        for f in sources(root):
            with open(f, encoding='utf-8-sig', errors='replace') as h:
                s = h.read()
            try:
                t = ast.parse(s, f)
            except SyntaxError as e:
                self.found.append((self.short(f), e.lineno or 0, 'cannot be read: %s' % e.msg))
                continue
            self.trees[f], self.tops[f] = (s, t), top_names(t)
            if any(isinstance(n, ast.ImportFrom) and n.names[0].name == '*' for n in ast.walk(t)):
                self.star.add(f)
            self.mods.setdefault(self.short(f).rsplit('.', 1)[0].replace('/', '.'), f)
            for n in t.body:
                if isinstance(n, ast.ClassDef):
                    self.classes.setdefault(n.name, []).append((f, n))
        want = {x.replace(os.sep, '/') for x in files or ()}
        for f in self.trees:
            sh = self.short(f)
            if sh in SKIP or want and sh not in want:
                continue
            if f not in self.star:
                self.names(f)
            self.walk(self.trees[f][1], f, {})
            self.windows(f)
            self.texts(f)
        self.found = sorted(set(self.found))

    def short(self, f):
        return f[len(self.root) + 1:]

    def say(self, f, line, text):
        self.found.append((self.short(f), line, text))

    # ---- names -------------------------------------------------------------------------------------------------------
    def names(self, f):
        s, t = self.trees[f]
        lines = {}
        for n in ast.walk(t):
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
                lines.setdefault(n.id, []).append(n.lineno)

        def go(tb):
            for y in tb.get_symbols() if tb.get_name() != 'top' else ():     # symtable takes any function named top for the module
                q = y.get_name()
                if tb.get_type() == 'function' and y.is_referenced() and y.is_global() and q not in self.tops[f] and q not in KNOWN:
                    at = [k for k in lines.get(q, []) if k >= tb.get_lineno()]
                    self.say(f, at[0] if at else tb.get_lineno(), 'the name %s does not exist (in %s)' % (q, tb.get_name()))
            for c in tb.get_children():
                go(c)
        go(symtable.symtable(s, f, 'exec'))

    # ---- our own modules, function by function -----------------------------------------------------------------------
    def bound(self, node, f):
        """{name: module of ours or None} set in this scope itself"""
        out, st, sh = {}, list(ast.iter_child_nodes(node)), self.short(f)

        def put(k, v):
            out[k] = v if out.get(k, v) == v else None        # two modules under one name: no opinion
        while st:
            n = st.pop()
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                out[n.name] = None
                continue
            if isinstance(n, ast.Lambda):
                continue
            if isinstance(n, ast.Import):
                for a in n.names:
                    put(a.asname or a.name, a.name if a.name in self.mods else None)
            elif isinstance(n, ast.ImportFrom):
                m = n.module or ''
                if n.level and '/' in sh:
                    m = sh.split('/')[0] + ('.' + m if m else '')
                for a in n.names:
                    put(a.asname or a.name, m + '.' + a.name if m + '.' + a.name in self.mods else None)
                    g = self.mods.get(m)
                    if g and g not in self.star and a.name != '*' and a.name not in self.tops[g] and m + '.' + a.name not in self.mods:
                        self.say(f, n.lineno, '%s has no %s' % (m, a.name))
            elif isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                out[n.id] = None
            st += list(ast.iter_child_nodes(n))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            a = node.args
            for x in a.args + a.kwonlyargs + a.posonlyargs + [q for q in (a.vararg, a.kwarg) if q]:
                out[x.arg] = None
        return out

    def given(self, f):
        """{name: how often something is put under this name in the file}"""
        if f not in self.count:
            d = self.count[f] = {}
            for q in ast.walk(self.trees[f][1]):
                k = q.id if isinstance(q, ast.Name) and isinstance(q.ctx, ast.Store) else q.arg if isinstance(q, ast.arg) else                     q.name if isinstance(q, (ast.FunctionDef, ast.ClassDef)) else None
                if k:
                    d[k] = d.get(k, 0) + 1
        return self.count[f]

    def walk(self, node, f, env):
        env = dict(env, **self.bound(node, f))
        asked = {n.args[1].value for n in ast.walk(node) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ('hasattr', 'getattr')
                 and len(n.args) > 1 and isinstance(n.args[1], ast.Constant)}

        def rec(n):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self.walk(n, f, env)
                return
            if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and env.get(n.value.id) and isinstance(n.ctx, ast.Load):
                m = env[n.value.id]
                g = self.mods[m]
                if g not in self.star and n.attr not in self.tops[g] and not n.attr.startswith('__') and n.attr not in asked and m + '.' + n.attr not in self.mods:
                    self.say(f, n.lineno, '%s has no %s' % (m, n.attr))
            if isinstance(n, ast.Call):
                d = name = None
                if isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) and env.get(n.func.value.id):
                    name = env[n.func.value.id] + '.' + n.func.attr
                    d = self.tops[self.mods[env[n.func.value.id]]].get(n.func.attr)
                elif isinstance(n.func, ast.Name) and n.func.id in env and env[n.func.id] is None:
                    name, d = n.func.id, self.tops[f].get(n.func.id)
                    if self.given(f).get(name) != 1:
                        d = None                                             # the name is used for something else too
                if isinstance(d, ast.FunctionDef):
                    self.call(f, n, d, name)
            for c in ast.iter_child_nodes(n):
                rec(c)
        for c in ast.iter_child_nodes(node):
            rec(c)

    def call(self, f, n, d, name, method=False):
        a, dec = d.args, [ast.unparse(x) for x in d.decorator_list]
        if any(isinstance(x, ast.Starred) for x in n.args) or any(k.arg is None for k in n.keywords) or dec and dec not in (['staticmethod'], ['classmethod']):
            return
        pos = [x.arg for x in a.posonlyargs + a.args][1 if method and dec != ['staticmethod'] else 0:]
        ko, kw = [x.arg for x in a.kwonlyargs], {k.arg for k in n.keywords}
        need = pos[:len(pos) - len(a.defaults)] if a.defaults else pos
        if len(n.args) > len(pos) and not a.vararg:
            self.say(f, n.lineno, '%s gets %d values and takes %d' % (name, len(n.args), len(pos)))
        elif not a.kwarg and [k for k in kw if k not in pos and k not in ko]:
            self.say(f, n.lineno, '%s does not know %s=' % (name, [k for k in sorted(kw) if k not in pos and k not in ko][0]))
        else:
            gone = [p for i, p in enumerate(need) if i >= len(n.args) and p not in kw] + [x for x, v in zip(ko, a.kw_defaults) if v is None and x not in kw]
            if gone:
                self.say(f, n.lineno, '%s is called without %s' % (name, gone[0]))

    # ---- self.xxx ----------------------------------------------------------------------------------------------------
    def family(self, f, c):
        """([(file, class)], names of outside parents) or None when a parent is not known here"""
        import http.server
        import socketserver
        import threading
        import tkinter as tk
        from tkinter import ttk
        import unittest
        out, names, todo, seen = [], set(), [(f, c)], set()
        while todo:
            g, k = todo.pop()
            if (g, k.name) in seen:
                continue
            seen.add((g, k.name))
            out.append((g, k))
            for b in k.bases:
                x = ast.unparse(b)
                last = x.split('.')[-1]
                own = [q for q in self.classes.get(last, []) if q[0] == g] or self.classes.get(last, [])
                lib = next((getattr(m, last) for m in ((ttk, tk) if x.startswith('ttk') else (tk, ttk, threading, unittest, http.server, socketserver, builtins)) if hasattr(m, last)), None)
                if len(own) == 1 and not x.startswith(('tk.', 'ttk.')):
                    todo.append(own[0])
                elif lib is not None:
                    names |= set(dir(lib)) | {'tk', '_w', 'children', 'master', 'args', 'server', 'client_address', 'path', 'headers', 'command', 'request',
                                                 'rfile', 'wfile', 'connection', 'server_address', 'socket'}
                else:
                    return None
        return out, names

    def windows(self, f):
        t = self.trees[f][1]
        parents = {ast.unparse(b).split('.')[-1] for q in self.trees.values() for c in ast.walk(q[1]) if isinstance(c, ast.ClassDef) for b in c.bases} if not hasattr(self, '_parents') else self._parents
        self._parents = parents
        outside = {n.attr for n in ast.walk(t) if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store)}
        for c in [n for n in ast.walk(t) if isinstance(n, ast.ClassDef)]:
            if c.name in parents:
                continue                                                     # looked at together with the class that uses it
            r = self.family(f, c)
            if r is None:
                continue
            fam, names = r
            names, meth, wild = names | outside | set(dir(object)) | {'__dict__'}, {}, False
            for g, k in fam:
                for n in ast.walk(k):
                    if isinstance(n, ast.Attribute) and isinstance(n.ctx, (ast.Store, ast.Del)):
                        names.add(n.attr)
                    elif isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                        names.add(n.id)
                    elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                        names.add(n.name)
                        wild |= n.name in ('__getattr__', '__getattribute__')
                    elif isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == 'setattr' and not (len(n.args) > 1 and isinstance(n.args[1], ast.Constant)):
                        wild = True
                for n in k.body:
                    if isinstance(n, ast.FunctionDef):
                        meth.setdefault(n.name, n)
            if wild:
                continue
            for g, k in fam:
                inner = {id(q) for x in ast.walk(k) if isinstance(x, ast.ClassDef) and x is not k for q in ast.walk(x)}
                for n in ast.walk(k):
                    if id(n) in inner:
                        continue
                    if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == 'self' and isinstance(n.ctx, ast.Load) and n.attr not in names:
                        self.say(g, n.lineno, '%s has no %s' % (c.name, n.attr))
                    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) and n.func.value.id == 'self' \
                            and n.func.attr in meth and n.func.attr not in outside:
                        self.call(g, n, meth[n.func.attr], c.name + '.' + n.func.attr, True)

    # ---- '...%s...' % (...) ------------------------------------------------------------------------------------------
    def texts(self, f):
        for n in ast.walk(self.trees[f][1]):
            if not (isinstance(n, ast.BinOp) and isinstance(n.op, ast.Mod) and isinstance(n.left, ast.Constant) and isinstance(n.left.value, str)):
                continue
            m = [x for x in SPEC.finditer(n.left.value) if x.group(4) != '%']
            if any(x.group(1) for x in m):
                continue
            need = sum(1 + (x.group(2) == '*') + (x.group(3) == '*') for x in m)
            if '%' in SPEC.sub('', n.left.value) or any(x.group(4) not in 'diouxXeEfFgGcrsa' for x in m):
                self.say(f, n.lineno, 'a %% in the text is not written as %%%%: %r' % n.left.value[:60])
            elif isinstance(n.right, ast.Tuple) and not any(isinstance(e, ast.Starred) for e in n.right.elts) and len(n.right.elts) != need:
                self.say(f, n.lineno, 'the text has %d places and gets %d values: %r' % (need, len(n.right.elts), n.left.value[:60]))


def main(argv=None):
    c = Check(files=(sys.argv[1:] if argv is None else argv))
    for f, line, text in c.found:
        print('%s:%d  %s' % (f, line, text))
    print('%d files read, %d finding%s' % (len(c.trees), len(c.found), '' if len(c.found) == 1 else 's'))
    return 1 if c.found else 0


if __name__ == '__main__':
    sys.exit(main())
