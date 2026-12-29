# Releasing play-kit-2d

Releases are uploaded to PyPI by hand with Twine.

1. Set the version in `pyproject.toml`, `src/play_kit/__init__.py`, and
   `tests/test_public_api.py`.
2. Set the release date in `CHANGELOG.md` and in `tests/test_docs.py`.
3. Commit, push, and wait for every CI job to pass on that commit.
4. From a clean checkout of that commit, empty `dist/`, then run
   `python -m build` and `python -m twine check --strict dist/*`.
   `dist/` must hold exactly one wheel and one sdist.
5. Upload those files with Twine.
6. In a clean environment, `pip install play-kit-2d` and `import play_kit`.
7. Tag the commit, for example `v0.1.0`, and push the tag.

PyPI never accepts the same file name twice, even after a deletion. A mistake found
after the upload needs a new version.
