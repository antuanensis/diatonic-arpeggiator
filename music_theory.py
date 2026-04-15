import re
from dataclasses import dataclass
from typing import Dict, Iterable, List, Sequence, Union

NoteInput = Union[int, str]
IntervalInput = Union[int, str]

# Pitch-class maps
NOTE_TO_PC: Dict[str, int] = {
    "C": 0,
    "B#": 0,
    "C#": 1,
    "DB": 1,
    "D": 2,
    "D#": 3,
    "EB": 3,
    "E": 4,
    "FB": 4,
    "F": 5,
    "E#": 5,
    "F#": 6,
    "GB": 6,
    "G": 7,
    "G#": 8,
    "AB": 8,
    "A": 9,
    "A#": 10,
    "BB": 10,
    "B": 11,
    "CB": 11,
}

PC_TO_NOTE_SHARP: Dict[int, str] = {
    0: "C",
    1: "C#",
    2: "D",
    3: "D#",
    4: "E",
    5: "F",
    6: "F#",
    7: "G",
    8: "G#",
    9: "A",
    10: "A#",
    11: "B",
}

# Whole/half-step patterns.
SCALE_PATTERNS: Dict[str, List[int]] = {
    "major": [2, 2, 1, 2, 2, 2, 1],
    "ionian": [2, 2, 1, 2, 2, 2, 1],
    "natural_minor": [2, 1, 2, 2, 1, 2, 2],
    "aeolian": [2, 1, 2, 2, 1, 2, 2],
    "dorian": [2, 1, 2, 2, 2, 1, 2],
    "phrygian": [1, 2, 2, 2, 1, 2, 2],
    "lydian": [2, 2, 2, 1, 2, 2, 1],
    "mixolydian": [2, 2, 1, 2, 2, 1, 2],
    "locrian": [1, 2, 2, 1, 2, 2, 2],
    "harmonic_minor": [2, 1, 2, 2, 1, 3, 1],
    "melodic_minor": [2, 1, 2, 2, 2, 2, 1],
}

INTERVALS: Dict[str, int] = {
    "P1": 0,
    "m2": 1,
    "M2": 2,
    "m3": 3,
    "M3": 4,
    "P4": 5,
    "TT": 6,
    "A4": 6,
    "d5": 6,
    "P5": 7,
    "m6": 8,
    "M6": 9,
    "m7": 10,
    "M7": 11,
    "P8": 12,
}

ROMAN_NUMERALS = ["I", "II", "III", "IV", "V", "VI", "VII"]


@dataclass(frozen=True)
class DiatonicChord:
    degree: int
    symbol: str
    notes: List[int]
    note_names: List[str]
    quality: str


def _normalize_note_name(name: str) -> str:
    return name.strip().upper().replace(" ", "")


def note_name_to_pitch_class(name: str) -> int:
    normalized = _normalize_note_name(name)
    if normalized not in NOTE_TO_PC:
        raise ValueError(f"Unknown note name: {name}")
    return NOTE_TO_PC[normalized]


def pitch_class_to_name(pc: int) -> str:
    return PC_TO_NOTE_SHARP[pc % 12]


