import queue
import tkinter as tk
from tkinter import ttk
from typing import Callable, Iterable, Tuple

LogEvent = Tuple[str, str]


class SequencerUI:
    def __init__(
        self,
        update_queue: "queue.Queue[dict]",
        log_queue: "queue.Queue[LogEvent]",
        initial_root: str,
        initial_scale: str,
        initial_progression: str,
        initial_bars: int,
        initial_arp_intensity: float,
        scale_names: Iterable[str],
        progression_parser: Callable[[str], list[int]],
        stop_callback: Callable[[], None],
    ) -> None:
        self.update_queue = update_queue
        self.log_queue = log_queue
        self.stop_callback = stop_callback
        self.progression_parser = progression_parser

        self.window = tk.Tk()
        self.window.title("Bass Sequencer Controls")
        self.window.geometry("900x520")
        self.window.protocol("WM_DELETE_WINDOW", self.on_close)

        controls = ttk.Frame(self.window, padding=10)
        controls.pack(fill=tk.X)

        self.root_var = tk.StringVar(value=initial_root)
        self.scale_var = tk.StringVar(value=initial_scale)
        self.prog_var = tk.StringVar(value=initial_progression)
        self.bars_var = tk.StringVar(value=str(initial_bars))
        self.arp_var = tk.DoubleVar(value=max(0.0, min(1.0, initial_arp_intensity)))
        self.arp_label_var = tk.StringVar(value=f"{self.arp_var.get():.2f}")

        ttk.Label(controls, text="Root").grid(row=0, column=0, sticky="w")
        ttk.Entry(controls, textvariable=self.root_var, width=10).grid(row=1, column=0, padx=(0, 8))

        ttk.Label(controls, text="Scale").grid(row=0, column=1, sticky="w")
        self.scale_combo = ttk.Combobox(
            controls,
            textvariable=self.scale_var,
            values=sorted(scale_names),
            width=18,
        )
        self.scale_combo.grid(row=1, column=1, padx=(0, 8))

        ttk.Label(controls, text="Progression").grid(row=0, column=2, sticky="w")
        ttk.Entry(controls, textvariable=self.prog_var, width=16).grid(row=1, column=2, padx=(0, 8))

        ttk.Label(controls, text="Bars/Chord").grid(row=0, column=3, sticky="w")
        ttk.Entry(controls, textvariable=self.bars_var, width=8).grid(row=1, column=3, padx=(0, 8))

        ttk.Label(controls, text="Arp Intensity").grid(row=0, column=4, sticky="w")
        arp_frame = ttk.Frame(controls)
        arp_frame.grid(row=1, column=4, padx=(0, 8), sticky="w")
        ttk.Scale(
            arp_frame,
            from_=0.0,
            to=1.0,
            orient="horizontal",
            variable=self.arp_var,
            command=self.on_arp_change,
            length=140,
        ).pack(side="left")
        ttk.Label(arp_frame, textvariable=self.arp_label_var, width=5).pack(side="left", padx=(6, 0))

        ttk.Button(controls, text="Apply", command=self.apply_changes).grid(row=1, column=5, padx=(6, 4))
        ttk.Button(controls, text="Stop", command=self.on_close).grid(row=1, column=6, padx=(4, 0))

        self.log_text = tk.Text(self.window, wrap="word", state="disabled")
        self.log_text.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))
        self.log_text.tag_configure("bar", foreground="#0b8f2a")   # green
        self.log_text.tag_configure("play", foreground="#1a4df0")  # blue
        self.log_text.tag_configure("error", foreground="#b00020")
        self.log_text.tag_configure("config", foreground="#444444")
        self.log_text.tag_configure("info", foreground="#444444")

        self.window.after(80, self.poll_logs)

    def push_local_log(self, kind: str, message: str) -> None:
        self.log_queue.put((kind, message))

    def on_arp_change(self, _: str) -> None:
        self.arp_label_var.set(f"{self.arp_var.get():.2f}")

    def apply_changes(self) -> None:
        try:
            payload = {
                "root": self.root_var.get().strip(),
                "scale_name": self.scale_var.get().strip().lower(),
                "progression_degrees": self.progression_parser(self.prog_var.get().strip()),
                "bars_per_chord": max(1, int(self.bars_var.get().strip())),
                "arp_intensity": float(self.arp_var.get()),
            }
            self.update_queue.put(payload)
        except Exception as exc:
            self.push_local_log("error", f"[ui] Invalid input: {exc}")

    def poll_logs(self) -> None:
        while True:
            try:
                kind, message = self.log_queue.get_nowait()
            except queue.Empty:
                break
            self.log_text.configure(state="normal")
            tag = kind if kind in {"bar", "play", "error", "config", "info"} else "info"
            self.log_text.insert(tk.END, message + "\n", tag)
            self.log_text.see(tk.END)
            self.log_text.configure(state="disabled")
        self.window.after(80, self.poll_logs)

    def on_close(self) -> None:
        self.stop_callback()
        self.window.destroy()

    def run(self) -> None:
        self.window.mainloop()
