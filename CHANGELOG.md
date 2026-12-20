# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- `fsbpyr-ansible`: ansible-core 2.22.1 as one executable file for Linux on
  x86-64 with glibc 2.34 or later. It contains CPython 3.14.11 and the locked
  dependencies of ansible-core.
- The commands `ansible`, `ansible-config`, `ansible-console`, `ansible-doc`,
  `ansible-galaxy`, `ansible-inventory`, `ansible-playbook`, `ansible-pull`
  and `ansible-vault`, started through a link of that name or as
  `fsbpyr-ansible COMMAND`. `ansible-test` is not included.
- Modules on localhost run with the executable as their Python interpreter,
  with and without pipelining. The controller needs no other Python.
- cryptography's `DSA is deprecated` warning, which ansible-core triggers at
  every command start, is not shown. Other warnings are.
- `make build` writes the executable and one link per command to `dist/`. It
  needs fsbpyr 0.35.0 or later, uv and make.
- `make smoke` builds the executable and runs 22 checks on localhost.
- The executable also runs a Python file or a program on a pipe given to it,
  for whoever may start it. See the security note in the README before you
  write a sudo rule for it.
