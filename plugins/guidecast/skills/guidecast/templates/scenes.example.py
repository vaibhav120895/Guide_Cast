"""GuideCast scene file: a worked example.

This file is DATA. It is parsed with `ast`, never executed: only `NAME = value`
assignments with strings, numbers, booleans, None, tuples, lists, {...} dicts,
dict(k=v) calls and names defined earlier are allowed.

Times are seconds in the ORIGINAL recording. x/y/rects are pixels in the
1920x1080 master written by prep.py --crop (tile pixel -> master pixel:
x = (tile_x - col*640)*3, y = (tile_y - row*360)*3).
"""

# Pacing knobs (all optional; these are the defaults).
PACE = dict(read_wps=3.5, bullet_min=1.8, bullet_pad=0.6, max_speed=3.0, card_wps=4.5, card_min=3.5, lead=0.8)

# "edge:en-US-AvaNeural" sends the approved narration to Microsoft; "say:Samantha" is offline.
VOICE = "edge:en-US-AvaNeural"
RATE = "+15%"                 # [+-]NN%

# Spoken form -> written form, for captions.vtt.
SPOKEN_TO_WRITTEN = {"C G 22": "CG 22", "support at example dot com": "support@example.com"}

# Colour/font overrides, see reference/brand-defaults.md.
BRAND = {}

STEP1 = (1, "Create a new report")
STEP2 = (2, "Fill in the form")
STEP3 = (3, "Ask the assistant")
STEP4 = (4, "Review and export", "FINAL STEP")     # optional custom eyebrow

SCENES = [
    # ---- opening cards -------------------------------------------------
    dict(id="title", kind="card", card="title",
         eyebrow="Acme Reports", title="AI report builder",
         subtitle="From a plain-English request to a shareable PDF in under a minute",
         vo="Here is how to build a regional sales report just by describing what you need."),
    dict(id="value", kind="card", card="value",
         eyebrow="Why it matters", headline="Three things you get",
         items=[("No query language", "Describe the report in a sentence; the assistant does the rest."),
                ("Targets built in", "Every region is compared with its target automatically."),
                ("One-click export", "Share the finished report as a PDF straight from the page.")],
         vo="You skip the query language, you get target comparisons for free, and export is one click."),
    dict(id="note", kind="card", card="note",
         eyebrow="Before you start", badge="Beta", headline="The assistant is in beta",
         body="Generated numbers can be wrong. Check the flagged regions against your source data before you share.",
         vo="One caveat: the assistant is still in beta, so check its numbers before sharing."),

    # ---- steps ---------------------------------------------------------
    # A clip scene: src=(t0, t1) in the recording; bullets appear when the footage reaches their anchor.
    dict(id="s1", kind="clip", src=(6.0, 13.0), step=STEP1,
         vo="Start from the Reports page; the new report button sits in the top right corner.",
         bullets=[("Open 'Reports' in the sidebar", 6.8), ("Click '+ New report'", 11.2)],
         spots=[dict(rect=(1685, 15, 1885, 57), t=(10.8, 12.3), label="+ New report")],
         clicks=[((147, 182), 7.0), ((1785, 36), 12.0)]),
    dict(id="s2", kind="clip", src=(13.0, 19.5), step=STEP2,
         vo="A short, specific name makes the report easy to find later.",
         bullets=[("Type a name in 'Report name'", 13.4), ("Choose 'All regions' in 'Region set'", 16.4)],
         zoom=[(13.4, 1000, 300, 1.4)],                       # (t, cx, cy, z): eases in over 0.9 s ending at t
         spots=[dict(rect=(1135, 232, 1585, 282), t=(16.2, 17.2), label="Region set")],
         clicks=[((1335, 310), 17.3)]),
    dict(id="s3", kind="clip", src=(19.5, 31.2), step=STEP3,
         vo="Write the request the way you would say it to a colleague: what to summarise, and what to flag.",
         bullets=[("Describe the report in plain English", 20.2), ("Click 'Generate'", 29.8)],
         zoom=[(19.8, 1100, 420, 1.3), (29.5, 960, 540, 1.0)],
         prompt=("Summarise Q3 sales by region and flag any region below target.", 20.0, 29.0),
         clicks=[((1735, 460), 30.3)]),
    # A wait: fast=True plays it as fast as the bullets allow with a "Sped up Nx" badge. Same step -> panel keeps adding.
    dict(id="s4", kind="clip", src=(31.2, 52.0), step=STEP3, fast=True,
         vo="Generation takes about a minute while the data sources are queried.",
         bullets=[("Wait while the report is generated", 32.0)]),

    # ---- section card between use cases -------------------------------
    dict(id="part2", kind="card", card="section", done="Report generated", eyebrow="Part 2",
         title="Review and share", subtitle="Check what the assistant flagged, then export",
         vo="Now the second part: reviewing what came back, and sharing it."),

    dict(id="s5", kind="clip", src=(52.0, 66.0), step=STEP4,
         vo="Regions below target are flagged in red and summarised underneath the table.",
         bullets=[("Check the regions marked 'BELOW'", 53.5), ("Verify the numbers; the assistant is in beta", 60.8)],
         zoom=[(53.0, 1100, 740, 1.3)],
         spots=[dict(rect=(425, 880, 1797, 955), t=(60.8, 65.0), label="Flagged regions")]),
    dict(id="s6", kind="clip", src=(66.0, 76.0), step=STEP4,
         vo="The PDF lands in your downloads folder and keeps the flags and the summary line.",
         bullets=[("Click 'Export PDF'", 67.0), ("Find the PDF in your downloads", 72.0)],
         spots=[dict(rect=(1585, 520, 1810, 565), t=(66.6, 70.5), label="Export PDF")],
         clicks=[((1697, 542), 71.0)]),

    # ---- closing cards -------------------------------------------------
    dict(id="recap", kind="card", card="recap", eyebrow="Recap", headline="Four steps to a regional report",
         items=[("Steps 1-2", "Create and name", "New report, a clear name, all regions."),
                ("Step 3", "Ask in plain English", "Describe the summary and what to flag, then Generate."),
                ("Step 4", "Review and export", "Check the flagged regions and export the PDF.")],
         vo="That is the whole flow: create, ask, review, export."),
    dict(id="outro", kind="card", card="outro", headline="Try the report builder today",
         subtitle="Available to every Acme Reports workspace during the beta.",
         cta="Open Acme Reports", contact="support@example.com",
         vo="Try it in your workspace today, or reach out to support at example dot com to learn more."),
]
