# KansoOS UI Engineering & GUI Standards

Classic desktop pioneers—from early Apple Human Interface research to BeOS and Haiku—proved that software should adapt to human recognition rather than forcing people to memorize system internals.

## 1. Core Design Philosophy

1. **Discoverability Is First-Class:** A user should be able to look at any window and immediately see what is clickable, where settings live, and what an action will do—without reading manuals or guessing hidden UI zones.
2. **A Consumer OS Must Work Without a Terminal:** Falling back to text commands and hidden config files shifts engineering debt onto the user. If a system cannot be set up and maintained without opening a terminal, it has failed to be a consumer-grade OS. Even if the Terminal app were removed, every core setting and workflow must still work cleanly through graphical tools.
3. **Shortcuts Are Accelerators, Not Navigation:** Keyboard shortcuts serve a small class of power users for speed *after* they already know a workflow. Every feature must have a clear, visible graphical/pointer path first.
4. **Desktop Ergonomics First, Clean Touch Isolation:** Never cripple desktop PCs by forcing tablet/phone ergonomics onto mouse-and-keyboard workflows. Keep UI layout and input handling cleanly isolated so dedicated touchscreen controls can be added later without distorting the desktop.
5. **BeOS & Haiku Heritage:** BeOS and Haiku were designed around these principles from day one—responsive per-window threads, single-purpose preference panels, natural drag-and-drop, and unmistakable controls.

## 2. UI Engineering Standard (Under the Hood)

1. **Native Toolkit First:** Build desktop apps on `app_server` and the native BeOS/Haiku C++ kits (`BWindow`, `BView`). Never bundle a web browser or Electron runtime to render a dialog or utility.
2. **Responsive by Construction:** Never block the window `BLooper` on disk, database, or network I/O. Offload slow work to worker loopers or threads so input and redraws stay immediate.
3. **Lean Memory & Draw Budget:** Respect the ~65 MB `app_server` and ~280 MB full desktop footprint. Avoid redundant offscreen buffers, gratuitous animation loops, and idle timers.
4. **Explicit Sandbox Boundaries:** Untrusted third-party GUIs run inside **App Jail**. File access goes through explicit capability handles and native open/save panels rather than ambient `~/` access.

## 3. Application Checklist

1. **Visible Affordances:** Interactive controls must look clickable at a glance—clear borders, subtle bevels/accents, and unmistakable hover/active states.
2. **Zero Dark Patterns:** No forced cloud logins, no upsell banners, no telemetry consent mazes, and no surprise restarts. Commercial apps are welcome when they respect the user.
