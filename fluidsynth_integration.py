import shlex
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Optional, Sequence


DEFAULT_FLUIDSYNTH_PORT_MATCH = "FLUID Synth"
DEFAULT_FLUIDSYNTH_AUDIO_DRIVER = "pulseaudio"


@dataclass(frozen=True)
class FluidSynthConfig:
    soundfont: str
    command: str = "fluidsynth"
    audio_driver: Optional[str] = DEFAULT_FLUIDSYNTH_AUDIO_DRIVER
    midi_driver: str = "alsa_seq"
    gain: Optional[float] = 0.7
    settings: Sequence[str] = ()
    port_match: str = DEFAULT_FLUIDSYNTH_PORT_MATCH
    startup_timeout: float = 5.0


@dataclass
class FluidSynthInstance:
    process: subprocess.Popen
    port_name: str
    command: Sequence[str]

    def stop(self) -> None:
        if self.process.poll() is not None:
            return
        self.process.terminate()
        try:
            self.process.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=2.0)


def command_display(command: Sequence[str]) -> str:
    return " ".join(shlex.quote(part) for part in command)


def format_port_names(port_names: Iterable[str]) -> str:
    names = list(port_names)
    if not names:
        return "No MIDI output ports were visible."
    return "Visible MIDI output ports:\n" + "\n".join(f"  - {name}" for name in names)


def resolve_soundfont(path: str) -> str:
    soundfont = Path(path).expanduser()
    if not soundfont.is_file():
        raise SystemExit(f"SoundFont not found: {soundfont}")
    return str(soundfont)


def build_fluidsynth_command(config: FluidSynthConfig) -> list[str]:
    executable = shutil.which(config.command)
    if executable is None:
        raise SystemExit(
            f"Could not find `{config.command}`. Install FluidSynth or pass "
            "`--fluidsynth-command /path/to/fluidsynth`."
        )

    command = [executable, "-i", "-s", "-m", config.midi_driver]
    if config.audio_driver:
        command.extend(["-a", config.audio_driver])
    if config.gain is not None:
        command.extend(["-g", f"{config.gain:g}"])
    for setting in config.settings:
        command.extend(["-o", setting])
    command.append(resolve_soundfont(config.soundfont))
    return command


def find_matching_port(
    port_names: Iterable[str],
    port_match: str,
    previous_port_names: Iterable[str] = (),
) -> Optional[str]:
    token = port_match.casefold()
    previous = set(previous_port_names)
    candidates = [name for name in port_names if token in name.casefold()]
    new_candidates = [name for name in candidates if name not in previous]
    if new_candidates:
        return new_candidates[0]
    if candidates:
        return candidates[0]
    return None


def start_fluidsynth(
    config: FluidSynthConfig,
    output_port_lister: Callable[[], list[str]],
) -> FluidSynthInstance:
    command = build_fluidsynth_command(config)

    try:
        before_ports = output_port_lister()
    except Exception:
        before_ports = []

    process = subprocess.Popen(command)
    deadline = time.monotonic() + max(0.1, config.startup_timeout)
    last_ports: list[str] = []
    last_error: Optional[Exception] = None

    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise SystemExit(
                "FluidSynth exited before exposing a MIDI port.\n"
                f"Command: {command_display(command)}\n"
                f"Exit code: {process.returncode}"
            )

        try:
            last_ports = output_port_lister()
            port_name = find_matching_port(last_ports, config.port_match, before_ports)
            if port_name:
                return FluidSynthInstance(process=process, port_name=port_name, command=command)
        except Exception as exc:
            last_error = exc

        time.sleep(0.1)

    instance = FluidSynthInstance(process=process, port_name="", command=command)
    instance.stop()

    details = format_port_names(last_ports)
    if last_error is not None:
        details = f"Last MIDI port listing error: {last_error}\n{details}"

    raise SystemExit(
        "Started FluidSynth, but could not find its MIDI input port.\n"
        f"Looked for output port containing: {config.port_match!r}\n"
        f"Command: {command_display(command)}\n"
        f"{details}\n"
        "Try a longer `--fluidsynth-wait` or a different `--fluidsynth-port-match`."
    )
