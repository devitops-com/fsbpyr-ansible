FSBPYR ?= fsbpyr

# The app is never signed with the release key of the shell.
BUILD_ENV := env -u FSBPYR_RELEASE_KEY_FILE -u FSBPYR_RELEASE_PASSPHRASE_FILE -u FSBPYR_SIGNING_KEY UV_PYTHON_DOWNLOADS=never

# The collections of collections.yml are fetched into the app's package, which the executable packs.
COLLECTIONS := app/fsbpyr_ansible/ansible_collections
# The lines of collections.sha256 for the collections below the working directory.
COLLECTION_SUMS := LC_ALL=C sha256sum */*/FILES.json */*/MANIFEST.json | LC_ALL=C sort -k 2
# What "make build" records about the source and the tools of a build, packed with the app's
# package for fsbpyr-ansible-version.
RECORD := app/fsbpyr_ansible/build-record.txt
# ansible-galaxy of the locked ansible-core, in a venv of its own; it writes nothing outside build/.
GALAXY_ENV := env UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=$(CURDIR)/build/galaxy/venv \
	ANSIBLE_HOME=$(CURDIR)/build/galaxy/home ANSIBLE_LOCAL_TEMP=$(CURDIR)/build/galaxy/tmp

# The linters of "make lint", the pytest of "make pytest" and the pip-audit of "make audit",
# pinned; uvx fetches each version from PyPI on first use.
RUFF_VERSION := 0.17.8
TY_VERSION := 1.5.0
SHELLCHECK_PY_VERSION := 0.12.0.1
PYTEST_VERSION := 9.2.0
PIP_AUDIT_VERSION := 2.10.1
UVX := env UV_PYTHON_DOWNLOADS=never uvx
# The Python version of app/.python-version; ruff checks for it, which it names py314 for 3.14.
PYTHON_VERSION := $(strip $(file <app/.python-version))
RUFF_TARGET := py$(subst .,,$(PYTHON_VERSION))

TARGETS := build smoke lint pytest reproducible check images containers scale audit release clean \
	collection-add collection-update collection-remove
.PHONY: $(TARGETS) $(RECORD)

build: $(COLLECTIONS) $(RECORD)
	$(BUILD_ENV) $(FSBPYR) build app -o dist/fsbpyr-ansible

# Written anew at every build: the commit, its name by the annotated tags, and whether "git
# status" shows a change or a file that git does not know, also where status.showUntrackedFiles
# would hide it; then the fsbpyr and the uv that build. A tree without .git, as one unpacked
# from an archive, has what "git archive" wrote into archived-commit.txt, and whether it was
# modified since is not known. git reads the repository of this directory, not one that the
# caller's GIT_DIR and the like name, as in a git hook.
$(RECORD):
	@{ if [ -e .git ]; then \
		unset $$(git rev-parse --local-env-vars); \
		echo "commit $$(git rev-parse HEAD)"; \
		echo "source $$(git describe 2>/dev/null)"; \
		if changes=$$(git status --porcelain --untracked-files=normal); then \
			if [ -z "$$changes" ]; then echo "modified no"; else echo "modified yes"; fi; \
		fi; \
	else \
		cat archived-commit.txt; \
	fi; \
	echo "fsbpyr $$($(FSBPYR) --version)"; \
	echo "uv $$(uv --version | cut -d' ' -f2)"; } >$@

# Fetched again when the list, its checksums or the lock change. What was fetched must be what
# collections.sha256 records, the SHA-256 of FILES.json and MANIFEST.json of each collection: no
# collection more, none less, none with other content. ansible-galaxy checked every file against
# its FILES.json when it installed. A fetch that fails, or fails this check, leaves no directory
# behind in the app.
$(COLLECTIONS): collections.yml collections.sha256 app/uv.lock build/galaxy/venv/bin/ansible-galaxy
	rm -rf $@ build/galaxy/fetched build/galaxy/fetched.sha256
	mkdir -p build/galaxy/fetched/ansible_collections
	$(GALAXY_ENV) build/galaxy/venv/bin/ansible-galaxy collection install --no-cache \
		-r collections.yml -p build/galaxy/fetched
	cd build/galaxy/fetched/ansible_collections && \
		$(COLLECTION_SUMS) >$(CURDIR)/build/galaxy/fetched.sha256
	@[ "$$(cat collections.sha256)" = "$$(cat build/galaxy/fetched.sha256)" ] || { echo \
		'The fetched collections are not those that collections.sha256 records: "diff' \
		'collections.sha256 build/galaxy/fetched.sha256" shows the difference. Either Ansible' \
		'Galaxy served other content for a pinned version, or collections.yml was changed' \
		'without collection.py. Nothing was put into the app; see "The content of the' \
		'collections" in README.md.' >&2; exit 1; }
	mv build/galaxy/fetched/ansible_collections $@
	touch $@

