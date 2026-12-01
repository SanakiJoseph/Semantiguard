# Installation guide

Run all commands from an Ubuntu guest configured for P4 BMv2 and Mininet.

## 1. System packages

```bash
sudo apt update
sudo apt install -y \
  mininet \
  iperf3 \
  tcpdump \
  jq \
  unzip \
  git \
  python3 \
  python3-pip \
  python3-venv
```

The Ubuntu Mininet package does not guarantee that the required P4 compiler and
BMv2 executables are installed. Confirm the existing P4 toolchain:

```bash
command -v p4c-bm2-ss
command -v simple_switch
command -v simple_switch_CLI
command -v mn
command -v mnexec
```

A missing P4 command must be resolved using the laboratory's approved P4/BMv2
installation procedure before continuing.

## 2. Python environment

```bash
cd ~/SemantiGuard/semantiguard_experiment_v2
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install --upgrade pip
python3 -m pip install \
  scapy \
  pyyaml \
  pandas \
  numpy \
  matplotlib
```

Alternatively:

```bash
python3 -m pip install -r analysis/requirements.txt
python3 -m pip install scapy pyyaml
```

## 3. Package verification

```bash
cat VERSION
sha256sum -c scripts/checksums_phase5.sha256
sha256sum -c analysis/checksums_phase6.sha256
sha256sum -c p4/checksums_phase7.sha256
cd docs
sha256sum -c checksums_phase7.sha256
cd ..
```

The historical Phase 2 checksum file is retained as
`p4/checksums_phase2_pre_phase7.sha256`; it intentionally describes the
pre-correction P4 state and should not be used to validate the current guarded
program.

## 4. Static checks

```bash
python3 topology/topology.py \
  --config config/experiment_config.yaml \
  --validate-only

bash -n scripts/*.sh
python3 -m py_compile \
  topology/topology.py \
  traffic/*.py \
  monitoring/*.py \
  analysis/*.py
```

## 5. Compile both variants

```bash
mkdir -p build results/runtime

p4c-bm2-ss --p4v 16 \
  -o build/main_guarded.json \
  p4/main_guarded.p4 \
  > results/runtime/guarded_compile.log 2>&1

p4c-bm2-ss --p4v 16 \
  -o build/main_vanilla.json \
  p4/main_vanilla.p4 \
  > results/runtime/vanilla_compile.log 2>&1
```

Both JSON files must exist and both compiler commands must exit successfully.
Warnings must be reviewed and preserved in the runtime logs.
