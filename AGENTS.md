# blood-dav

## Keep the README simple

- Open the [README](README.md) with a short introduction, a warning and a contents line. Follow with Features, Benchmark, Why blood-dav? and Try it, in that order.
- Maintain one feature list and one compact benchmark table. Update existing entries and remove repetition.
- Link to [server comparisons](docs/comparison.md), [benchmark details](benchmarks/hosted/README.md) and setup guides. Keep the quick start to one working example.
- Check links and run the example against the named release. Label features that require a source build.

## Make and verify changes

- Follow [CONTRIBUTING.md](CONTRIBUTING.md) and use the Blood version pinned in [package.blood](package.blood). Keep test tools out of the server binary.
- Use loopback, disposable files and temporary accounts. Follow [SECURITY.md](SECURITY.md) and exercise both disk and memory when a change affects both.
- Run `make check`. For native changes, run `make check-release` afterward. The targets share a build path.
