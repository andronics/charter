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

The charter-v1 suite reads the claimant's source and its `setup` entries. These messages fail a test:

### "PACKAGE: no Python source under ..."

The package directory has no `.py` file outside its own suite subpackages. Check that the project's name
matches its package.

### "....py: unreadable source: ..." or "....py: not valid Python: ..."

A file in the package, or a directory on the way to it, can't be read or doesn't parse with this Python. The
message ends with the reason. Fix or remove the file: the suite checks every `.py` under the package, imported
or not, through directory symlinks.

### "'...': a setup function is named package.module:qualified.name"

A `setup` entry lacks the `:` or either side of it. Write it as `settings:Settings.resolve`.

### "'...': \_\_main\_\_ is read, never imported, so it has no setup function"

Move the function out of `__main__.py` into a module and list it there.

### "'...': cannot import ...: ..."

The module the entry names raised, exited or skipped on import. The message ends with its error.

### "'...': ... has no attribute '...'" or "'...': looking up '...' on ... raised ..."

The entry names something that isn't there, or a `__getattr__` raised while looking for it. Check the
spelling against the code.

### "'...': not a function but ..." or "'...': a lambda has no body to exempt; use def"

A setup function is a `def`: a function, method, classmethod, staticmethod or property getter. Not a class,
an instance or a lambda.

### "'...': the def at ...:N is hidden by a decorator without functools.wraps"

A decorator replaced the function with its own wrapper, so the suite can't tell which body to exempt. Add
`@functools.wraps(function)` to the wrapper.

### "'...': wrapper loop when unwrapping ..." or "'...': more than 100 wrappers"

The function's `__wrapped__` chain loops or doesn't end. Fix the decorator that sets it.

### "'...': defined outside the package's source, in ..."

The entry names a function from another package, such as one re-exported from the standard library. Only
the module's own functions can be setup functions.

### "'...': no def NAME at ...:N"

The source changed after the module was imported, so the function's line no longer matches. Run again.
