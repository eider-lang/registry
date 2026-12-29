#!/usr/bin/env python3
"""The Eider package registry: make, check and publish its records (README.md).

  python3 registry.py add <source URL> <version>   write the record of a released version
  python3 registry.py yank <source URL> <version> <reason>   withdraw a version (`--undo` for the reason: take it back)
  python3 registry.py check [<git ref>]            check every file; with a ref, also that only new lines and
                                                   withdrawals were made since, and that each new line is true
  python3 registry.py build <directory>            write the index that eider-pkg reads: <directory>/v1/index.jsonl

add and check need git and `eider` (the package is resolved and compiled; no program of it is run).
"""
import concurrent.futures, datetime, hashlib, json, os, re, subprocess, sys, tempfile, tomllib

ROOT = os.path.dirname(os.path.abspath(__file__))
KEYS = ["v", "name", "source", "version", "commit", "hash", "manifest", "eider", "description", "deps", "uses", "yanked", "published"]
SOURCE = re.compile(r"https://([a-z0-9.-]+\.[a-z]+)((?:/[A-Za-z0-9_][A-Za-z0-9._-]*){2,})\.git")
VERSION = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)")
TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")


class Bad(Exception):
    pass


def run(*argv, cwd=None, env=None, raw=False):
    p = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, stdin=subprocess.DEVNULL)
    if p.returncode:
        raise Bad(f"{' '.join(argv[:4])}: " + (p.stderr or p.stdout).decode("utf-8", "replace").strip()[-2000:])
    return p.stdout if raw else p.stdout.decode()


def key(v):
    return tuple(int(x) for x in v.split("."))


def file_of(source):
    """packages/github.com/owner/repository.jsonl; GitHub's names are the same in any case."""
    m = SOURCE.fullmatch(source)
    if not m:
        raise Bad(f"{source!r}: a source is https://<host>/<owner>/<repository>.git")
    path = m[2].lower() if m[1] == "github.com" else m[2]
    return f"packages/{m[1]}{path}.jsonl"


def line_of(r):
    return json.dumps({k: r[k] for k in KEYS}, ensure_ascii=False, separators=(",", ":"))


def read(text, name):
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        try:
            r = json.loads(line)
            if line_of(r) != line or r["v"] != 1:
                raise Bad("not in the form that `registry.py add` writes")
            if file_of(r["source"]) != name:
                raise Bad(f"{r['source']} belongs in {file_of(r['source'])}")
            if not VERSION.fullmatch(r["version"]) or not TIME.fullmatch(r["published"]):
                raise Bad("malformed version or time")
            y = r["yanked"]
            if y is not None and not (set(y) == {"at", "reason"} and TIME.fullmatch(y["at"]) and y["reason"].strip()):
                raise Bad("malformed `yanked`")
            if any(ord(c) < 32 or 127 <= ord(c) < 160 or 0x202A <= ord(c) <= 0x202E or 0x2066 <= ord(c) <= 0x2069 for c in r["description"] + (y or {"reason": ""})["reason"]):
                raise Bad("control characters in the description or reason")
        except (KeyError, TypeError, AttributeError, ValueError) as e:
            raise Bad(f"{name}:{n}: malformed record ({e})")
        except Bad as e:
            raise Bad(f"{name}:{n}: {e}")
        out.append(r)
    if not out:
        raise Bad(f"{name}: empty")
    vs = [key(r["version"]) for r in out]
    if len(set(vs)) != len(vs):
        raise Bad(f"{name}: a version is there twice")
    return out


