# Eider package registry

The index of [Eider](https://github.com/eider-lang/eider-lang) packages. Eider is a fast memory safe language based on
LLVM; it is alpha, and so is this registry.

```sh
eider search postgres     # find a package
eider add postgres        # use its newest version that your Eider can build
```

They need Eider 0.11.4 or newer. The same list is at <https://eider-lang.github.io/registry/>.

A package stays in its own Git repository. The registry records which versions exist, what each needs, which
[capabilities](https://github.com/eider-lang/eider-lang/blob/main/docs/site/guide/capabilities.md) it uses and the hash
of its content. `eider add` writes the repository's address into your `eider.toml`, so a build depends on that
address and never on a name in this registry.

**What it protects against.** When a project first uses a version, `eider` compares its content with the hash recorded here. If the
version's tag was moved after it was published, the command stops. From then on your own `eider.lock` holds the hash.
A record does not say that a package is good code: look at it, at what it uses, and at `eider audit` and `eider vet`.

## Publish a version

1. Release it: `eider.toml` has a `name`, a `description` (at most 400 characters), the `version` and the `eider`
   versions it is for, and that commit has the tag `v<version>`. The repository is public, and the version
   holds no symbolic links or submodules. Its Git dependencies name released versions, not a `rev`.
2. Fork this repository, and with `git`, Python 3.11 or newer and `eider` installed, write its record:

   ```sh
   python3 registry.py add https://github.com/<owner>/<repository>.git <version>
   ```

3. Open a pull request with the changed file. A check makes the record again from your repository, builds a
   program that uses the package, and compares. After the merge the version is in the index within minutes.

A published version never changes. To correct one, release a new version. To withdraw one, so that `eider add` no longer
picks it and projects that use it for the first time see a warning:

```sh
python3 registry.py yank https://github.com/<owner>/<repository>.git <version> "<reason>"
```

## How it is built

`packages/<host>/<owner>/<repository>.jsonl` has a line per version, oldest first. A line is written once; only `yanked`
changes afterwards, which the check enforces. On `main` the files are joined into one,
<https://eider-lang.github.io/registry/v1/index.jsonl>, which `eider-pkg` always reads whole: the server never learns
which package you wanted. To use another index, set `EIDER_INDEX` to its URL or file, or to `off`.

The format and the plans (publishing from CI, a public log of the hashes, a mirror) are in Eider's
[design note](https://github.com/eider-lang/eider-lang/blob/main/docs/design/registry.md).

License: [Apache 2.0](LICENSE).