def midi_note_to_name(note: int) -> str:
    pc = note % 12
    octave = (note // 12) - 1
    return f"{pitch_class_to_name(pc)}{octave}"


def parse_note(note: NoteInput, default_octave: int = 4) -> int:
    if isinstance(note, int):
        return note
    text = note.strip().upper().replace(" ", "")
    match = re.fullmatch(r"([A-G](?:#|B)?)(-?\d+)?", text)
    if not match:
        raise ValueError(f"Invalid note format: {note}")
    name = match.group(1)
    octave_token = match.group(2)
    if octave_token is None:
        octave = default_octave
    else:
        octave = int(octave_token)
    pc = note_name_to_pitch_class(name)
    return 12 * (octave + 1) + pc


def interval_to_semitones(interval: IntervalInput) -> int:
    if isinstance(interval, int):
        return interval
    token = interval.strip()
    if token not in INTERVALS:
        raise ValueError(f"Unsupported interval: {interval}")
    return INTERVALS[token]


def transpose(note: NoteInput, interval: IntervalInput) -> int:
    return parse_note(note) + interval_to_semitones(interval)


def scale_pitch_classes(tonic: Union[int, str], scale_name: str = "major") -> List[int]:
    scale_key = scale_name.strip().lower()
    if scale_key not in SCALE_PATTERNS:
        raise ValueError(f"Unsupported scale: {scale_name}")

    if isinstance(tonic, int):
        tonic_pc = tonic % 12
    else:
        tonic_pc = note_name_to_pitch_class(tonic)

    pcs = [tonic_pc]
    for step in SCALE_PATTERNS[scale_key][:-1]:
        pcs.append((pcs[-1] + step) % 12)
    return pcs


def scale_notes(
    tonic: NoteInput,
    scale_name: str = "major",
    octave_span: int = 1,
    include_top_tonic: bool = True,
) -> List[int]:
    base = parse_note(tonic)
    pcs = scale_pitch_classes(base, scale_name)
    notes: List[int] = []
    for octave in range(octave_span):
        octave_shift = octave * 12
        for pc in pcs:
            candidate = (base // 12) * 12 + pc + octave_shift
            while candidate < base:
                candidate += 12
            notes.append(candidate)
    if include_top_tonic:
        notes.append(notes[0] + 12 * octave_span)
    return notes


def infer_triad_quality(notes: Sequence[int]) -> str:
    if len(notes) < 3:
        return "unknown"
    i3 = (notes[1] - notes[0]) % 12
    i5 = (notes[2] - notes[0]) % 12
    if i3 == 4 and i5 == 7:
        return "maj"
    if i3 == 3 and i5 == 7:
        return "min"
    if i3 == 3 and i5 == 6:
        return "dim"
    if i3 == 4 and i5 == 8:
        return "aug"
    return "other"


def _build_stacked_chord(
    scale: Sequence[int], degree_idx: int, chord_size: int, octave: int
) -> List[int]:
    root = scale[degree_idx]
    notes = [root]
    for step in range(1, chord_size):
        idx = degree_idx + step * 2
        pitch = scale[idx % 7] + 12 * (idx // 7)
        while pitch <= notes[-1]:
            pitch += 12
        notes.append(pitch)
    return [n + 12 * octave for n in notes]


def diatonic_chords(
    tonic: NoteInput,
    scale_name: str = "major",
    chord_size: int = 3,
) -> List[DiatonicChord]:
    if chord_size < 3:
        raise ValueError("chord_size must be >= 3")

    scale = scale_notes(tonic, scale_name, octave_span=1, include_top_tonic=False)
    octave = 0
    chords: List[DiatonicChord] = []
    for i in range(7):
        notes = _build_stacked_chord(scale, i, chord_size, octave)
        quality = infer_triad_quality(notes[:3])
        numeral = ROMAN_NUMERALS[i]
        symbol = numeral if quality == "maj" else numeral.lower()
        if quality == "dim":
            symbol += "dim"
        if chord_size >= 4:
            seventh = (notes[3] - notes[0]) % 12
            if seventh == 11:
                symbol += "maj7"
            elif seventh == 10:
                symbol += "7"
            elif seventh == 9:
                symbol += "6"
        chords.append(
            DiatonicChord(
                degree=i + 1,
                symbol=symbol,
                notes=notes,
                note_names=[midi_note_to_name(n) for n in notes],
                quality=quality,
            )
        )
    return chords


def progression_from_degrees(
    tonic: NoteInput,
    degrees: Iterable[int],
    scale_name: str = "major",
    chord_size: int = 3,
) -> List[DiatonicChord]:
    palette = diatonic_chords(tonic, scale_name=scale_name, chord_size=chord_size)
    out: List[DiatonicChord] = []
    for degree in degrees:
        if degree < 1 or degree > 7:
            raise ValueError(f"Degree must be in 1..7, got {degree}")
        out.append(palette[degree - 1])
    return out


__all__ = [
    "DiatonicChord",
    "INTERVALS",
    "SCALE_PATTERNS",
    "diatonic_chords",
    "interval_to_semitones",
    "midi_note_to_name",
    "note_name_to_pitch_class",
    "parse_note",
    "pitch_class_to_name",
    "progression_from_degrees",
    "scale_notes",
    "scale_pitch_classes",
    "transpose",
]
