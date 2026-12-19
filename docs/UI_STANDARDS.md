# KansoOS UI Engineering & GUI Standards

## 1. UI Engineering Standard (Under the Hood)

1. **Native Toolkit First:** Build desktop apps on `app_server` and the native BeOS/Haiku C++ kits (`BWindow`, `BView`). Never bundle a web browser or Electron runtime to render a dialog or utility.
2. **Responsive by Construction:** Never block the window `BLooper` on disk, database, or network I/O. Offload slow work to worker loopers or threads so input and redraws stay immediate.
3. **Lean Memory & Draw Budget:** Respect the ~65 MB `app_server` and ~280 MB full desktop footprint. Avoid redundant offscreen buffers, gratuitous animation loops, and idle timers.
4. **Explicit Sandbox Boundaries:** Untrusted third-party GUIs run inside **App Jail**. File access goes through explicit capability handles and native open/save panels rather than ambient `~/` access.

## 2. GUI & Human Interface Guidelines (Look, Feel & Ergonomics)

1. **Visible Affordances:** Interactive controls must look clickable at a glance—clear borders, subtle bevels/accents, and unmistakable hover/active states. Never disguise actions as plain text or hide them behind mystery gestures.
2. **Point-and-Click Everything:** System configuration and everyday tasks belong in clean graphical preference panels, never buried in CLI commands or fragile text configs.
3. **Zero Dark Patterns:** No forced cloud logins, no upsell banners, no telemetry consent mazes, and no surprise restarts. Commercial apps are welcome when they respect the user.
4. **Cohesive Desktop Rhythm:** Use BeOS-inspired window tabs, consistent margins/typography, predictable shortcuts, and native file/drag-and-drop conventions across all `.kpac` apps.
