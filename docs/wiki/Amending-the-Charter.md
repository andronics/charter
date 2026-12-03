# Amending the Charter

The checklist for a change to the charter itself, from part 5 of
[design record 0001](https://github.com/andronics/charter/blob/main/docs/design/0001-module-charter.md#5-amendment). The record decides: if this page
and it differ, the record holds. A kit fix that leaves every obligation as it was isn't an amendment.

## Before writing

- The change belongs in the charter: it applies to **every** module. A rule for some modules is a role
  contract or a module's scope record, not a clause.
- It isn't among the rejected ideas in [TODO.md](https://github.com/andronics/charter/blob/main/TODO.md) under "Decided against".

## Checklist

- [ ] A design record supersedes or amends 0001, and is approved before anything is built. A change to a
      decision is a new record; see the [index](https://github.com/andronics/charter/blob/main/docs/design/README.md) for when a Change log row is
      enough.
- [ ] Each new clause applies to every module.
- [ ] Each new clause names the principle it serves: the Common Closure (CCP), Common Reuse (CRP) or
      Reuse/Release Equivalence (REP) principle.
- [ ] Each new clause states what it prevents.
- [ ] Each new clause comes with its test, or a "Left to review" entry.
- [ ] The charter's version moves (on any change to an obligation), as below.
- [ ] The kit's release type follows its [version policy](API-Reference#stability).
- [ ] The wiki says what the suite now checks: [API Reference](API-Reference#what-charter-v1-checks) and
      [Troubleshooting](Troubleshooting).

## Which version

| The change | Charter version | What modules do |
|---|---|---|
| Removes an obligation, tightens one, or adds one | New major, claimed as a new identifier (`charter-v2`) | Claim the new identifier when ready: a member of the old one may not pass it, or its consumers may lose a guarantee |
| Any other change to an obligation | Minor, same identifier | No module has to claim again |

For the kit, a new suite added beside the old one is a minor release; removing the old suite is a major one.
