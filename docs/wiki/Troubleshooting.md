# Troubleshooting

## Diagnostics

<!-- guidance: how a user sees what the library is doing: its logger names, and any debug switches. -->

## Common problems

These are the messages of the `CharterError`s the kit raises. The command that will print them isn't built
yet.

### "project root: no pyproject.toml in ... or above"

Run from inside the project.

### "...: cannot be read: ..."

`pyproject.toml` couldn't be opened. The message ends with the system's reason, such as permissions.

### "...: not valid TOML: ..."

`pyproject.toml` can't be parsed, or isn't UTF-8. The message ends with the parser's reason.

### "...: no [tool.charter] table"

The project claims nothing. Add the table: see [API Reference](API-Reference).

### "...: [tool.charter]: ..."

The table breaks the schema. Each problem starts with the JSON Pointer of the value, such as `/contracts/0`:
"is not of type ...", "'record' is required" (a `charter-vN` claim needs one), "has fewer than 1 items",
"has the same item twice", "is shorter than 1", "... does not match ..." or "is not allowed" (an unknown key).

### "record '...': not a path inside ..." or "record '...': not a usable path: ..."

`record` leads out of the project, perhaps through `..` or a symlink, names the root itself, or isn't a path
at all. Keep the scope record in the repository.

### "suite NAME: no installed distribution offers it"

Add the distribution that defines the contract to the dev dependencies and run `uv sync`.

### "suite NAME: offered by more than one distribution: ..."

Uninstall all but one of those named.

### "suite NAME: entry point '...' does not name a package" or "'...' is not a package in one directory"

The definer's `charter.suites` value must be a dotted package name, without `:attribute`, and not a module or
a namespace package split over directories. Report it to the definer.

### "suite NAME: no package '...'"

The entry point names a package that isn't there. Run `uv sync`; if it persists, report it to the definer.

### "suite NAME: importing the parent of ...: ..."

The package that holds the suite raised, exited or skipped on import. The message ends with its error; for a project that
publishes its own suite, that is its own package.

### "...: no [project] name"

Add `name` under `[project]` in `pyproject.toml`.

### "subject: '...' is a standard library name"

The project is named after a standard library module, which would answer in its place. Rename the project and
its package.

### "subject: no installed package '...'" or "subject: no installed distribution '...'"

Run `uv sync`. The package's import name must be the project's name, lower-cased, with `-`, `_` and `.` as
`_`: `foo-bar` is imported as `foo_bar`. It must be a regular package, with an `__init__.py`: a bare
directory or a single module doesn't count.

### "schema: unsupported keyword ..." (or "dialect", "type", "pattern")

The kit's own schema uses something its interpreter doesn't implement. This is a bug in the kit: report it.
