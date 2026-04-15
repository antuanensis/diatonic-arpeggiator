PYTHON ?= python3
VENV ?= venv
PIP := $(VENV)/bin/pip
APP := $(VENV)/bin/python midi_out.py
SOUNDFONT ?= /usr/share/sounds/sf2/FluidR3_GM.sf2
TEST_NOTE ?= C4

.PHONY: help apt-deps venv install setup list-ports list-scales test-note run clean

help:
	@echo "Targets:"
	@echo "  make apt-deps    Install Debian/Ubuntu system packages"
	@echo "  make setup       Create venv and install Python dependencies"
	@echo "  make test-note   Start FluidSynth and play one note"
	@echo "  make run         Start the sequencer UI with FluidSynth"
	@echo "  make list-ports  Print visible MIDI output ports"
	@echo "  make clean       Remove Python caches"
	@echo
	@echo "Override examples:"
	@echo "  make test-note SOUNDFONT=/path/to/soundfont.sf2 TEST_NOTE=C5"
	@echo "  make run SOUNDFONT=/path/to/soundfont.sf2"

apt-deps:
	sudo apt update
	sudo apt install -y python3-venv python3-tk build-essential pkg-config libasound2-dev libjack-jackd2-dev alsa-utils fluidsynth fluid-soundfont-gm pulseaudio pulseaudio-utils

venv:
	$(PYTHON) -m venv $(VENV)

install: venv
	$(PIP) install --upgrade pip
	$(PIP) install -r requirements.txt

setup: install

list-ports:
	$(APP) --list-ports

list-scales:
	$(APP) --list-scales

test-note:
	$(APP) --soundfont "$(SOUNDFONT)" --test-only --test-note "$(TEST_NOTE)" --test-note-duration 2

run:
	$(APP) --soundfont "$(SOUNDFONT)" --test-note "$(TEST_NOTE)"

clean:
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	find . -type f -name '*.pyc' -delete
