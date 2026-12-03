# Frequently Asked Questions

## Does my module depend on charter at run time?

No. The kit is a development dependency. Clause 8 fails a module that imports `charter` or any suite
outside `if TYPE_CHECKING:`, or requires `charter` outside an extra. A module meets the charter by its shape.
See [Quick Start](Quick-Start#install).

## Does a pass mean my module meets the charter?

It means every check passed. Much is left to a reviewer, such as whether the scope record gives one reason
to change, whether a message holds a secret or whether a breaking change was released as a major.
[API Reference](API-Reference#what-charter-v1-checks) lists what each check doesn't see.

## Can I skip, deselect or waive a check?

No. The command takes no selection flag, ignores `PYTEST_ADDOPTS` and your pytest configuration, and fails a
skip or xfail. No module is excused a check. What the charter does exempt is the same for everyone: for
example, clauses 4 and 5 don't bind the body of a function listed in `setup`.

## Why does my pytest configuration have no effect?

So that your coverage floor, warning filters and plugins can't decide the verdict. See
[The command](API-Reference#the-command).

## Why does version 0.0.0 pass and 0.1.0 fail?

A released module starts at 1.0.0, so that a consumer can tell a breaking change from a feature by the
number. Exactly `0.0.0` passes as unreleased, so a new module's CI can pass before its first release.

## Is the kit's version the charter's version?

No. `charter-v1` names the charter's major version; `python -m charter --version` is the kit's. See the
[version policy](API-Reference#stability).

## Do I have to use a project template?

No. Membership is the manifest, the scope record and a pass. The kit needs a `pyproject.toml` with
`[tool.charter]`, and for `charter-v1` an installed package named after `[project] name`.

## Can a project that isn't a module use the kit?

Yes, to claim a role contract alone. It needs no `record`, and needn't be an installable package unless the
suite asks for it. This project publishes no role contract: its suite comes from whoever defines it. See
[Role fixtures](API-Reference#role-fixtures-testscharter_fixturespy).

## Can a module in another language claim the charter?

The manifest and the obligations aren't tied to Python, but only the Python kit exists, and the obligations
were tested only in Python.

## A bot opened a PR to update charter. Should I merge it?

Not without checking where the new version comes from. See [Security](Security#dependency-update-bots).
