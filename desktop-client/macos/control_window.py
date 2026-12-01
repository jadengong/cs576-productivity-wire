"""Tk controls; networking and controls share one asyncio event loop."""
import asyncio
import tkinter as tk
from tkinter import ttk
from client import Host, run


def show(args):
    asyncio.run(window(args))


async def window(args):
    root = tk.Tk()
    root.title("Productivity Wire")
    root.geometry("460x280")
    root.resizable(False, False)
    host = Host(args.host_id, args.desktop, args.armed, args.dry_run)
    frame = ttk.Frame(root, padding=24)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="Productivity Wire", font=("Helvetica", 22, "bold")).pack(anchor="w")
    ttk.Label(frame, text=f"{args.host_id}  •  Safe desktop {args.desktop}").pack(anchor="w", pady=(8, 16))
    status = tk.StringVar(value="Connecting")
    ttk.Label(frame, textvariable=status, wraplength=400).pack(anchor="w")
    armed = tk.BooleanVar(value=host.armed)
    def toggle():
        host.armed = armed.get()
    ttk.Checkbutton(frame, text="Protection armed", variable=armed, command=toggle).pack(anchor="w", pady=16)
    ttk.Label(frame, text="DRY RUN — no desktop changes" if args.dry_run else "Live mode — armed triggers send a desktop shortcut").pack(anchor="w")
    ttk.Label(frame, text="Closing this window stops protection.").pack(anchor="w", pady=8)
    closed = False
    def close():
        nonlocal closed
        host.armed = False
        closed = True
    root.protocol("WM_DELETE_WINDOW", close)
    task = asyncio.create_task(run(args, host=host, on_status=status.set))
    try:
        while not closed:
            root.update()
            if task.done():
                task.result()
            await asyncio.sleep(0.02)
    finally:
        host.armed = False
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        root.destroy()
