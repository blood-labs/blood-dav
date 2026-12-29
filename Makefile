.PHONY: build test check release check-tls

build:
	mkdir -p build
	blood build -o build/blood-dav

test:
	blood test

check:
	blood check
	blood lint
	$(MAKE) test build
	test "$$(./build/blood-dav --version)" = "blood-dav 0.1.0-dev"
	./build/blood-dav --help
	@status=0; ./build/blood-dav --unknown 2>/dev/null || status=$$?; test "$$status" = 2
	python3 tests/loopback.py ./build/blood-dav
	python3 tests/transport.py ./build/blood-dav
	python3 tests/bodies.py ./build/blood-dav
	python3 tests/files.py ./build/blood-dav
	python3 tests/auth.py ./build/blood-dav
	python3 tests/prop_client.py ./build/blood-dav
	python3 tests/locks.py ./build/blood-dav
	python3 tests/aliases.py ./build/blood-dav

release:
	mkdir -p build
	blood build --release -o build/blood-dav

# Only this test fixture needs the openssl CLI to create disposable loopback certificates.
check-tls: release
	python3 tests/tls.py ./build/blood-dav