def record(source, version):
    """What is true of `version` of `source`, from its repository and the compiler. `published` and `yanked` are the caller's."""
    file_of(source)
    if not VERSION.fullmatch(version):
        raise Bad(f"{version!r}: a version is MAJOR.MINOR.PATCH")
    with tempfile.TemporaryDirectory() as t:
        repo = f"{t}/repo"
        for tag in (f"v{version}", version):
            try:
                run("git", "-c", "advice.detachedHead=false", "clone", "-q", "--bare", "--depth", "1", "--branch", tag, "--", source, repo)
                break
            except Bad as e:
                err = e
        else:
            raise Bad(f"{source} has no tag v{version}: {err}")
        commit = run("git", "-C", repo, "rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}").strip()
        seen = {}
        for e in run("git", "-C", repo, "ls-tree", "-r", "-z", commit, raw=True).split(b"\0")[:-1]:
            meta, path = e.split(b"\t", 1)
            if not meta.startswith((b"100644 ", b"100755 ")):
                raise Bad(f"{path!r} is a link or a submodule; the content hash covers files only")
            try:
                p = path.decode("utf-8")
            except UnicodeDecodeError:
                raise Bad(f"{path!r} is not UTF-8")
            if seen.setdefault(p.casefold(), p) != p:
                raise Bad(f"{p!r} and {seen[p.casefold()]!r} differ only in case")
        toml = run("git", "-C", repo, "show", f"{commit}:eider.toml", raw=True)
        try:
            m = tomllib.loads(toml.decode())
        except ValueError as e:
            raise Bad(f"eider.toml: {e}")
        p = m.get("package", {})
        if p.get("version") != version:
            raise Bad(f"eider.toml says version {p.get('version')!r}, the tag says {version!r}")
        need, name, about = p.get("eider"), p.get("name", ""), p.get("description")
        if not need:
            raise Bad('eider.toml has no `eider = "..."`: say which Eider versions the package is for')
        if not about or len(about) > 400:
            raise Bad("eider.toml needs a `description` of at most 400 characters: it is what a search shows")
        if not re.fullmatch(r"[a-z][a-z0-9_]*", name):
            raise Bad(f"malformed package name {name!r}")
        deps = [{"name": n, "source": d["git"], "version": d["version"]} for n, d in m.get("deps", {}).items() if "git" in d and "version" in d]
        if any("rev" in d for d in m.get("deps", {}).values()):
            raise Bad("a published package depends on released versions, not on a `rev`")
        # a project that uses the package, in a store of its own: eider-pkg fetches it and all it needs, the compiler
        # reports what each uses, and the program that imports it is checked
        use = f"{t}/use"
        os.mkdir(use)
        with open(f"{use}/eider.toml", "w") as f:
            f.write(f'[package]\nname = "registry_check"\nversion = "0.0.0"\nmain = "main.ei"\neider = "{need}"\n')
        with open(f"{use}/main.ei", "w") as f:
            f.write(f"import {name}\n\nfn main() {{}}\n")
        # the toolchain is the one the project asks for, and nothing local stands in for a package
        env = {k: v for k, v in os.environ.items() if k not in ("EIDER_TOOLCHAIN", "EIDER_ROOT", "EIDERC", "EIDER_PKG_OVERRIDE")}
        env["EIDER_INDEX"] = "off"
        run("eider", "add", name, "--git", source, "--version", version, cwd=use, env=env)
        run("eider", "check", "main.ei", cwd=use, env=env)
        with open(f"{use}/eider.lock", "rb") as f:
            lock = next(x for x in tomllib.load(f)["package"] if x["name"] == name)
        with open(f"{use}/eider.toml", "rb") as f:
            uses = tomllib.load(f)["deps"][name].get("uses", [])
        if lock["source"] != f"git+{source}#{commit}":
            raise Bad(f"eider-pkg resolved {lock['source']}, the tag is {commit}")
    return {"v": 1, "name": name, "source": source, "version": version, "commit": commit, "hash": lock["hash"],
            "manifest": "sha256-" + hashlib.sha256(toml).hexdigest(), "eider": need, "description": about, "deps": deps, "uses": uses}


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load(name):
    with open(f"{ROOT}/{name}", encoding="utf-8", newline="") as f:
        return read(f.read(), name)


