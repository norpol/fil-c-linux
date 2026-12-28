.PHONY: all setup fetch build test report reference strict bounds kthread
all: test
setup: fetch
	python3 tools/debs.py
fetch:
	bash tools/fetch.sh
build: fetch
	bash tools/build.sh
test: build
	python3 tools/observe.py
	$(MAKE) report
report:
	python3 tools/analyze.py
reference strict bounds kthread:
	@bash tools/qemu.sh $@; rc=$$?; cat results/$@.debug; case "$@-$$rc" in reference-0|strict-33|bounds-35|kthread-37) ;; *) echo "unexpected status $$rc"; exit 1;; esac

.PHONY: setup-drivers drivers-build drivers-test drivers drivers-nix drivers-report desktop-eval
setup-drivers: fetch
	python3 tools/debs.py --drivers --nix-cli
drivers-build: fetch
	bash drivers/build.sh
	bash drivers/initrd.sh
drivers-test:
	bash -ec 'source tools/env.sh; python3 drivers/run.py'
	$(MAKE) drivers-report
drivers: drivers-build
	$(MAKE) drivers-test
drivers-report:
	python3 driver_report.py
drivers-nix: fetch
	@mkdir -p .work/local
	bash drivers/local.sh > .work/nix-out
	@mkdir -p results/drivers
	cp "$$(cat .work/nix-out)"/* results/drivers/
	chmod u+w results/drivers/*
	bash -ec 'source tools/env.sh; python3 drivers/run.py --images "$$(cat .work/nix-out)"'
	$(MAKE) drivers-report
desktop-eval:
	nix-instantiate --eval --strict --json --expr 'import ./desktop.nix {}'

.PHONY: smp-build smp-test smp
smp-build: fetch
	bash smp/build.sh
	FIL_SMP=1 bash drivers/initrd.sh
smp-test:
	bash -ec 'source tools/env.sh; python3 smp/run_smp.py'
smp: smp-build
	$(MAKE) smp-test

.PHONY: smp-nix smp-audit
smp-nix: fetch
	@mkdir -p .work/local results/smp
	bash drivers/local.sh --arg smp true > .work/smp-nix-out
	cp "$$(cat .work/smp-nix-out)"/* results/smp/
	chmod u+w results/smp/*
	bash -ec 'source tools/env.sh; python3 smp/run_smp.py --images "$$(cat .work/smp-nix-out)"'
	$(MAKE) smp-audit
smp-audit:
	python3 smp/test_audit.py -v
