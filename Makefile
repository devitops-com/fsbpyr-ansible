FSBPYR ?= fsbpyr

# The app is never signed with the release key of the shell.
BUILD_ENV := env -u FSBPYR_RELEASE_KEY_FILE -u FSBPYR_RELEASE_PASSPHRASE_FILE -u FSBPYR_SIGNING_KEY UV_PYTHON_DOWNLOADS=never

.PHONY: build smoke clean

build:
	$(BUILD_ENV) $(FSBPYR) build app -o dist/fsbpyr-ansible

smoke: build
	tests/smoke.sh

clean:
	rm -rf build dist
