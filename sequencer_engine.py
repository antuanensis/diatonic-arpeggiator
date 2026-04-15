import heapq
import queue
import random
import threading
import time
from typing import Callable, Dict, List, Sequence, Tuple

import mido

from music_theory import SCALE_PATTERNS, midi_note_to_name, progression_from_degrees, scale_notes

TICKS_PER_BEAT = 4  # 16th-note resolution
BEATS_PER_BAR = 4
TICKS_PER_BAR = BEATS_PER_BAR * TICKS_PER_BEAT
EventQueueItem = Tuple[int, int, int, mido.Message]


def fit_to_range(note: int, low: int = 32, high: int = 55) -> int:
    out = note
    while out < low:
        out += 12
    while out > high:
        out -= 12
    return out


class BassSequencer:
    def __init__(
        self,
        out: mido.ports.BaseOutput,
        bpm: int,
        root: str,
        scale_name: str,
        progression_degrees: Sequence[int],
        bars_per_chord: int,
        arp_intensity: float,
        channel: int,
        update_queue: "queue.Queue[dict]",
        logger: Callable[[str, str], None],
        seed: int | None = None,
    ) -> None:
        self.out = out
        self.seconds_per_tick = 60.0 / bpm / TICKS_PER_BEAT
        self.channel = channel
        self.rng = random.Random(seed)
        self.event_queue: List[EventQueueItem] = []
        self.event_seq = 0
        self.bar_index = 0
        self.update_queue = update_queue
        self.log = logger
        self.stop_event = threading.Event()
        self.active_counts: Dict[int, int] = {}

        self.root = ""
        self.scale_name = ""
        self.progression_degrees: List[int] = []
        self.bars_per_chord = 1
        self.arp_intensity = 0.42
        self.progression = []
        self.scale_pool: List[int] = []
        self.apply_harmony(
            root=root,
            scale_name=scale_name,
            progression_degrees=list(progression_degrees),
            bars_per_chord=bars_per_chord,
            arp_intensity=arp_intensity,
        )

    def request_stop(self) -> None:
        self.stop_event.set()

    def apply_harmony(
        self,
        root: str | None = None,
        scale_name: str | None = None,
        progression_degrees: Sequence[int] | None = None,
        bars_per_chord: int | None = None,
        arp_intensity: float | None = None,
    ) -> None:
        next_root = self.root if root is None else root.strip()
        next_scale = self.scale_name if scale_name is None else scale_name.strip().lower()
        next_progression = (
            self.progression_degrees if progression_degrees is None else list(progression_degrees)
        )
        next_bars = self.bars_per_chord if bars_per_chord is None else max(1, int(bars_per_chord))
        next_arp = self.arp_intensity if arp_intensity is None else float(arp_intensity)
        next_arp = max(0.0, min(1.0, next_arp))

        if next_scale not in SCALE_PATTERNS:
            available = ", ".join(sorted(SCALE_PATTERNS))
            raise ValueError(f"Unsupported scale '{next_scale}'. Available: {available}")

        progression = progression_from_degrees(
            tonic=next_root,
            degrees=next_progression,
            scale_name=next_scale,
            chord_size=4,
        )
        scale_pool = [fit_to_range(n) for n in scale_notes(next_root, next_scale, octave_span=3)]

        self.root = next_root
        self.scale_name = next_scale
        self.progression_degrees = list(next_progression)
        self.bars_per_chord = next_bars
        self.arp_intensity = next_arp
        self.progression = progression
        self.scale_pool = scale_pool
        self.log(
            "config",
            f"[config] root={self.root} scale={self.scale_name} "
            f"progression={self.progression_degrees} bars_per_chord={self.bars_per_chord} "
            f"arp_intensity={self.arp_intensity:.2f}",
        )

    def process_pending_updates(self) -> None:
        while True:
            try:
                payload = self.update_queue.get_nowait()
            except queue.Empty:
                return
            try:
                self.apply_harmony(
                    root=payload.get("root"),
                    scale_name=payload.get("scale_name"),
                    progression_degrees=payload.get("progression_degrees"),
                    bars_per_chord=payload.get("bars_per_chord"),
                    arp_intensity=payload.get("arp_intensity"),
                )
            except Exception as exc:
                self.log("error", f"[ui] Update rejected: {exc}")

    def chord_for_bar(self, bar_index: int):
        chord_index = (bar_index // self.bars_per_chord) % len(self.progression)
        chord = self.progression[chord_index]
        fitted_notes = [fit_to_range(note) for note in chord.notes]
        return chord, fitted_notes

    def schedule_event(self, tick: int, note: int, velocity: int, length: int) -> None:
        on = mido.Message("note_on", channel=self.channel, note=note, velocity=velocity)
        off = mido.Message("note_off", channel=self.channel, note=note, velocity=0)
        off_tick = tick + max(1, length)
        # Note-off first at same tick helps avoid hanging notes on rapid retrigger.
        heapq.heappush(self.event_queue, (off_tick, 0, self.event_seq, off))
        self.event_seq += 1
        heapq.heappush(self.event_queue, (tick, 1, self.event_seq, on))
        self.event_seq += 1

    def choose_scale_passing_tone(self, center_note: int, chord: Sequence[int]) -> int:
        chord_set = set(chord)
        candidates = [n for n in self.scale_pool if n not in chord_set]
        if not candidates:
            return center_note
        return min(candidates, key=lambda n: abs(n - center_note))

    def choose_strong_length(self, beat_idx: int) -> int:
        # Variable articulation across the bar: downbeat tends longer, later beats mixed.
        if beat_idx == 0:
            choices = [(4, 0.30), (3, 0.40), (2, 0.20), (5, 0.10)]
        else:
            choices = [(3, 0.35), (2, 0.35), (4, 0.15), (1, 0.10), (5, 0.05)]
        roll = self.rng.random()
        acc = 0.0
        for length, weight in choices:
            acc += weight
            if roll <= acc:
                return length
        return choices[-1][0]

    def choose_passing_length(self) -> int:
        return 1 if self.rng.random() < 0.75 else 2

    def choose_next_main_note(self, previous_note: int, chord: Sequence[int]) -> int:
        # Mostly move by small intervals for bass-line continuity; allow some wider jumps.
        if self.rng.random() < 0.18:
            return self.rng.choice(chord)
        return min(chord, key=lambda note: abs(note - previous_note))

    def generate_line_pattern(
        self,
        bar_start_tick: int,
        chord: Sequence[int],
    ) -> List[Tuple[int, int]]:
        root_note = chord[0]
        strong_steps = [0, 4, 8, 12]
        played: List[Tuple[int, int]] = []
        last_note = root_note

        for beat_idx, step in enumerate(strong_steps):
            # Sparse rests away from the downbeat keep motion less mechanical.
            if beat_idx > 0 and self.rng.random() < 0.08:
                continue
            if beat_idx == 0:
                note = root_note
            elif self.rng.random() < 0.7:
                note = self.choose_next_main_note(last_note, chord)
            else:
                note = self.choose_scale_passing_tone(last_note, chord)
            velocity = self.rng.randint(86, 108)
            length = self.choose_strong_length(beat_idx)
            self.schedule_event(bar_start_tick + step, note, velocity, length)
            played.append((note, length))
            last_note = note

        for step in [2, 6, 10, 14]:
            if self.rng.random() < 0.45:
                neighbor = self.choose_scale_passing_tone(last_note, chord)
                velocity = self.rng.randint(64, 82)
                length = self.choose_passing_length()
                self.schedule_event(bar_start_tick + step, neighbor, velocity, length)
                played.append((neighbor, length))
                last_note = neighbor
        return played

    def choose_arp_cycle(self, chord: Sequence[int]) -> Tuple[List[int], str]:
        shape = self.rng.choice(["up", "down", "updown", "inside_out", "random"])
        base = list(chord)

        if shape == "up":
            return base, "up"
        if shape == "down":
            return list(reversed(base)), "down"
        if shape == "updown":
            if len(base) <= 2:
                return base, "updown"
            return base + base[-2:0:-1], "updown"
        if shape == "inside_out":
            order: List[int] = []
            left = (len(base) - 1) // 2
            right = left + 1
            while left >= 0 or right < len(base):
                if left >= 0:
                    order.append(base[left])
                    left -= 1
                if right < len(base):
                    order.append(base[right])
                    right += 1
            return order, "inside_out"

        randomized = list(base)
        self.rng.shuffle(randomized)
        return randomized, "random"

    def choose_arpeggio_length(self, step_size: int) -> int:
        if step_size == 1:
            choices = [(1, 0.70), (2, 0.25), (3, 0.05)]
        else:
            choices = [(2, 0.60), (1, 0.20), (3, 0.15), (4, 0.05)]
        roll = self.rng.random()
        acc = 0.0
        for length, weight in choices:
            acc += weight
            if roll <= acc:
                return length
        return choices[-1][0]

    def generate_arpeggio_pattern(
        self,
        bar_start_tick: int,
        chord: Sequence[int],
    ) -> Tuple[List[Tuple[int, int]], str]:
        played: List[Tuple[int, int]] = []
        root_note = chord[0]
        cycle, shape = self.choose_arp_cycle(chord)
        step_size = 1 if self.rng.random() < 0.60 else 2  # 16th vs 8th arpeggio
        pattern_type = f"arp_{shape}_{'16th' if step_size == 1 else '8th'}"

        # Anchor downbeat for bass stability.
        root_length = 2 if step_size == 1 else 3
        self.schedule_event(bar_start_tick, root_note, self.rng.randint(96, 112), root_length)
        played.append((root_note, root_length))

        step = step_size
        arp_idx = 0
        while step < TICKS_PER_BAR:
            if self.rng.random() < 0.10:
                step += step_size
                continue

            note = cycle[arp_idx % len(cycle)]
            arp_idx += 1

            if self.rng.random() < 0.18:
                note = fit_to_range(note + 12)

            velocity = self.rng.randint(84, 108) if step % 4 == 0 else self.rng.randint(70, 94)
            length = self.choose_arpeggio_length(step_size)
            self.schedule_event(bar_start_tick + step, note, velocity, length)
            played.append((note, length))
            step += step_size

        return played, pattern_type

    def generate_bar_pattern(self, bar_start_tick: int) -> None:
        chord_obj, chord = self.chord_for_bar(self.bar_index)

        use_arpeggio = self.rng.random() < self.arp_intensity
        if chord_obj.degree in {5, 7} and self.rng.random() < 0.20:
            use_arpeggio = True

        if use_arpeggio:
            played, pattern_type = self.generate_arpeggio_pattern(bar_start_tick, chord)
        else:
            played = self.generate_line_pattern(bar_start_tick, chord)
            pattern_type = "line"

        played_names = " ".join(f"{midi_note_to_name(n)}:{dur}" for n, dur in played)
        chord_names = " ".join(chord_obj.note_names)
        self.log(
            "bar",
            f"[bar {self.bar_index:04d}] degree={chord_obj.degree} "
            f"key={self.root} {self.scale_name} chord={chord_obj.symbol} "
            f"({chord_names}) pattern_type={pattern_type} pattern={played_names}",
        )

    def send_and_track(self, msg: mido.Message) -> None:
        self.out.send(msg)
        if msg.type == "note_on" and msg.velocity > 0:
            self.active_counts[msg.note] = self.active_counts.get(msg.note, 0) + 1
            self.log("play", f"[play] {midi_note_to_name(msg.note)} vel={msg.velocity}")
        elif msg.type in {"note_off", "note_on"}:
            if msg.note in self.active_counts:
                next_count = self.active_counts[msg.note] - 1
                if next_count <= 0:
                    del self.active_counts[msg.note]
                else:
                    self.active_counts[msg.note] = next_count

    def panic(self) -> None:
        # Hard panic: explicit note_off sweep plus MIDI all-notes-off controls.
        for note in range(128):
            try:
                self.out.send(mido.Message("note_off", channel=self.channel, note=note, velocity=0))
            except Exception:
                pass
        try:
            self.out.send(mido.Message("control_change", channel=self.channel, control=123, value=0))
            self.out.send(mido.Message("control_change", channel=self.channel, control=120, value=0))
        except Exception:
            pass
        if hasattr(self.out, "reset"):
            try:
                self.out.reset()
            except Exception:
                pass
        if hasattr(self.out, "panic"):
            try:
                self.out.panic()
            except Exception:
                pass
        self.active_counts.clear()
        self.event_queue.clear()
        self.log("info", "[panic] Sent note_off/all_notes_off.")

    def run(self) -> None:
        start_time = time.monotonic()
        global_tick = 0
        while not self.stop_event.is_set():
            self.process_pending_updates()

            now = time.monotonic()
            target = start_time + global_tick * self.seconds_per_tick
            if now < target:
                time.sleep(min(0.002, target - now))
                continue

            while self.event_queue and self.event_queue[0][0] <= global_tick:
                _, _, _, msg = heapq.heappop(self.event_queue)
                self.send_and_track(msg)

            if global_tick % TICKS_PER_BAR == 0:
                self.generate_bar_pattern(global_tick)
                self.bar_index += 1

            global_tick += 1