def save(name, rs):
    os.makedirs(os.path.dirname(f"{ROOT}/{name}"), exist_ok=True)
    with open(f"{ROOT}/{name}", "w", encoding="utf-8", newline="") as f:
        f.writelines(line_of(r) + "\n" for r in sorted(rs, key=lambda r: key(r["version"])))


def files():
    out = []
    for d, _, fs in os.walk(f"{ROOT}/packages"):
        out += [os.path.relpath(f"{d}/{f}", ROOT).replace(os.sep, "/") for f in fs]
    return sorted(out)


def add(source, version):
    name = file_of(source)
    rs = load(name) if os.path.exists(f"{ROOT}/{name}") else []
    if any(r["version"] == version for r in rs):
        raise Bad(f"{version} is in {name} already; a published version never changes, release a new one")
    r = dict(record(source, version), yanked=None, published=now())
    save(name, rs + [r])
    print(f"{name}: {r['name']} {version}, uses {', '.join(r['uses']) or 'nothing'}")


def yank(source, version, reason):
    name = file_of(source)
    rs = load(name)
    for r in rs:
        if r["version"] == version:
            r["yanked"] = None if reason == "--undo" else {"at": now(), "reason": reason}
            save(name, rs)
            return
    raise Bad(f"{name} has no version {version}")


def false_in(r):
    """What a record says that is not so ("" when all of it is true)."""
    try:
        true = record(r["source"], r["version"])
    except Bad as e:
        return str(e)
    return "; ".join(f"{k} is {true[k]!r}, not {r[k]!r}" for k in true if true[k] != r[k])


def check(ref):
    now_, bad, new = {}, [], []
    for f in files():
        try:
            now_[f] = load(f)
        except Bad as e:
            bad.append(str(e))
    if ref and not bad:
        base = run("git", "-C", ROOT, "merge-base", ref, "HEAD").strip()
        for f in run("git", "-C", ROOT, "ls-tree", "-r", "--name-only", base, "packages/").split():
            mine = {r["version"]: r for r in now_.get(f, [])}
            for r in read(run("git", "-C", ROOT, "show", f"{base}:{f}"), f):
                m = mine.pop(r["version"], None)
                if m is None or dict(m, yanked=None) != dict(r, yanked=None):
                    bad.append(f"{f}: the record of {r['version']} was changed or removed; only `yanked` may change")
                elif m["yanked"] != r["yanked"]:
                    print(f"{f}: {r['version']}: yanked is now {m['yanked']}")
            new += mine.values()
            now_.pop(f, None)
        new += [r for rs in now_.values() for r in rs]
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            for r, wrong in zip(new, pool.map(false_in, new)):
                if wrong:
                    bad.append(f"{r['source']} {r['version']}: {wrong}")
                else:
                    print(f"ok: {r['name']} {r['version']} of {r['source']}, uses {', '.join(r['uses']) or 'nothing'}")
    names = {}
    for f in files():
        try:
            rs = load(f)
        except Bad:
            continue
        for r in rs:
            names.setdefault(r["name"], set()).add(f)
    for n, fs in names.items():
        if len(fs) > 1:
            print(f"note: {len(fs)} packages are named {n}: {', '.join(sorted(fs))}")
    if bad:
        raise Bad("\n".join(bad))
    print(f"{len(files())} packages, {len(new)} new versions: ok" if ref else f"{len(files())} packages: ok")


def build(out):
    os.makedirs(f"{out}/v1", exist_ok=True)
    with open(f"{out}/v1/index.jsonl", "w", encoding="utf-8", newline="") as f:
        for name in files():
            f.writelines(line_of(r) + "\n" for r in load(name))


def main(a):
    if a[:1] == ["add"] and len(a) == 3:
        add(a[1], a[2])
    elif a[:1] == ["yank"] and len(a) == 4:
        yank(*a[1:])
    elif a[:1] == ["check"] and len(a) <= 2:
        check(a[1] if len(a) == 2 else None)
    elif a[:1] == ["build"] and len(a) == 2:
        build(a[1])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Bad as e:
        sys.exit(f"registry: {e}")
