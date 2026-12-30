"""Chaque texte du programme doit avoir sa traduction. / Every text must be translated."""
import ast
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
used = {}
for path in glob.glob(ROOT + "/src/*.py"):
    for n in ast.walk(ast.parse(open(path, encoding="utf-8").read())):
        if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "T" and isinstance(n.args[0], ast.Constant):
            used[n.args[0].value] = len(n.args) - 1
used.update({u: 0 for u in ("octets", "Ko", "Mo", "Go", "To")})      # T(units[0])
bad = 0
for path in glob.glob(ROOT + "/src/lang/*.json"):
    texts = json.load(open(path, encoding="utf-8"))
    problems = [f"missing: {k!r}" for k in used if not texts.get(k)]
    problems += [f"unused: {k!r}" for k in texts if k not in used and not k.startswith("_")]
    fields = lambda s: sorted(set(re.findall(r"\{\d+\}", s)))
    problems += [f"placeholders differ: {k!r}" for k in used if k in texts and fields(k) != fields(texts[k])]
    problems += [f"wrong number of values: {k!r}" for k, n in used.items() if len(fields(k)) != n]
    print(os.path.basename(path), len(texts), "texts", *problems, sep="\n  " if problems else " ")
    bad += len(problems)
sys.exit(bool(bad))
