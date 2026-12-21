FSBPYR ?= fsbpyr

# The app is never signed with the release key of the shell.
BUILD_ENV := env -u FSBPYR_RELEASE_KEY_FILE -u FSBPYR_RELEASE_PASSPHRASE_FILE -u FSBPYR_SIGNING_KEY UV_PYTHON_DOWNLOADS=never

# The collections of collections.yml are fetched into the app's package, which the executable packs.
COLLECTIONS := app/fsbpyr_ansible/ansible_collections
# ansible-galaxy of the locked ansible-core, in a venv of its own; it writes nothing outside build/.
GALAXY_ENV := env UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=$(CURDIR)/build/galaxy/venv \
	ANSIBLE_HOME=$(CURDIR)/build/galaxy/home ANSIBLE_LOCAL_TEMP=$(CURDIR)/build/galaxy/tmp

.PHONY: build smoke clean

build: $(COLLECTIONS)
	$(BUILD_ENV) $(FSBPYR) build app -o dist/fsbpyr-ansible

# Fetched again when the list or the lock changes; a fetch that fails leaves no directory behind.
$(COLLECTIONS): collections.yml app/uv.lock build/galaxy/venv/bin/ansible-galaxy
	rm -rf $@ build/galaxy/fetched
	mkdir -p build/galaxy/fetched/ansible_collections
	$(GALAXY_ENV) build/galaxy/venv/bin/ansible-galaxy collection install --no-cache \
		-r collections.yml -p build/galaxy/fetched
	mv build/galaxy/fetched/ansible_collections $@
	touch $@

# The venv of ansible-galaxy, on the Python of app/.python-version, synced again when the lock
# or that file changes; add_collection.py makes it too.
build/galaxy/venv/bin/ansible-galaxy: app/uv.lock app/.python-version
	$(GALAXY_ENV) uv sync --project app --locked --no-install-project --quiet
	touch $@

smoke: build
	tests/smoke.sh

clean:
	rm -rf build dist $(COLLECTIONS)
