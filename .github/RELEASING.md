# Publishing A2A Lite

The 1.3.0 release targets PyPI and npm. Package versions are independent of the A2A wire version, which remains `1.0`. [1.3.0 release evidence](../tests/evidence/2026-11-20-1.3.0/README.md)

## Validate a release candidate

1. Run unit CI and the full interoperability workflow on the exact main commit intended for release. Pull requests use a smaller set of interoperability checks. [CI](workflows/ci.yml) · [Interop](workflows/compatibility.yml)
2. Dispatch the selected publication workflows on that commit or its branch with `dry_run=true`. This is the default for manual publication jobs. Python builds a wheel and sdist. npm builds and packages the library.
3. Confirm the version is available for publication in each target registry. Verify the run's head SHA before moving tags or publishing from a branch.

## Publish

The active workflows publish on their package-specific tag, a shared `v<version>` tag, or an explicit manual dispatch with `dry_run=false`. Each tag must match the version in the package manifest. Use `python/v<version>` and `npm/v<version>` for a Python/npm release. GitHub Release notes can be attached to an existing package tag without triggering another upload.

Choose one publishing trigger per registry. After the job succeeds, verify a fresh registry installation, the published artifact hashes and provenance against the validated commit. If the new version takes time to appear in a registry, recheck the registry and the original job before retrying an upload.
