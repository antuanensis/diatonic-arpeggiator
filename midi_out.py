import argparse
import queue
import threading
import time
from typing import List, Optional, Tuple

import mido

from fluidsynth_integration import (
    DEFAULT_FLUIDSYNTH_AUDIO_DRIVER,
    DEFAULT_FLUIDSYNTH_PORT_MATCH,
    FluidSynthConfig,
    FluidSynthInstance,
    start_fluidsynth,
)
from music_theory import SCALE_PATTERNS, midi_note_to_name, parse_note
from sequencer_engine import BassSequencer
from sequencer_ui import SequencerUI

BPM_DEFAULT = 120
DEFAULT_MIDI_PORT = None
DEFAULT_VIRTUAL_MIDI_PORT = "Diatonic Arpeggiator"
DEFAULT_BASS_CHANNEL = 0
DEFAULT_MIDI_PROGRAM = 33
DEFAULT_MIDI_VOLUME = 110
DEFAULT_MIDI_EXPRESSION = 127
DEFAULT_TEST_NOTE = "C4"
DEFAULT_TEST_NOTE_DURATION = 1.0
DEFAULT_ROOT = "C2"
DEFAULT_SCALE = "natural_minor"
DEFAULT_PROGRESSION = "1,5,6,4"
DEFAULT_ARP_INTENSITY = 0.42
LogEvent = Tuple[str, str]

ANSI_RESET = "\033[0m"
ANSI_GREEN = "\033[92m"
ANSI_BLUE = "\033[94m"
ANSI_RED = "\033[91m"


def parse_degree_list(raw: str) -> List[int]:
    values = [int(part.strip()) for part in raw.split(",") if part.strip()]
    if not values:
        raise ValueError("Progression cannot be empty.")
    for value in values:
        if value < 1 or value > 7:
            raise ValueError(f"Invalid degree {value}: allowed range is 1..7.")
    return values


def colorize_for_console(kind: str, message: str) -> str:
    if kind == "bar":
        return f"{ANSI_GREEN}{message}{ANSI_RESET}"
    if kind == "play":
        return f"{ANSI_BLUE}{message}{ANSI_RESET}"
    if kind == "error":
        return f"{ANSI_RED}{message}{ANSI_RESET}"
    return message


def clamp_midi_value(value: int) -> int:
    return max(0, min(127, int(value)))


def clamp_midi_channel(value: int) -> int:
    return max(0, min(15, int(value)))


def send_midi_setup(
    output: mido.ports.BaseOutput,
    channel: int,
    program: int,
    volume: int,
    expression: int,
) -> None:
    output.send(mido.Message("control_change", channel=channel, control=7, value=volume))
    output.send(mido.Message("control_change", channel=channel, control=11, value=expression))
    output.send(mido.Message("program_change", channel=channel, program=program))


def send_test_note(
    output: mido.ports.BaseOutput,
    channel: int,
    note_name: str,
    velocity: int,
    duration: float,
) -> None:
    note = parse_note(note_name)
    output.send(mido.Message("note_on", channel=channel, note=note, velocity=velocity))
    time.sleep(max(0.05, duration))
    output.send(mido.Message("note_off", channel=channel, note=note, velocity=0))
    print(f"Sent test note {midi_note_to_name(note)} on MIDI channel {channel + 1}.")


def format_port_list(port_names: List[str]) -> str:
    if not port_names:
        return "No MIDI output ports are currently visible."
    return "Available MIDI output ports:\n" + "\n".join(f"  - {name}" for name in port_names)


def midi_troubleshooting_hint() -> str:
    return (
        "Run `python midi_out.py --list-ports` to see exact port names.\n"
        "For FluidSynth, start an embedded software synth with a SoundFont:\n"
        "  python midi_out.py --soundfont /path/to/soundfont.sf2\n"
        "For a software instrument, try creating a virtual source:\n"
        f'  python midi_out.py --virtual-port --port "{DEFAULT_VIRTUAL_MIDI_PORT}"\n'
        "Then select or connect that port in your DAW/soft synth."
    )


def get_output_port_names() -> List[str]:
    try:
        return list(mido.get_output_names())
    except Exception as exc:
        raise SystemExit(
            "Could not list MIDI output ports.\n"
            f"Mido reported: {exc}\n"
            "On Linux, this often means the ALSA sequencer device is unavailable "
            "(`/dev/snd/seq`).\n"
            f"{midi_troubleshooting_hint()}"
        ) from exc


