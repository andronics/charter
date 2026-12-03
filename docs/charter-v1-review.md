# Reviewing a module against charter-v1

What `charter-v1`'s suite leaves to a reviewer: the "Left to review" column of
[0001](design/0001-module-charter.md), and the known gaps a unit test pins as passing. A passing suite
says nothing about these. Cite a line by its id; an id is `R<clause>.<n>`.

## 1. Scope record and manifest

- [ ] **R1.1** The scope record gives the module one reason to change.
- [ ] **R1.2** The record says what the module owns, what it doesn't and what its setup functions are.

## 2. Small public surface

- [ ] **R2.1** Behaviour the module's own tests don't cover hasn't changed unnoticed.
- [ ] **R2.2** A `Protocol` appears only where a caller supplies or swaps something.
- [ ] **R2.3** Gap: methods an exported class inherits aren't in the surface snapshot.
- [ ] **R2.4** Gap: nor is what an exported function or class defined outside the package takes.
- [ ] **R2.5** Gap: nor is an exported value or its type parameters (`type X = ...` is only a
  `TypeAliasType`).
- [ ] **R2.6** Gap: nor is a class nested in an exported class.
- [ ] **R2.7** Gap: nor is a signature a decorator without `functools.wraps` hides; the wrapper's is.
- [ ] **R2.8** Gap: an exported lambda is annotated nowhere.
- [ ] **R2.9** Gap: a method a class body assigns from an import or a call is fully typed.
- [ ] **R2.10** Gap: what a submodule listed in `__all__` holds is fully typed.
- [ ] **R2.11** Gap: the attributes of an exported class are annotated.
- [ ] **R2.12** Public submodules, and their names outside `__all__`, aren't offered by accident.

## 3. Versioning

- [ ] **R3.1** A change that fails a test from the previous major is released as a major.

## 4. Configuration

- [ ] **R4.1** Configuration arrives as typed records, checked on construction.
- [ ] **R4.2** Each setup function takes its sources as parameters.
- [ ] **R4.3** Gap: no indirect read of the environment outside a setup function (`getattr`,
  `os.path.expandvars` or `expanduser`, `os` under an assigned name, `os` imported by call).

charter itself falls short of R4.2: its command reads `os.environ` itself, because pytest does
([0003](design/0003-charter-scope.md)).

## 5. Observability

- [ ] **R5.1** No log record holds a secret.
- [ ] **R5.2** Each setup function deserves the name.
- [ ] **R5.3** Gap: no `logging.Logger` changes its own `handlers` or `propagate` through a `self` the
  suite can't tell is a logger (an indirect subclass, a base held in a variable, a rebound `self`, a
  function outside a class).
- [ ] **R5.4** Gap: no other output or logging configuration outside a setup function (`disabled` or
  `level` assigned, a bound method under another name, `getattr`, `sys.stdout`,
  `logging.captureWarnings`, a `print` imported from another library).
- [ ] **R5.5** Gap: no logger but the module's own is reached indirectly (`.parent`, `.root`,
  `manager`, `getLogger` bound to another name, a name held in a variable).

## 6. Errors

- [ ] **R6.1** No instance overrides its class's `category`.
- [ ] **R6.2** No exception the module doesn't define escapes it.
- [ ] **R6.3** No message or chained cause holds a secret, and the module tests that with a sentinel
  value.
- [ ] **R6.4** Gap: no exception class is built by a call, such as `type(...)`, and kept in a
  function or a container.
- [ ] **R6.5** Gap: no exception class the module defines has a `__module__` naming another package.
- [ ] **R6.6** Gap: no exception class in a function or `__main__` has a base held in a variable the
  suite can't follow, or one it can't import.

## 7. Lifecycle

- [ ] **R7.1** A module that holds a resource has an explicit start and stop, or is a context manager.
- [ ] **R7.2** Each setup function is idempotent, and the module tests that.
- [ ] **R7.3** Gap: nothing is released by `weakref.finalize`.
- [ ] **R7.4** Gap: nothing is released by a signal handler.
- [ ] **R7.5** Gap: no `__del__` is bound from a string other than `setattr`'s literal (a computed
  name, a `type(...)` namespace, `type.__setattr__`).
- [ ] **R7.6** Gap: importing doesn't change the warning filters.
- [ ] **R7.7** Gap: importing starts no process.
- [ ] **R7.8** Gap: importing opens no file or socket.
- [ ] **R7.9** Gap: importing configures no logger but the root, which is checked.
- [ ] **R7.10** Gap: importing starts no thread from C without `_thread`.

## 8. Dependencies

- [ ] **R8.1** The scope record names each third-party dependency.
- [ ] **R8.2** Each dependency is worth its cost.
- [ ] **R8.3** Gap: no cycle runs through a distribution that isn't installed where the suite runs.
- [ ] **R8.4** Gap: no import by call of a relative or computed name reaches what clause 8 refuses,
  the module's own suite included (`importlib.import_module(".suite", __package__)`).
- [ ] **R8.5** Gap: no run-time requirement on a suite's distribution goes unused: one that shares a
  top level and lists no files, or that isn't installed where the suite runs, is not found.

## 9. Suites

- [ ] **R9.1** The suite of everything the module claims runs in CI.

## 10. API and implementation split

- [ ] **R10.1** The module is split into API and implementation only if a second implementation exists,
  or a design record commits to one.
