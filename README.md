# Diatonic Arpeggiator

A small Python MIDI sequencer for generating diatonic bass and arpeggio patterns. It can send MIDI to any visible output port, create a virtual MIDI source for another app to consume, or launch FluidSynth with a SoundFont for a self-contained software-synth workflow.

The current MVP includes:

- Music-theory helpers for scales, diatonic chords, and progressions.
- A generative bass sequencer that sends MIDI note events.
- A Tk control window for changing root, scale, progression, bars per chord, and arpeggio intensity while it runs.
- Optional FluidSynth integration using PulseAudio.
- A test-note mode for checking audio before starting the sequencer.

## Requirements

This project has been tested on Linux with ALSA MIDI, PulseAudio, and FluidSynth.

Python:

- Python 3.10 or newer
- `mido`
- `python-rtmidi`

Debian/Ubuntu system packages:

```bash
sudo apt update
sudo apt install -y \
  python3-venv \
  python3-tk \
  build-essential \
  pkg-config \
  libasound2-dev \
  libjack-jackd2-dev \
  alsa-utils \
  fluidsynth \
  fluid-soundfont-gm \
  pulseaudio \
  pulseaudio-utils
```

Notes:

- `python3-tk` is needed for the control UI.
- `fluidsynth` runs the software synth.
- `fluid-soundfont-gm` installs a General MIDI SoundFont at `/usr/share/sounds/sf2/FluidR3_GM.sf2`.
- `pulseaudio` and `pulseaudio-utils` provide the default audio backend used by the app.
- `alsa-utils` gives useful MIDI diagnostics such as `aconnect`.
- `libasound2-dev` and `libjack-jackd2-dev` help if `python-rtmidi` needs to build locally.
- If your desktop uses PipeWire, PulseAudio compatibility is often provided by `pipewire-pulse`; the app still talks to it through the PulseAudio driver.

## Setup

Using `make`:

```bash
make apt-deps
make setup
```

Manual setup:

```bash
python3 -m venv venv
venv/bin/pip install --upgrade pip
venv/bin/pip install -r requirements.txt
```

## Quick Audio Test

Before running the sequencer, verify that FluidSynth can produce sound:

```bash
venv/bin/python midi_out.py \
  --soundfont /usr/share/sounds/sf2/FluidR3_GM.sf2 \
  --test-only \
  --test-note C4 \
  --test-note-duration 2
```

Or with `make`:

```bash
make test-note
```

You should see output similar to:

```text
fluidsynth: Using PulseAudio driver
MIDI setup: channel=1 program=33 volume=110 expression=127
Sent test note C4 on MIDI channel 1.
Stopped cleanly.
```

If you see those lines but hear nothing, open your sound mixer while the note is playing and check for a `FluidSynth` output stream.

## Run With FluidSynth

This is the easiest way to run the MVP:

```bash
venv/bin/python midi_out.py \
  --soundfont /usr/share/sounds/sf2/FluidR3_GM.sf2 \
  --test-note C4
```

Or:

```bash
make run
```

The app starts FluidSynth in server mode, waits for its MIDI input port, sends channel setup messages, plays an optional test note, then opens the live control UI.

Useful options:

```bash
--root C2
--scale natural_minor
--progression 1,5,6,4
--bars-per-chord 2
--arp-intensity 0.42
--bpm 120
--program 33
--volume 110
--expression 127
--fluidsynth-gain 0.7
```

Example:

```bash
venv/bin/python midi_out.py \
  --soundfont /usr/share/sounds/sf2/FluidR3_GM.sf2 \
  --root D2 \
  --scale dorian \
  --progression 1,4,5,3 \
  --arp-intensity 0.65 \
  --bpm 110
```

## Use Another MIDI Output

List visible output ports:

```bash
venv/bin/python midi_out.py --list-ports
```

Then open a specific output:

```bash
venv/bin/python midi_out.py --port "Exact Port Name"
```

## Create a Virtual MIDI Source

Use this when you want another synth or DAW to receive MIDI from Python:

```bash
venv/bin/python midi_out.py --virtual-port --port "Diatonic Arpeggiator"
```

Then select or connect `Diatonic Arpeggiator` as a MIDI input in your software instrument.

## Troubleshooting

### No Sound From FluidSynth

Run the test note first:

```bash
venv/bin/python midi_out.py \
  --soundfont /usr/share/sounds/sf2/FluidR3_GM.sf2 \
  --test-only \
  --test-note C5 \
  --test-note-duration 5 \
  --volume 127 \
  --expression 127 \
  --fluidsynth-gain 1.5
```

If the command reports that it sent the note but you still hear nothing:

- Check the desktop mixer for a `FluidSynth` stream.
- Confirm PulseAudio or PipeWire Pulse compatibility is running.
- Try a different audio driver:

```bash
venv/bin/python midi_out.py \
  --soundfont /usr/share/sounds/sf2/FluidR3_GM.sf2 \
  --fluidsynth-audio-driver alsa \
  --test-only
```

### MIDI Ports Cannot Be Listed

If you see an error mentioning `/dev/snd/seq`, the ALSA sequencer device is not available. On a normal Linux desktop, try:

```bash
sudo modprobe snd-seq
```

Then check ports:

```bash
aconnect -l
venv/bin/python midi_out.py --list-ports
```

### FluidSynth Starts But No Port Is Found

The integration starts FluidSynth with server mode enabled. If your system is slow to publish the MIDI port, increase the wait:

```bash
venv/bin/python midi_out.py \
  --soundfont /usr/share/sounds/sf2/FluidR3_GM.sf2 \
  --fluidsynth-wait 10
```

If the port name differs, change the match text:

```bash
venv/bin/python midi_out.py \
  --soundfont /usr/share/sounds/sf2/FluidR3_GM.sf2 \
  --fluidsynth-port-match "Synth input"
```

## Project Files

- `midi_out.py`: CLI entry point, MIDI routing, FluidSynth setup, test-note mode, UI launch.
- `fluidsynth_integration.py`: FluidSynth subprocess and port-detection helper.
- `sequencer_engine.py`: Sequencer timing, pattern generation, MIDI event scheduling.
- `sequencer_ui.py`: Tk control window.
- `music_theory.py`: Notes, scales, chords, and progression helpers.
- `requirements.txt`: Python dependencies.
- `Makefile`: Common setup and run commands.

## First Commit Checklist

```bash
git status --short
git add .gitignore Makefile README.md requirements.txt *.py
git status --short
```
