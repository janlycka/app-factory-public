# ADR-032: the desktop app on macOS and Windows; one title bar drawn by the app

Date: 13 December 2026. Status: accepted (Jan).

## Context

The brief (sections 5, 11 and 15.1) says "Flutter on Linux", and the desktop app had a
Linux folder only. Jan asked (13 Dec) for the cloud, Refresh, the bell and the (i) to sit in
the window's title bar, left of minimise, and then that this must work on macOS and Windows
as well. Flutter cannot draw into a system title bar; native buttons per system would mean
three different native implementations (GTK, AppKit, Win32).

## Decision

- The desktop app gains the macOS and Windows platform folders (`flutter create
  --platforms=macos,windows .` in desktop/). Linux stays the platform it is tested and built
  on here; macOS and Windows are built and checked by Jan on those machines.
- A new dependency, `window_manager` (pub.dev, MIT), outside brief section 11's stack:
  approved by Jan on 13 Dec ("A"). It hides the system's title bar and the app draws one
  navy title bar itself, the same on all three, holding the app's title and, left of the
  window buttons, the cloud, Refresh, the bell and the (i).
- The window buttons stay the system's (Jan: "keep the app title and the standard system
  buttons"): on macOS the system's own traffic lights stay visible (title bar hidden, buttons
  kept); on Windows and Linux the app draws the standard minimise, maximise/restore and close
  buttons (window_manager's caption buttons, Windows style), with the system's behaviour
  (drag to move, double-click to maximise, snap on Windows).
- The M41 GTK header bar (navy, from runner/my_application.cc) gives way to the app's own bar.

## Consequences

The README's "Limits" and the install checklist name macOS and Windows as built but not
tested here. Brief sections that say Linux-only are superseded for the desktop app by this
record; the phone app and the engine are unchanged.