# The venv of ansible-galaxy, on the Python of app/.python-version, synced again when the lock
# or that file changes; collection.py makes it too.
build/galaxy/venv/bin/ansible-galaxy: app/uv.lock app/.python-version
	$(GALAXY_ENV) uv sync --project app --locked --no-install-project --quiet
	touch $@

smoke: build
	tests/smoke.sh

# ruff and ty check the repository's Python files, shellcheck its shell scripts, with the files
# they source. ty resolves the imports in the venv of ansible-galaxy, which has ansible-core,
# packaging and pyyaml, and takes the Python version from it.
lint: build/galaxy/venv/bin/ansible-galaxy
	$(UVX) ruff@$(RUFF_VERSION) check --target-version $(RUFF_TARGET)
	$(UVX) ruff@$(RUFF_VERSION) format --check --target-version $(RUFF_TARGET)
	$(UVX) ty@$(TY_VERSION) check
	$(UVX) --from shellcheck-py@$(SHELLCHECK_PY_VERSION) shellcheck -x tests/*.sh \
		tests/containers/*.sh tests/stubs/*

# The tests of tests/ get the Python libraries that the header of collection.py names, on the
# Python of app/.python-version, and the root on sys.path, so that they import its scripts. They
# leave no cache and no bytecode in the repository.
pytest:
	PYTHONDONTWRITEBYTECODE=1 $(UVX) --python $(PYTHON_VERSION) --with-requirements collection.py \
		pytest@$(PYTEST_VERSION) -p no:cacheprovider --rootdir=. -o pythonpath=. \
		--junitxml=build/pytest/junit.xml tests

# A second build of the same files, into build/reproducible, must give the same bytes as dist/.
reproducible: build
	$(BUILD_ENV) $(FSBPYR) build app -o build/reproducible/fsbpyr-ansible
	@sha256sum dist/fsbpyr-ansible build/reproducible/fsbpyr-ansible
	@test "$$(sha256sum <dist/fsbpyr-ansible)" = "$$(sha256sum <build/reproducible/fsbpyr-ansible)"

# Everything that runs on this machine, the gate before a commit.
check: lint pytest smoke reproducible

# The images of the container suite, the one target that needs a registry or Debian's mirror:
# podman fetches each public image that is missing, and builds the one of
# tests/containers/Containerfile when its tag is missing. An image that is there is never updated.
images:
	tests/containers.sh images

# tests/smoke.sh and the other checks of tests/containers.sh in containers of those images, without
# a network.
containers: build
	tests/containers.sh

# 100 hosts at once, the memory of the executable against the venv's, and a new build of the
# executable while a play runs; in no other target, as it needs about 7 GB of free memory.
scale: build
	FSBPYR="$(FSBPYR)" tests/scale.sh

# pip-audit asks PyPI for the known vulnerabilities of every distribution that app/uv.lock pins,
# the extra of the collections included. It sees neither the collections nor what fsbpyr embeds,
# and it is no part of "check": its answer changes while the tree does not.
audit:
	mkdir -p build/audit
	env UV_PYTHON_DOWNLOADS=never uv export --project app --frozen --no-emit-project --all-extras \
		--format requirements.txt --quiet -o build/audit/requirements.txt
	$(UVX) pip-audit@$(PIP_AUDIT_VERSION) --requirement build/audit/requirements.txt \
		--require-hashes --disable-pip --progress-spinner off --cache-dir build/audit/cache

# Checks that the tree is the release that its tag names, runs the gates on it and writes the notes
# and the list of the release to build/release. It changes no tracked file, makes no tag and
# pushes and publishes nothing. See "Releasing" in README.md.
release: build/galaxy/venv/bin/ansible-galaxy
	build/galaxy/venv/bin/python release.py

# collection.py through make: make collection-add NAME=ansible.netcommon [VERSION=8.8.1] [DRY_RUN=1]
# Any DRY_RUN but an empty one is a dry run. The three variables stay out of the environment of
# the tools that the script starts.
unexport NAME VERSION DRY_RUN
collection-add collection-update collection-remove: collection-%:
	./collection.py $* $(NAME)$(if $(VERSION), --version $(VERSION))$(if $(DRY_RUN), --dry-run)

clean:
	rm -rf build dist $(COLLECTIONS) $(RECORD) .ruff_cache
