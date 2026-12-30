"""Automated weekly devlog ("Week in Review") generator for KansoOS.

Collects real commit activity from the past 7 days across KansoOS, Kanso-App-Store,
and KansoVCS, groups changes by subsystem, and renders an irreverent,
self-deprecating, informative weekly summary into data/devlog_posts.json.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import shutil
import subprocess
import tempfile
from . import import_git

_REPO_DATA_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "data", "devlog_posts.json")
)
_OBJECTS_DATA_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "objects", "devlog_posts.json")
)
DEFAULT_DATA_PATH = os.environ.get(
    "KANSOVCS_DEVLOG_PATH",
    _OBJECTS_DATA_PATH if os.path.isdir(os.path.dirname(_OBJECTS_DATA_PATH)) else _REPO_DATA_PATH,
)
_REPO_ESSAYS_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "data", "devlog_essays.json")
)
_OBJECTS_ESSAYS_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "objects", "devlog_essays.json")
)
DEFAULT_ESSAYS_PATH = os.environ.get(
    "KANSOVCS_DEVLOG_ESSAYS_PATH",
    _OBJECTS_ESSAYS_PATH if os.path.isdir(os.path.dirname(_OBJECTS_ESSAYS_PATH)) else _REPO_ESSAYS_PATH,
)

GITHUB_SOURCES = [
    ("KansoOS", "https://github.com/AiLang-Author/Kanso-Operating-System.git", "main"),
    ("Kanso-App-Store", "https://github.com/AiLang-Author/Kanso-App-Store.git", "master"),
]

_INTROS = [
    (
        "Another seven days of convincing an x86_64 CPU to run a BeOS-inspired desktop without "
        "inviting systemd, Electron, or a telemetry circus to the party. Against all statistical odds, "
        "{total} commits landed across {repos_active} repos and the boot time is somehow still ~10 seconds."
    ),
    (
        "Weekly proof that one stubborn developer plus a few caffeinated bots can move {total} commits "
        "in seven days without writing a single YAML pipeline the size of a phone book. "
        "Some things got faster, a few bugs were politely shown the door, and nothing caught fire (permanently)."
    ),
    (
        "Welcome back to the KansoOS weekly wrap-up: {total} commits shipped across {repos_active} "
        "repositories while we continue pretending maintaining an entire OS is a normal weekend hobby."
    ),
]

_TITLES = [
    "Still Booting, Mostly on Purpose",
    "Less Bloat, Slightly Fewer Bugs",
    "Powered by Spite and Direct Syscalls",
    "Zero Telemetry, Non-Zero Progress",
]

_BUCKET_RULES = [
    ("Boot, Kernel & Init", ("boot", "splash", "init", "kernel", "drm", "kms", "fbdev", "evdev", "login", "session", "account")),
    ("Desktop, UI & Apps", ("desktop", "app_server", "deskbar", "tracker", "firefox", "webgl", "youtube", "gui", "ui", "theme", "screenshot")),
    ("VFS, Security & IPC", ("vfs", "capab", "encrypt", "pgcrypto", "port", "ipc", "epoll", "futex", "memfd", "sandbox", "passwd")),
    ("Ports & Packages", ("port", "kpac", "hpkg", "recipe", "package", "wget", "mailhound", "netapi")),
    ("Website & KansoVCS", ("website", "kansovcs", "forum", "sync", "download", "plan", "blog", "devlog", "policy", "standard", "readme")),
]


def _classify(subject: str) -> str:
    low = subject.lower()
    for label, keywords in _BUCKET_RULES:
        if any(k in low for k in keywords):
            return label
    return "Core Plumbing & Cleanup"


def _fetch_recent_github_commits(url: str, branch: str, days: int = 7) -> list[dict]:
    tmpdir = tempfile.mkdtemp(prefix="kansovcs-devlog-")
    try:
        subprocess.run(
            [
                import_git.GIT_BIN,
                *import_git.GIT_SAFE_ARGS,
                "clone",
                "--depth=60",
                "--single-branch",
                "--branch",
                branch,
                "--quiet",
                "--",
                url,
                tmpdir,
            ],
            check=True,
            env=import_git.GIT_ENV,
            timeout=120,
            capture_output=True,
        )
        out = subprocess.check_output(
            [
                import_git.GIT_BIN,
                *import_git.GIT_SAFE_ARGS,
                "-C",
                tmpdir,
                "log",
                f"--since={days} days ago",
                "--no-merges",
                "--pretty=format:%h\t%s",
            ],
            env=import_git.GIT_ENV,
            timeout=30,
            encoding="utf-8",
            errors="replace",
        )
        items = []
        for line in out.splitlines():
            if "\t" not in line:
                continue
            sha, subj = line.split("\t", 1)
            subj = subj.strip()
            if subj:
                items.append({"sha": sha.strip(), "subject": subj})
        return items
    except Exception:
        return []
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def _fetch_local_git_commits(repo_dir: str, days: int = 7) -> list[dict]:
    if not os.path.isdir(os.path.join(repo_dir, ".git")):
        return []
    try:
        out = subprocess.check_output(
            [
                import_git.GIT_BIN,
                *import_git.GIT_SAFE_ARGS,
                "-C",
                repo_dir,
                "log",
                f"--since={days} days ago",
                "--no-merges",
                "--pretty=format:%h\t%s",
            ],
            env=import_git.GIT_ENV,
            timeout=15,
            encoding="utf-8",
            errors="replace",
        )
        items = []
        for line in out.splitlines():
            if "\t" not in line:
                continue
            sha, subj = line.split("\t", 1)
            subj = subj.strip()
            if subj:
                items.append({"sha": sha.strip(), "subject": subj})
        return items
    except Exception:
        return []


ESSAYS = [
    {
        "slug": "kanso-roadmap-cutting-bloat-path-to-release",
        "title": "Cutting 50k LOC of Media Bloat, Cleaning the API, and the Road to Kanso V1",
        "date": "Dec 30, 2026",
        "tag": "Roadmap & Architecture",
        "subtitle": "Wiring straight to PipeWire, auditing every wrapper and benchmark, stress-testing 221 App Store ports, and what ships between R4 and V1.",
        "sections": [
            {
                "heading": "Why We Are Doing a Deep Housekeeping Pass",
                "paragraphs": [
                    "The goal for KansoOS is straightforward: a desktop that looks, feels, and responds like BeOS, backed by a cleaner, leaner, easier-to-program API—without dragging thirty years of redundant wrappers and circular server plumbing into the future.",
                    "Getting there means treating code deletion and API clarity as first-class features. Over the past stretch we have been auditing the tree in earnest: removing dead code, collapsing duplicated responsibilities, stripping out bloated compatibility wrappers, and publishing our benchmarks and release-prep notes directly in the KansoOS docs.",
                ],
                "bullets": [],
            },
            {
                "heading": "Out With the Cortex, Straight Into PipeWire",
                "paragraphs": [
                    "One of the biggest wins in this cleanup was ripping out the legacy Cortex / MediaKit server machinery and wiring audio and media straight to PipeWire.",
                    "That single architectural cut removed 150+ files and over 50,000 lines of code that were hard to reason about, suffered from circular design dependencies, and caused media stutters and latency. Replacing that labyrinth with a direct PipeWire path makes the media stack dramatically smaller, lower-latency, and actually maintainable.",
                ],
                "bullets": [
                    "150+ files and 50,000+ LOC removed by retiring the Cortex / MediaKit server tangle.",
                    "Direct PipeWire integration eliminates circular server hops, stutters, and latency spikes.",
                    "Cleaner media surface for both native Kanso apps and ported audio/DAW software.",
                ],
            },
            {
                "heading": "API Streamlining, Benchmarks & Desktop Speed",
                "paragraphs": [
                    "Alongside the media overhaul, we have been streamlining the core API where it makes sense—removing one-off wrappers, keeping a single clear owner for each subsystem, and running real benchmarks against the live desktop (documented in docs/plan/DESKTOP_SPEED_STUDY.md).",
                    "Measuring before guessing paid off immediately. For example, profiling slow folder opens showed that a Postgres row-level security policy on file_attributes was scanning visible file rows on every listxattr call; rewriting that policy from IN (SELECT ...) to EXISTS (...) dropped the query from 819 ms to 0.19 ms. Profiling FileTree client round-trips and thumbnail sniffing is driving the next round of instant-draw Tracker improvements.",
                ],
                "bullets": [
                    "Dead-code & wrapper removal: trimming legacy compat shims and duplicated responsibilities.",
                    "Measured speedups: file_attributes RLS query cut from 819 ms to 0.19 ms; FileTree session round-trips under active optimization.",
                    "Code-quality sweeps: consistent 64-bit sizing, cleaner headers, and verifiable build gates.",
                ],
            },
            {
                "heading": "Porting Applications as a Stability Crucible",
                "paragraphs": [
                    "The fastest way to find rough edges in an OS is to build and run real software on it. We replaced the old Kanso-Ports fork with a curated Kanso-App-Store repository—now tracking 221 packages across native BeAPI apps, CLI tools, Qt 6 / KDE apps, audio/DAW plugins, LibreOffice, FreeCAD, and Iceweasel.",
                    "Rebuilding the entire catalog on a single GCC 13.2 toolchain (R4) and smoke-testing every launcher in a live guest flushes out ABI mismatches, missing runtime paths, and Desktop/Tracker quirks far better than synthetic unit tests alone.",
                ],
                "bullets": [],
            },
            {
                "heading": "Roadmap & Path to Release",
                "paragraphs": [
                    "Here is how the work lines up from the current R4 cycle to a clean V1 release:",
                ],
                "bullets": [
                    "1. R4 Base & Single-Toolchain Store (Now): Finish the GCC 13.2 rebuild of all 221 curated Kanso-App-Store packages, pass kpac-self-contained checks, and land the Desktop/FileTree speed fixes.",
                    "2. API Hardening & App Stability (Next): Complete live guest smoke tests across all Store lanes, resolve remaining shared-runtime edge cases (such as Qt 6 / LibreOffice and toolchain alignment), and lock down the streamlined, wrapper-free API.",
                    "3. Path to Kanso V1 (Release): Finalize the system updater, disk installer, and security/encryption stack, publish signed packages to the release channel, and ship a fast, maintainable BeOS-spirit desktop ready for daily use.",
                ],
            },
        ],
    },
    {
        "slug": "why-kansoos-core-is-written-in-ailang",
        "title": "Why KansoOS's Core Is Written in AILang",
        "date": "Dec 18, 2026",
        "tag": "Architecture & Tooling",
        "subtitle": "How a custom, self-hosting bare-metal systems language powers KansoOS's sub-megabyte core daemons and ~10-second boot.",
        "sections": [
            {
                "heading": "What Is Actually Inside rootfs.ext2",
                "paragraphs": [
                    "People looking at KansoOS's rootfs.ext2 image often ask how the core system daemons stay so small—and how one developer using AI tooling ships 80 to 240 commits a week across an entire operating system without drowning in build times or boilerplate.",
                    "This is what debugfs reports for the compiled core binaries inside KansoOS's root filesystem:",
                ],
                "bullets": [
                    "/sbin/init: 704,595 bytes (~688 KB)",
                    "/usr/lib/kanso/kanso-screen: 500,476 bytes (~489 KB)",
                    "/usr/lib/kanso/kanso-accounts: 445,918 bytes (~435 KB)",
                    "/usr/lib/kanso/kanso-login: 341,532 bytes (~334 KB)",
                    "/usr/lib/kanso/kanso-bootsplash: 269,326 bytes (~263 KB)",
                    "/usr/lib/kanso/kanso-jaild: 63,512 bytes (~62 KB)",
                    "/usr/lib/kanso/kanso-coldplug: 22,536 bytes (~22 KB)",
                ],
            },
            {
                "heading": "1. Why Build a Systems Language for an OS?",
                "paragraphs": [
                    "Together, that native init, sandboxing, coldplug, login, and display bring-up stack weighs roughly 2.3 MB on disk—and the core service/sandbox layer (init, kanso-jaild, kanso-coldplug) is under 800 KB. Those numbers aren't hand-rolled assembly; they come from AILang, a statically typed, self-hosting bare-metal systems language.",
                    "KansoOS pairs a C++ Haiku-derived desktop toolkit (libkanso, app_server, Tracker) with a native OS core on top of the upstream Linux kernel. For that core—PID 1 init, kanso-jaild, the Capability VFS, and core utilities—traditional languages forced an awkward trade-off: C gives small binaries and direct syscalls but pushes bounds and string discipline onto manual checks, while modern C++ and Rust often pull in template/monomorphization bloat, slow compile loops, and dense syntax.",
                    "AILang sits in between: a constrained, regular syntax paired with low-level systems primitives (io_uring, futex, pidfd, memfd, direct memory/SIMD primitives) that compiles straight to native machine code and compiles itself (ailang.x).",
                ],
                "bullets": [],
            },
            {
                "heading": "2. Designed for Human-AI Pair Programming (and grep)",
                "paragraphs": [
                    "Most programming languages were designed before AI-assisted engineering existed—full of implicit rules, overlapping syntactic sugar, and context-dependent overloading that trip up both tired humans and LLMs. AILang enforces consistency over syntax variety:",
                ],
                "bullets": [
                    "Primitives, arguments, functions, and subroutines follow uniform shapes across the entire language.",
                    "Every construct is straightforward to locate with plain grep, audit in a diff, and verify without chasing macro expansions or header cascades.",
                    "Because the surface grammar is predictable, human-AI pair programming produces clean systems code on the first pass instead of fighting borrow-checker puzzles or C++ template errors.",
                ],
            },
            {
                "heading": "3. Native Code Without Runtime Bloat",
                "paragraphs": [
                    "Because AILang compiles directly to native machine code with explicit control over memory layout and kernel syscalls, small binaries do not mean slow code. In AiLang_CoreUtils benchmarks against GNU grep 3.11 across 14 workloads:",
                ],
                "bullets": [
                    "AILang grep beat GNU grep in 13 out of 14 tests—up to 2.77x faster on word matches (-w) and 1.65x faster on rare-pattern scans while producing identical output.",
                    "14x smaller binary: 118 KB for AILang grep, compared to 1.7 MB for GNU grep.",
                ],
            },
            {
                "heading": "Inspect the Code",
                "paragraphs": [
                    "That same architecture—zero runtime bloat, direct Linux syscalls, and predictable native codegen—is why kanso-jaild fits in 62 KB, kanso-coldplug fits in 22 KB, and KansoOS boots from POST to desktop in ~10 seconds inside ~250 MB of RAM.",
                    "AILang is self-hosting today and progressing toward v1.0.0 on December 31, 2026, complete with its own LSP (ailang_lsp), coreutils, and systems libraries. The compiler and benchmarks are open to inspect directly in the AILang self-hosting repository.",
                ],
                "bullets": [],
            },
        ],
    },
    {
        "slug": "paying-down-32-bit-beos-debt",
        "title": "Paying Down 32-Bit BeOS Debt: Signed Counts vs. Unsigned Sizes",
        "date": "Dec 18, 2026",
        "tag": "Systems Engineering",
        "subtitle": "On eliminating silent integer truncation, avoiding size_t underflow loops, and narrowing strictly at wire boundaries.",
        "sections": [
            {
                "heading": "Why 32-Bit Temporaries Bite 64-Bit Ports",
                "paragraphs": [
                    "When you inherit a codebase with roots in 1990s 32-bit BeOS, one of the quietest sources of bugs isn't exotic concurrency—it's int32 len = strlen(...) scattered across thirty years of userland kits, translators, and servers.",
                    "On a 64-bit x86_64 system, stuffing size_t lengths, ptrdiff_t pointer spans, and off_t file offsets into 32-bit temporaries does two bad things: it silently truncates large values mid-operation, and it introduces subtle sign-flip traps whenever a loop counts backward or checks for negative sentinel values.",
                    "In our latest cleanup sweep across kits/, servers/, apps/, and add-ons/, we enforced a simple rule across the tree: keep internal math wide, keep countdowns signed, and narrow visibly only at true 32-bit ABI or wire boundaries.",
                ],
                "bullets": [],
            },
            {
                "heading": "1. Signed Counts vs. Unsigned Sizes",
                "paragraphs": [
                    "A common knee-jerk mistake when modernizing legacy C++ is blindly replacing every int32 with size_t. That trades truncation bugs for unsigned underflow bugs. In KansoOS, sizes of in-memory buffers and arrays use size_t, while any countdown, delta, or sentinel value that can legitimately step past zero stays explicitly signed (ssize_t):",
                ],
                "bullets": [
                    "Backward compression loops: In PSDWriter::_PackBits, the loop walks backward and treats a negative remainder as 'past the end.' Keeping ssize_t count prevents an unsigned wrap-around that would keep the encoder running into unmapped memory.",
                    "Path walks and list trimming: Walking parent directories (BPath::GetParent), scanning empty names (FSUtils), and trimming recent-item lists (RecentApps, RecentEntries via fAppList.size() - kMaxRecentApps) remain signed subtractions so an empty or under-capacity list never wraps around.",
                    "Negative sentinel conventions: In setmime, vector icon byte counts are passed as negative numbers to distinguish them from bitmap dimensions. Switching _SetIcon from int32 to ssize_t preserves the sentinel behavior across 64-bit builds without routing negative values through size_t.",
                ],
            },
            {
                "heading": "2. Widening Internal Math & Hardening Parsers",
                "paragraphs": [
                    "Across BMessage, KMessage, ResourceFile, and ParameterWeb, intermediate offsets and spans were widened to size_t, ssize_t, ptrdiff_t, and off_t—and paired with explicit overflow and ordering checks before touching memory:",
                ],
                "bullets": [
                    "IPC & Message Framing (KMessage & BMessage): Added int32_span() to verify pointer ordering and bounds before computing field offsets, and guarded BMessage::_ResizeData and AddData against UINT32_MAX overflows before updating packed header fields.",
                    "Resource & Media Serialization (ResourceFile & ParameterWeb): Migrated resource offsets to 64-bit off_t (static_assert(sizeof(off_t) == sizeof(int64))), added overflow checks on PEF section headers and index table entries, and introduced skip_counted() so malformed negative sizes in flattened parameter buffers fail cleanly instead of triggering massive unsigned pointer jumps.",
                    "UTF-8 & Text Rendering (WidthBuffer, Painter, ServerFont): Widened string length parameters across utf8_functions.h and the app_server text rendering pipeline (DrawString, StringWidth, LayoutGlyphs) to size_t and ssize_t.",
                ],
            },
            {
                "heading": "3. Narrowing Only at True 32-Bit Boundaries",
                "paragraphs": [
                    "We didn't break binary or wire compatibility where 32-bit widths are part of the contract. Instead, casts to int32, uint32, or uint16 now happen visibly at the boundary rather than inside intermediate temporaries copied across callers:",
                ],
                "bullets": [
                    "Public Be API signatures: BString internal storage, BFont escapement calls, BView::DrawString, BTextView offsets, and BTextParameter::fMaxBytes.",
                    "Wire & on-disk protocols: LinkSender string prefixes (int32), PictureDataWriter opcodes (uint32), BMessage field name lengths (uint16), and on-disk PSD headers (uint16 / uint32 / uint64).",
                    "Kernel & API status codes: status_t error returns from read_port, ReadAt, and ReadAttr pass through explicit status_from_ssize() helpers rather than implicit 64-to-32-bit conversions.",
                ],
            },
            {
                "heading": "Locking It In With Tests",
                "paragraphs": [
                    "Rules only hold if the test suite enforces them. We expanded types_test.cpp to verify our checked narrowing helpers (BPrivate::Int32FromSize, Uint32FromSize, Int32FromInt64, Int16FromInt32, Uint16FromSize)—confirming that out-of-range values like 0x100000001ULL or INT32_MAX + 1 are rejected cleanly without clobbering the destination variable.",
                    "Values within the 32-bit range behave identically to classic BeOS, while larger values no longer silently wrap or flip sign mid-flight across strings, paths, messages, or drawing calls.",
                ],
                "bullets": [],
            },
        ],
    },
    {
        "slug": "reduction-is-an-engineering-achievement",
        "title": "Reduction Is an Engineering Achievement (Why Working Isn't Finished)",
        "date": "Dec 13, 2026",
        "tag": "Engineering Philosophy",
        "subtitle": "On reversing the burden of proof, surviving step two, and Kanso's Zero-Parts Rule.",
        "sections": [
            {
                "heading": "Complexity Is Sometimes Necessary During Discovery",
                "paragraphs": [
                    "Building a complicated prototype isn't bad engineering. When you're exploring an unfamiliar problem, you often need extra scaffolding just to discover the real constraints and watch how the mechanisms interact.",
                    "The mistake is treating that exploratory implementation as the finished solution. Most software stops at Step 2 and calls it production-ready—then repeats Step 2 for twenty years:",
                ],
                "bullets": [
                    "01 Explore — Discover the problem, constraints, and possible mechanisms.",
                    "02 Implement — Establish a working solution, even if initially complicated.",
                    "03 Understand — Determine which components actually contribute to the result.",
                    "04 Reduce — Remove parts, consolidate mechanisms, and eliminate incidental complexity.",
                    "05 Validate — Prove that the simpler implementation preserves the required capabilities.",
                ],
            },
            {
                "heading": "Reverse the Burden of Proof",
                "paragraphs": [
                    "Instead of demanding that someone justify removing a component, demand that the component justify being retained. That turns into six explicit Kanso engineering rules:",
                ],
                "bullets": [
                    "Assume every component is a potential candidate for elimination.",
                    "Assume historical implementation decisions are revisable.",
                    "Require complexity to demonstrate a measurable or functional benefit.",
                    "Prefer eliminating a problem over implementing a mechanism to manage it.",
                    "Never mistake development effort already spent for a reason to preserve something.",
                    "Subject your own implementations to the exact same scrutiny as inherited code.",
                ],
            },
            {
                "heading": "The Space Pen, Not Minimalism for Show",
                "paragraphs": [
                    "The classic NASA pen vs. Soviet pencil story is actually better when you know the real history: pencils shed conductive graphite debris in zero gravity, so the privately developed pressurized pen really was the simplest complete solution once you evaluated the whole problem.",
                    "That's what Kanso's Zero-Parts Rule is about. It isn't minimalism for aesthetic bragging rights—it's a presumption against unnecessary machinery:",
                    "Complexity is permitted, but never presumed necessary. Every component must justify its continued existence. Exploration may introduce complexity; engineering must reduce it. A solution is not finished merely because it works.",
                ],
                "bullets": [],
            },
            {
                "heading": "A Grounded Take From Inside the Codebase",
                "paragraphs": [
                    "Looking at the KansoOS and KansoVCS trees up close, the pattern isn't just a slogan—it's literally how the system got built. KansoOS didn't start pure: it used compat wrappers in libkanso so the desktop could boot and run first (Explore → Implement), then systematically audited and deleted Jam, libroot, launch_daemon, kernel add-ons, and hundreds of legacy wrappers once eventfd, memfd_create, futex, pidfd, xattr, and inotify proved they could carry the load (Understand → Reduce → Validate).",
                    "Even on this website, our first GitHub sync script tried to mirror 31,605 commits of Kanso-Ports history onto a 2 GB VPS and promptly got OOM-killed. Replacing all that mirror machinery with a plain git ls-remote check plus a --depth=1 tip sync took it from 'killed at 3m30s' to '0.3s when up to date.' Throwing code away is underrated.",
                ],
                "bullets": [],
            },
        ],
    },
]


def _fix_mojibake(text: str) -> str:
    if not text:
        return text
    text = re.sub(r"([A-Za-z])\\s\b", r"\1's", text)
    try:
        fixed = text.encode("latin-1").decode("utf-8")
        return fixed
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text.replace("\u00e2\u0086\u0092", "→").replace("â†'", "→").replace("â†’", "→")


def load_custom_essays(path: str = DEFAULT_ESSAYS_PATH) -> list[dict]:
    if not os.path.isfile(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _parse_essay_body(body: str) -> list[dict]:
    sections: list[dict] = []
    cur_heading = ""
    cur_paras: list[str] = []
    cur_bullets: list[str] = []
    para_lines: list[str] = []

    def _flush_para() -> None:
        if para_lines:
            cur_paras.append(" ".join(para_lines).strip())
            para_lines.clear()

    def _flush_section() -> None:
        _flush_para()
        if cur_heading or cur_paras or cur_bullets:
            sections.append({
                "heading": cur_heading,
                "paragraphs": list(cur_paras),
                "bullets": list(cur_bullets),
            })
            cur_paras.clear()
            cur_bullets.clear()

    for raw_line in (body or "").splitlines():
        line = raw_line.strip()
        if line.startswith("## "):
            _flush_section()
            cur_heading = line[3:].strip()
        elif line.startswith("# "):
            _flush_section()
            cur_heading = line[2:].strip()
        elif line.startswith("- ") or line.startswith("* "):
            _flush_para()
            item = line[2:].strip()
            if item:
                cur_bullets.append(item)
        elif not line:
            _flush_para()
        else:
            para_lines.append(line)

    _flush_section()
    return sections


def essay_to_markdown(essay: dict) -> str:
    parts: list[str] = []
    for sec in essay.get("sections", []):
        heading = (sec.get("heading") or "").strip()
        if heading:
            parts.append(f"## {heading}")
        for p in sec.get("paragraphs", []):
            p = (p or "").strip()
            if p:
                parts.append(p)
        bullets = [b.strip() for b in sec.get("bullets", []) if (b or "").strip()]
        if bullets:
            parts.append("\n".join(f"- {b}" for b in bullets))
    return "\n\n".join(parts)


def get_essay(slug: str, path: str = DEFAULT_ESSAYS_PATH) -> dict | None:
    for e in load_custom_essays(path):
        if e.get("slug") == slug and not e.get("deleted"):
            return e
    deleted = {e.get("slug") for e in load_custom_essays(path) if e.get("deleted")}
    if slug in deleted:
        return None
    for e in ESSAYS:
        if e.get("slug") == slug:
            return e
    return None


def save_custom_essay(
    *,
    title: str,
    tag: str,
    subtitle: str,
    body: str,
    date: str | None = None,
    edit_slug: str | None = None,
    path: str = DEFAULT_ESSAYS_PATH,
) -> dict:
    title = title.strip()
    tag = (tag or "Devlog").strip()
    subtitle = subtitle.strip()
    if not title:
        raise ValueError("Title is required")
    sections = _parse_essay_body(body)
    if not sections:
        raise ValueError("Body is required")

    existing = load_custom_essays(path)
    edit_slug = (edit_slug or "").strip()
    if edit_slug:
        slug = edit_slug
        remaining = [e for e in existing if e.get("slug") != edit_slug]
    else:
        base_slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-") or "devlog-post"
        used_slugs = {e.get("slug") for e in existing} | {e.get("slug") for e in ESSAYS}
        slug = base_slug
        n = 2
        while slug in used_slugs:
            slug = f"{base_slug}-{n}"
            n += 1
        remaining = existing

    now = dt.datetime.now(dt.timezone.utc)
    essay = {
        "slug": slug,
        "title": title,
        "date": (date or now.strftime("%b %d, %Y")).strip(),
        "tag": tag,
        "subtitle": subtitle,
        "sections": sections,
        "custom": True,
    }
    updated = [essay] + remaining
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(updated, f, indent=2)
    return essay


def delete_custom_essay(slug: str, path: str = DEFAULT_ESSAYS_PATH) -> bool:
    existing = load_custom_essays(path)
    builtin_slugs = {e.get("slug") for e in ESSAYS}
    kept = [e for e in existing if e.get("slug") != slug]
    changed = len(kept) != len(existing)
    if slug in builtin_slugs:
        kept.append({"slug": slug, "deleted": True})
        changed = True
    if not changed:
        return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(kept, f, indent=2)
    return True


def load_essays() -> list[dict]:
    custom = load_custom_essays()
    deleted_slugs = {e.get("slug") for e in custom if e.get("deleted")}
    custom_active = [e for e in custom if not e.get("deleted")]
    override_slugs = {e.get("slug") for e in custom_active} | deleted_slugs
    merged = [*custom_active, *[e for e in ESSAYS if e.get("slug") not in override_slugs]]
    prepared = []
    for raw in merged:
        item = dict(raw)
        sections = [dict(s) for s in raw.get("sections", [])]
        summary = raw.get("summary", "").strip()
        if not summary and sections and sections[0].get("paragraphs"):
            first_paras = list(sections[0]["paragraphs"])
            summary = first_paras.pop(0)
            sections[0]["paragraphs"] = first_paras
            if not first_paras and not sections[0].get("bullets"):
                sections = sections[1:]
        item["summary"] = summary
        item["body_sections"] = sections
        prepared.append(item)
    return prepared


def load_posts(path: str = DEFAULT_DATA_PATH) -> list[dict]:
    if not os.path.isfile(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, list):
            return []
        for post in data:
            for field in ("title", "intro", "closing", "date_range"):
                if isinstance(post.get(field), str):
                    post[field] = _fix_mojibake(post[field])
            for h in post.get("highlights", []):
                if isinstance(h.get("area"), str):
                    h["area"] = _fix_mojibake(h["area"])
                h["items"] = [_fix_mojibake(x) for x in h.get("items", [])]
        return data
    except Exception:
        return []


def latest_post(path: str = DEFAULT_DATA_PATH) -> dict | None:
    posts = load_posts(path)
    return posts[0] if posts else None


def generate_and_save(
    conn=None,
    *,
    path: str = DEFAULT_DATA_PATH,
    local_vcs_dir: str | None = None,
    days: int = 7,
) -> dict:
    now = dt.datetime.now(dt.timezone.utc)
    week_start = now - dt.timedelta(days=days)
    iso_year, iso_week, _ = now.isocalendar()
    week_key = f"{iso_year}-W{iso_week:02d}"
    date_range = f"{week_start.strftime('%b %d')} - {now.strftime('%b %d, %Y')}"

    by_repo: dict[str, list[dict]] = {}
    for name, url, branch in GITHUB_SOURCES:
        by_repo[name] = _fetch_recent_github_commits(url, branch, days=days)

    vcs_dir = local_vcs_dir or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    vcs_commits = _fetch_local_git_commits(vcs_dir, days=days)
    if vcs_commits:
        by_repo["KansoVCS & Website"] = vcs_commits

    total = sum(len(v) for v in by_repo.values())
    repos_active = sum(1 for v in by_repo.values() if v)

    buckets: dict[str, list[str]] = {}
    for repo_name, commits in by_repo.items():
        for c in commits:
            bucket = _classify(c["subject"])
            entry = f"[{repo_name}] {c['subject']} ({c['sha']})"
            buckets.setdefault(bucket, []).append(entry)

    highlights = []
    for bucket, entries in buckets.items():
        highlights.append({
            "area": bucket,
            "count": len(entries),
            "items": entries[:5],
        })

    if not highlights:
        highlights.append({
            "area": "Quiet Week in the Engine Room",
            "count": 0,
            "items": [
                "Either everyone touched grass, or we spent the week staring at a single pointer bug until it blinked first."
            ],
        })

    idx = iso_week % len(_INTROS)
    intro = _INTROS[idx].format(
        total=total,
        repos_active=max(repos_active, 1),
    )

    repo_counts = {k: len(v) for k, v in by_repo.items() if v}
    forum_threads = 0
    if conn is not None:
        try:
            row = conn.cursor()
            row.execute("SELECT COUNT(*) FROM forum_threads WHERE created_at >= NOW() - INTERVAL '7 days'")
            forum_threads = int(row.fetchone()[0])
            row.close()
        except Exception:
            forum_threads = 0

    title = f"Week {iso_week} in Review: {_TITLES[iso_week % len(_TITLES)]}"
    closing = (
        "Next up on the chalkboard: GUI polish, automated disk/ext4 installer plumbing, "
        "the Triple-Armor encryption stack (targeting Jan 1, 2027), and shrinking the remaining "
        "legacy compat call sites one stubborn file at a time."
    )

    post = {
        "week_key": week_key,
        "title": title,
        "date_range": date_range,
        "generated_at": now.strftime("%Y-%m-%d %H:%M UTC"),
        "total_commits": total,
        "repo_counts": repo_counts,
        "forum_threads": forum_threads,
        "intro": intro,
        "highlights": highlights,
        "closing": closing,
    }

    posts = [p for p in load_posts(path) if p.get("week_key") != week_key]
    posts.insert(0, post)
    posts = posts[:26]

    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(posts, f, indent=2)

    return post
