BLOOD = blood

.PHONY: build test lint check check-http release check-tls check-release

build:
	mkdir -p build
	$(BLOOD) build -o build/blood-dav

test:
	$(BLOOD) test

lint:
	python3 -B scripts/check_blood.py $(BLOOD)

check:
	python3 -B scripts/preview.py check
	python3 -B scripts/test_preview.py
	$(BLOOD) check
	$(MAKE) lint
	$(MAKE) test build
	$(MAKE) check-http

# Exercise the executable just built, in either build mode.
check-http:
	@set -e; version=$$(awk -F'"' '/^[[:space:]]*version:/ { print $$2 }' package.blood); \
		actual=$$(./build/blood-dav --version); echo "$$actual"; \
		test -n "$$version" && test "$$actual" = "blood-dav $$version"
	./build/blood-dav --help
	@status=0; ./build/blood-dav --unknown 2>/dev/null || status=$$?; test "$$status" = 2
	python3 tests/loopback.py ./build/blood-dav
	python3 tests/request_log.py ./build/blood-dav
	python3 tests/transport.py ./build/blood-dav
	python3 tests/bodies.py ./build/blood-dav
	python3 tests/files.py ./build/blood-dav
	python3 tests/drop_after_put.py ./build/blood-dav
	python3 tests/generated.py ./build/blood-dav
	python3 tests/quota.py ./build/blood-dav
	python3 tests/partial_uploads.py ./build/blood-dav
	python3 tests/auth.py ./build/blood-dav
	python3 benchmarks/test_clients.py ./build/blood-dav
	python3 tests/user_roots.py ./build/blood-dav
	python3 tests/cors.py ./build/blood-dav
	python3 tests/bind.py ./build/blood-dav
	python3 tests/browse.py ./build/blood-dav
	python3 tests/browser_upload.py ./build/blood-dav
	python3 tests/prop_client.py ./build/blood-dav
	python3 tests/locks.py ./build/blood-dav
	python3 tests/persistent_locks.py ./build/blood-dav
	python3 tests/creation_dates.py ./build/blood-dav
	python3 tests/prefer.py ./build/blood-dav
	python3 tests/collection_sync.py ./build/blood-dav
	python3 tests/aliases.py ./build/blood-dav

release:
	mkdir -p build
	$(BLOOD) build --release -o build/blood-dav

# Only this test fixture needs the openssl CLI to create disposable loopback certificates.
check-tls: release
	python3 tests/tls.py ./build/blood-dav

check-release: check-tls
	$(BLOOD) test --release
	$(MAKE) check-http
