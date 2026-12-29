# Releasing play-kit-2d

`.github/workflows/publish.yml` uploads version 0.1.0 to PyPI with Trusted
Publishing. It is started by hand, runs only on the `v0.1.0` tag, and uploads
nothing until the `pypi` environment is approved. No PyPI token is stored anywhere.

## One-time setup

Do both steps before the first run. If the `pypi` environment does not exist when
the workflow runs, GitHub creates it **without any protection**, and the upload
would not wait for approval.

### 1. GitHub environment

Settings > Environments > New environment, named exactly `pypi`:

| Setting | Value |
|---|---|
| Required reviewers | On, with the maintainer who approves releases |
| Prevent self-review | Off if one person both starts and approves the release; on otherwise |
| Allow administrators to bypass configured protection rules | Off |
| Deployment branches and tags | "Selected branches and tags", with one **tag** rule: `v0.1.0`. No branch rules |
| Environment secrets and variables | None |

The tag rule matters most. The checks inside the workflow can be edited on a
branch; this rule cannot, and PyPI itself does not check which ref was used.

Also recommended: a tag ruleset (Settings > Rules > Rulesets) for `v*` that blocks
updates and deletions, so a release tag cannot be moved.

### 2. PyPI pending publisher

Signed in to PyPI, open <https://pypi.org/manage/account/publishing/> and add a
pending publisher for GitHub:

| Field | Value |
|---|---|
| PyPI project name | `play-kit-2d` |
| Owner | `deekshith-poojary98` |
| Repository name | `play-kit` |
| Workflow name | `publish.yml` |
| Environment name | `pypi` |

It creates the project on the first upload and then becomes its normal publisher.
It does not reserve the name before that.

## Release steps

1. Set the release date in `CHANGELOG.md` and in `tests/test_docs.py`.
2. Commit, push, and wait for every CI job to pass on that commit.
3. Tag that commit `v0.1.0` and push the tag.
4. Start the workflow: `gh workflow run publish.yml --ref v0.1.0`
5. When the build job is done, download its `pypi-distributions` artifact and check
   the files. The run summary shows the commit and the SHA256 hashes.
6. Approve the `pypi` deployment. The same files are uploaded, not rebuilt.
7. In a clean environment, `pip install play-kit-2d` and `import play_kit`.

PyPI never accepts the same file name twice, even after a deletion. A mistake found
after the upload needs a new version.

## Later versions

The tag and version are written out in `publish.yml` on purpose. For the next
release, update them there and in the environment's tag rule.