def open_midi_output(port_name: Optional[str], virtual_port: bool) -> mido.ports.BaseOutput:
    if virtual_port:
        name = port_name or DEFAULT_VIRTUAL_MIDI_PORT
        try:
            return mido.open_output(name, virtual=True)
        except Exception as exc:
            raise SystemExit(
                f"Could not create virtual MIDI output {name!r}.\n"
                f"Mido reported: {exc}\n"
                "Your MIDI backend may not support virtual ports. "
                "Try opening an existing port with `--port` instead."
            ) from exc

    try:
        return mido.open_output(port_name)
    except Exception as exc:
        port_label = repr(port_name) if port_name else "the default MIDI output"
        try:
            port_names = list(mido.get_output_names())
            port_details = format_port_list(port_names)
        except Exception as list_exc:
            port_details = f"Also could not list MIDI output ports: {list_exc}"
        raise SystemExit(
            f"Could not open MIDI output {port_label}.\n"
            f"Mido reported: {exc}\n"
            f"{port_details}\n"
            f"{midi_troubleshooting_hint()}"
        ) from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generative bass-only MIDI sequencer driven by music theory."
    )
    parser.add_argument(
        "--port",
        default=DEFAULT_MIDI_PORT,
        help=(
            "MIDI output port name. If omitted, Mido opens the first available output. "
            "With --virtual-port, this is the name of the virtual port to create."
        ),
    )
    parser.add_argument("--bpm", type=int, default=BPM_DEFAULT, help="Tempo in BPM.")
    parser.add_argument(
        "--channel",
        type=int,
        default=DEFAULT_BASS_CHANNEL,
        help="Mido channel 0-15. Channel 0 is MIDI channel 1.",
    )
    parser.add_argument(
        "--program",
        type=int,
        default=DEFAULT_MIDI_PROGRAM,
        help="MIDI program number 0-127. Default 33 is fingered electric bass in General MIDI.",
    )
    parser.add_argument(
        "--volume",
        type=int,
        default=DEFAULT_MIDI_VOLUME,
        help="MIDI channel volume 0-127 sent before playback.",
    )
    parser.add_argument(
        "--expression",
        type=int,
        default=DEFAULT_MIDI_EXPRESSION,
        help="MIDI expression 0-127 sent before playback.",
    )
    parser.add_argument("--root", default=DEFAULT_ROOT, help="Root note (e.g. C2, D#1, Bb2).")
    parser.add_argument("--scale", default=DEFAULT_SCALE, help="Scale name.")
    parser.add_argument(
        "--progression",
        default=DEFAULT_PROGRESSION,
        help="Comma-separated diatonic degrees, e.g. 1,5,6,4",
    )
    parser.add_argument(
        "--bars-per-chord",
        type=int,
        default=2,
        help="How many bars to hold each progression chord.",
    )
    parser.add_argument(
        "--arp-intensity",
        type=float,
        default=DEFAULT_ARP_INTENSITY,
        help="Arpeggio probability from 0.0 to 1.0.",
    )
    parser.add_argument("--seed", type=int, default=None, help="Random seed for repeatable output.")
    parser.add_argument("--list-scales", action="store_true", help="Print available scale names and exit.")
    parser.add_argument("--list-ports", action="store_true", help="Print available MIDI ports and exit.")
    parser.add_argument(
        "--soundfont",
        help="Start FluidSynth with this .sf2/.sf3 SoundFont and route MIDI to it.",
    )
    parser.add_argument(
        "--fluidsynth-command",
        default="fluidsynth",
        help="FluidSynth executable to run when --soundfont is used.",
    )
    parser.add_argument(
        "--fluidsynth-audio-driver",
        default=DEFAULT_FLUIDSYNTH_AUDIO_DRIVER,
        help="FluidSynth audio driver, e.g. pulseaudio, pipewire, alsa, jack.",
    )
    parser.add_argument(
        "--fluidsynth-midi-driver",
        default="alsa_seq",
        help="FluidSynth MIDI driver to expose a MIDI input port.",
    )
    parser.add_argument(
        "--fluidsynth-gain",
        type=float,
        default=0.7,
        help="FluidSynth gain passed with -g.",
    )
    parser.add_argument(
        "--fluidsynth-setting",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="Extra FluidSynth setting passed as -o NAME=VALUE. May be repeated.",
    )
    parser.add_argument(
        "--fluidsynth-port-match",
        default=DEFAULT_FLUIDSYNTH_PORT_MATCH,
        help="Text used to find FluidSynth's MIDI input in Mido output names.",
    )
    parser.add_argument(
        "--fluidsynth-wait",
        type=float,
        default=5.0,
        help="Seconds to wait for FluidSynth to expose its MIDI port.",
    )
    parser.add_argument(
        "--virtual-port",
        action="store_true",
        help="Create a virtual MIDI output port instead of opening an existing one.",
    )
    parser.add_argument(
        "--test-note",
        nargs="?",
        const=DEFAULT_TEST_NOTE,
        default=None,
        help="Send one audible test note before playback. Optionally pass a note name, e.g. C4.",
    )
    parser.add_argument(
        "--test-note-duration",
        type=float,
        default=DEFAULT_TEST_NOTE_DURATION,
        help="Seconds to hold the --test-note.",
    )
    parser.add_argument(
        "--test-only",
        action="store_true",
        help="Send the test note, close MIDI/FluidSynth, and exit.",
    )
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if args.list_scales:
        for scale in sorted(SCALE_PATTERNS):
            print(scale)
        return

    if args.list_ports:
        print(format_port_list(get_output_port_names()))
        return

    scale_name = args.scale.strip().lower()
    if scale_name not in SCALE_PATTERNS:
        available = ", ".join(sorted(SCALE_PATTERNS))
        raise ValueError(f"Unsupported scale '{args.scale}'. Available: {available}")

    if args.soundfont and args.virtual_port:
        raise SystemExit("--soundfont and --virtual-port choose different routing modes; use one of them.")

    progression = parse_degree_list(args.progression)
    fluidsynth: FluidSynthInstance | None = None
    if args.soundfont:
        fluidsynth = start_fluidsynth(
            FluidSynthConfig(
                soundfont=args.soundfont,
                command=args.fluidsynth_command,
                audio_driver=args.fluidsynth_audio_driver,
                midi_driver=args.fluidsynth_midi_driver,
                gain=args.fluidsynth_gain,
                settings=tuple(args.fluidsynth_setting),
                port_match=args.fluidsynth_port_match,
                startup_timeout=args.fluidsynth_wait,
            ),
            lambda: list(mido.get_output_names()),
        )
        args.port = fluidsynth.port_name

    try:
        output = open_midi_output(args.port, args.virtual_port)
    except BaseException:
        if fluidsynth is not None:
            fluidsynth.stop()
        raise
    arp_intensity = max(0.0, min(1.0, float(args.arp_intensity)))
    channel = clamp_midi_channel(args.channel)
    program = clamp_midi_value(args.program)
    volume = clamp_midi_value(args.volume)
    expression = clamp_midi_value(args.expression)

    sequencer: BassSequencer | None = None
    worker: threading.Thread | None = None
    try:
        send_midi_setup(output, channel, program, volume, expression)
        print(
            f"MIDI setup: channel={channel + 1} program={program} "
            f"volume={volume} expression={expression}"
        )
        test_note = args.test_note or (DEFAULT_TEST_NOTE if args.test_only else None)
        if test_note:
            send_test_note(output, channel, test_note, velocity=112, duration=args.test_note_duration)
        if args.test_only:
            return

        update_queue: "queue.Queue[dict]" = queue.Queue()
        log_queue: "queue.Queue[LogEvent]" = queue.Queue()

        def log(kind: str, message: str) -> None:
            log_queue.put((kind, message))
            print(colorize_for_console(kind, message))

        sequencer = BassSequencer(
            out=output,
            bpm=max(1, args.bpm),
            root=args.root,
            scale_name=scale_name,
            progression_degrees=progression,
            bars_per_chord=max(1, args.bars_per_chord),
            arp_intensity=arp_intensity,
            channel=channel,
            update_queue=update_queue,
            logger=log,
            seed=args.seed,
        )

        worker = threading.Thread(target=sequencer.run, name="sequencer-worker")
        worker.start()

        ui = SequencerUI(
            update_queue=update_queue,
            log_queue=log_queue,
            initial_root=args.root,
            initial_scale=scale_name,
            initial_progression=args.progression,
            initial_bars=max(1, args.bars_per_chord),
            initial_arp_intensity=arp_intensity,
            scale_names=SCALE_PATTERNS.keys(),
            progression_parser=parse_degree_list,
            stop_callback=sequencer.request_stop,
        )

        print(f"Output: {output.name}")
        print("UI ready. Use Apply to push root/scale/progression changes live.")

        try:
            ui.run()
        except KeyboardInterrupt:
            sequencer.request_stop()
    finally:
        if sequencer is not None:
            sequencer.request_stop()
        if worker is not None:
            worker.join()
        if sequencer is not None:
            sequencer.panic()
        output.close()
        if fluidsynth is not None:
            fluidsynth.stop()
        print("Stopped cleanly.")


if __name__ == "__main__":
    main()
