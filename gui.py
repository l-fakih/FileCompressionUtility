"""
Huffman tree visualizer (Tkinter, comes with Python: nothing to install).

Shows the Huffman tree being built step by step: the min-heap gives the two
smallest trees, they are joined under a new parent, and so on until one tree
is left. Then it walks the paths from the top to show each byte's code.

How it works:
  1. record_steps() runs huffman.build_tree_steps() (the real algorithm) and
     saves a "snapshot" of the forest after every step.
  2. The window plays the snapshots like a slideshow, sliding the nodes
     smoothly from one snapshot to the next. Back / Next / Play / Speed
     move through the list.

Used by:   python huffman.py compress notes.txt notes.huf --show
Or alone:  python gui.py notes.txt
"""

import sys
import tkinter as tk

import huffman

# ---------------------------------------------------------------------------
# Colours and fonts
# ---------------------------------------------------------------------------
BG = "#ffffff"
INK = "#0b0b0b"
MUTED = "#52514e"
EDGE = "#a3a29c"
ACCENT = "#1c5cab"           # normal outline, edge labels, path highlight
LEAF_FILL = "#e8f0fb"         # leaves (bytes)
NODE_FILL = "#ffffff"         # joined nodes
PICK_FILL, PICK_LINE = "#fde0d2", "#eb6834"   # the two smallest, just picked
NEW_FILL, NEW_LINE = "#d3f2e4", "#12935f"     # the new parent, just made
FONT = "Segoe UI"
MONO = "Consolas"

MAX_CODE_WALKS = 8  # how many leaves get their own "follow the path" step
MIN_SPACING = 46    # pixels between neighbouring leaves, at least
MIN_LEVEL = 56      # pixels between tree levels, at least


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def symbol_label(byte):
    """How to show a byte value on a node: 'a', 'sp' for space, '\\n', or hex."""
    if byte == 32:
        return "sp"
    if byte == 10:
        return "\\n"
    if byte == 13:
        return "\\r"
    if byte == 9:
        return "\\t"
    if 33 <= byte <= 126:
        return chr(byte)
    return f"{byte:02X}"


def describe(node):
    if node.is_leaf():
        return f"'{symbol_label(node.symbol)}' ({node.freq})"
    return f"the tree worth {node.freq}"


def walk(node):
    """Every node of a tree, parents before children."""
    yield node
    if not node.is_leaf():
        yield from walk(node.left)
        yield from walk(node.right)


def path_to(root, code):
    """The nodes from the root down to a leaf, following a code like '01'."""
    nodes = [root]
    if root.is_leaf():
        return nodes
    for bit in code:
        nodes.append(nodes[-1].left if bit == "0" else nodes[-1].right)
    return nodes


def snapshot(forest, caption, phase, pick=(), new=None, path=(), codes=None):
    return {"forest": forest, "caption": caption, "phase": phase,
            "pick": pick, "new": new, "path": path, "codes": codes or {}}


# ---------------------------------------------------------------------------
# 1. Record the steps of the real algorithm
# ---------------------------------------------------------------------------
def record_steps(freq):
    snaps = []
    merges = len(freq) - 1
    merge_no = 0
    phase = "Building the tree (min-heap)"

    for step in huffman.build_tree_steps(freq):
        kind = step[0]
        if kind == "start":
            snaps.append(snapshot(
                step[1], phase=phase,
                caption=f"We counted {len(freq)} different bytes. Each one starts as its own one-node "
                        f"tree, ordered by count: smallest on the left."))
        elif kind == "pick":
            _, left, right, forest = step
            merge_no += 1
            snaps.append(snapshot(
                forest, phase=f"{phase}: merge {merge_no} of {merges}", pick=(left, right),
                caption=f"The min-heap gives us the two smallest trees: {describe(left)} "
                        f"and {describe(right)}."))
        elif kind == "merge":
            _, parent, forest = step
            snaps.append(snapshot(
                forest, phase=f"{phase}: merge {merge_no} of {merges}", new=parent,
                caption=f"Join them under a new node: {parent.left.freq} + {parent.right.freq} = "
                        f"{parent.freq}. Left edge = 0, right edge = 1. It goes back into the heap."))
        elif kind == "done":
            root = step[1]
            snaps.append(snapshot(
                [root], phase="Tree complete",
                caption="Only one tree is left: this is the Huffman tree. The most common bytes "
                        "ended up closest to the top."))

    # Walk the paths to show the codes, most common bytes first.
    codes = huffman.build_codes(root)
    leaves = sorted((n for n in walk(root) if n.is_leaf()), key=lambda n: (-n.freq, n.symbol))
    shown = {}
    for leaf in leaves[:MAX_CODE_WALKS]:
        code = codes[leaf.symbol]
        shown[leaf.symbol] = code
        if root.is_leaf():  # a file with only one distinct byte: the tree has no edges
            caption = f"{describe(leaf)} is the only byte, so it simply gets the code 0."
        else:
            steps = " then ".join("left (0)" if b == "0" else "right (1)" for b in code)
            caption = f"{describe(leaf)}: start at the top and go {steps}. Its code is {code}."
        snaps.append(snapshot([root], phase="Reading the codes", path=path_to(root, code),
                              codes=dict(shown), caption=caption))
    if len(leaves) > MAX_CODE_WALKS:
        caption_rest = f" (and {len(leaves) - MAX_CODE_WALKS} more, the same way)"
    else:
        caption_rest = ""
    snaps.append(snapshot(
        [root], phase="Done", codes=codes,
        caption=f"Every byte now has a code{caption_rest}. Common bytes have short codes, rare "
                f"bytes long ones. Close this window to continue."))
    return snaps


# ---------------------------------------------------------------------------
# 2. Work out where every node goes on the canvas
# ---------------------------------------------------------------------------
def layout(forest, width, height):
    """
    y = depth (root at the top). x: leaves get evenly spaced slots from left to
    right, and each parent sits halfway between its two children.
    Returns ({id(node): (x, y)}, node radius, (drawing width, drawing height)).
    """
    order, depth_of = [], {}

    def visit(node, depth):
        depth_of[id(node)] = depth
        if node.is_leaf():
            order.append(node)
        else:
            visit(node.left, depth + 1)
            visit(node.right, depth + 1)

    for tree in forest:
        visit(tree, 0)

    max_depth = max(depth_of.values())
    side, top, bottom = 30, 40, 70
    # Never squeeze nodes closer than this: a big tree gets wider/taller and you scroll instead.
    width = max(width, 2 * side + len(order) * MIN_SPACING)
    height = max(height, top + bottom + max_depth * MIN_LEVEL)
    spacing = (width - 2 * side) / max(len(order), 1)
    level = (height - top - bottom) / max(max_depth, 1)
    level = min(level, 110)
    radius = max(12, min(26, spacing * 0.36, level * 0.3))

    pos = {}
    for i, leaf in enumerate(order):
        pos[id(leaf)] = (side + (i + 0.5) * spacing, top + depth_of[id(leaf)] * level)

    def place(node):
        if not node.is_leaf():
            place(node.left)
            place(node.right)
            x = (pos[id(node.left)][0] + pos[id(node.right)][0]) / 2
            pos[id(node)] = (x, top + depth_of[id(node)] * level)

    for tree in forest:
        place(tree)
    return pos, radius, (width, height)


# ---------------------------------------------------------------------------
# 3. The window
# ---------------------------------------------------------------------------
class TreeViewer:
    def __init__(self, root, snaps, title):
        self.root = root
        self.snaps = snaps
        self.index = 0
        self.playing = False
        self.play_job = None
        self.anim_job = None
        self.current_pos = {}
        self.radius = 20

        root.title(f"Huffman tree  -  {title}")
        root.configure(bg=BG)
        root.geometry("1180x720")
        root.minsize(760, 480)
        try:
            root.state("zoomed")  # open maximized on Windows: more room for the tree
        except tk.TclError:
            pass

        # Top: phase and step counter, then the caption.
        top = tk.Frame(root, bg=BG)
        top.pack(fill="x", padx=24, pady=(16, 4))
        self.phase_label = tk.Label(top, font=(FONT, 11, "bold"), fg=ACCENT, bg=BG, anchor="w")
        self.phase_label.pack(side="left")
        self.step_label = tk.Label(top, font=(FONT, 10), fg=MUTED, bg=BG, anchor="e")
        self.step_label.pack(side="right")
        self.caption = tk.Label(root, font=(FONT, 14), fg=INK, bg=BG, anchor="w", justify="left",
                                wraplength=1100, height=2)
        self.caption.pack(fill="x", padx=24)

        # Bottom: codes so far, then the controls.
        controls = tk.Frame(root, bg=BG)
        controls.pack(side="bottom", fill="x", padx=24, pady=(4, 16))
        self.codes_label = tk.Label(root, font=(MONO, 11), fg=MUTED, bg=BG, anchor="w", justify="left",
                                    wraplength=1100)
        self.codes_label.pack(side="bottom", fill="x", padx=24)

        button = dict(font=(FONT, 11), relief="flat", bg="#eef1f5", activebackground="#dfe5ee",
                      padx=14, pady=5, cursor="hand2")
        tk.Button(controls, text="<  Back", command=self.back, **button).pack(side="left")
        self.play_button = tk.Button(controls, text="Play", width=8, command=self.toggle_play,
                                     **button)
        self.play_button.pack(side="left", padx=8)
        tk.Button(controls, text="Next  >", command=self.next, **button).pack(side="left")
        tk.Button(controls, text="Restart", command=self.restart, **button).pack(side="left", padx=8)
        tk.Label(controls, text="Speed", font=(FONT, 10), fg=MUTED, bg=BG).pack(side="left", padx=(18, 4))
        # Slider value = seconds per step (left = slow, right = fast feels natural, so we flip it).
        self.speed = tk.Scale(controls, from_=3.0, to=0.3, resolution=0.1, orient="horizontal",
                              length=170, showvalue=False, bg=BG, highlightthickness=0)
        self.speed.set(1.4)
        self.speed.pack(side="left")
        tk.Button(controls, text="Close and continue", command=root.destroy,
                  **button).pack(side="right")

        # Middle: the tree, with scrollbars for trees too big to fit.
        middle = tk.Frame(root, bg=BG)
        middle.pack(fill="both", expand=True, padx=8)
        self.canvas = tk.Canvas(middle, bg=BG, highlightthickness=0)
        xbar = tk.Scrollbar(middle, orient="horizontal", command=self.canvas.xview)
        ybar = tk.Scrollbar(middle, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(xscrollcommand=xbar.set, yscrollcommand=ybar.set)
        xbar.pack(side="bottom", fill="x")
        ybar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda e: self.go(self.index, animate=False))
        self.canvas.bind_all("<MouseWheel>", lambda e: self.canvas.yview_scroll(-e.delta // 120, "units"))
        self.canvas.bind_all("<Shift-MouseWheel>",
                             lambda e: self.canvas.xview_scroll(-e.delta // 120, "units"))

        root.bind("<Right>", lambda e: self.next())
        root.bind("<Left>", lambda e: self.back())
        root.bind("<space>", lambda e: self.toggle_play())

        root.after(700, self.toggle_play)  # start playing on its own

    # ---- moving through the steps -------------------------------------------------
    def next(self):
        self.go(self.index + 1)

    def back(self):
        self.go(self.index - 1)

    def restart(self):
        self.go(0, animate=False)

    def toggle_play(self):
        self.playing = not self.playing
        self.play_button.config(text="Pause" if self.playing else "Play")
        if self.playing:
            if self.index == len(self.snaps) - 1:
                self.go(0, animate=False)
            self.schedule_tick()
        elif self.play_job:
            self.root.after_cancel(self.play_job)
            self.play_job = None

    def schedule_tick(self):
        self.play_job = self.root.after(int(self.speed.get() * 1000), self.tick)

    def tick(self):
        self.play_job = None
        if not self.playing:
            return
        if self.index < len(self.snaps) - 1:
            self.go(self.index + 1)
            self.schedule_tick()
        else:
            self.toggle_play()  # reached the end: stop

    def go(self, index, animate=True):
        index = max(0, min(index, len(self.snaps) - 1))
        if self.anim_job:
            self.root.after_cancel(self.anim_job)
            self.anim_job = None
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        if width < 50:  # window not on screen yet
            return
        self.index = index
        snap = self.snaps[index]
        target, self.radius, size = layout(snap["forest"], width, height)
        self.canvas.configure(scrollregion=(0, 0, *size))
        self.follow(snap, target, size, width, height)
        self.update_text(snap)

        old = self.current_pos
        if not animate or not old:
            self.draw(snap, target)
            return

        frames = 14
        duration = min(450, self.speed.get() * 1000 * 0.45)

        def frame(k):
            t = k / frames
            t = t * t * (3 - 2 * t)  # ease in and out
            pos = {}
            for nid, (x2, y2) in target.items():
                x1, y1 = old.get(nid, (x2, y2))  # brand-new nodes simply appear in place
                pos[nid] = (x1 + (x2 - x1) * t, y1 + (y2 - y1) * t)
            self.draw(snap, pos)
            if k < frames:
                self.anim_job = self.root.after(int(duration / frames), frame, k + 1)
            else:
                self.anim_job = None

        frame(1)

    def follow(self, snap, pos, size, width, height):
        """On a tree too big for the window, scroll so the nodes this step is about are visible."""
        focus = list(snap["pick"]) or ([snap["new"]] if snap["new"] is not None else []) or list(snap["path"])
        if not focus:
            focus = snap["forest"][:1]  # e.g. the finished tree: show its top
        xs = [pos[id(n)][0] for n in focus]
        ys = [pos[id(n)][1] for n in focus]
        if size[0] > width:
            x = (min(xs) + max(xs)) / 2 - width / 2
            self.canvas.xview_moveto(max(0, x) / size[0])
        if size[1] > height:
            y = max(ys) - height * 0.6 if snap["path"] else min(ys) - 40
            self.canvas.yview_moveto(max(0, y) / size[1])

    # ---- drawing ------------------------------------------------------------------------
    def update_text(self, snap):
        self.phase_label.config(text=snap["phase"])
        self.step_label.config(text=f"Step {self.index + 1} of {len(self.snaps)}")
        self.caption.config(text=snap["caption"], wraplength=max(400, self.root.winfo_width() - 60))
        codes = snap["codes"]
        if codes:
            items = sorted(codes.items(), key=lambda kv: (len(kv[1]), kv[0]))
            text = "Codes:   " + "    ".join(f"{symbol_label(s)} = {c}" for s, c in items[:14])
            if len(items) > 14:
                text += f"    ... +{len(items) - 14} more (codes are also shown under each leaf)"
        else:
            text = " "
        self.codes_label.config(text=text, wraplength=max(400, self.root.winfo_width() - 60))

    def draw(self, snap, pos):
        self.current_pos = pos
        c = self.canvas
        c.delete("all")
        r = self.radius
        on_path = {id(n) for n in snap["path"]}
        picked = {id(n) for n in snap["pick"]}
        new = id(snap["new"]) if snap["new"] is not None else None
        label_size = max(8, int(r * 0.62))
        small = max(7, int(r * 0.45))

        # Edges first, so nodes are drawn on top of them.
        for tree in snap["forest"]:
            for node in walk(tree):
                if node.is_leaf():
                    continue
                x1, y1 = pos[id(node)]
                for child, bit in ((node.left, "0"), (node.right, "1")):
                    x2, y2 = pos[id(child)]
                    lit = id(node) in on_path and id(child) in on_path
                    c.create_line(x1, y1, x2, y2, fill=ACCENT if lit else EDGE, width=4 if lit else 2)
                    dx = -1 if bit == "0" else 1
                    c.create_text((x1 + x2) / 2 + dx * (r * 0.55 + 4), (y1 + y2) / 2 - 4, text=bit,
                                  fill=ACCENT, font=(FONT, max(8, int(r * 0.5)), "bold"))

        # Nodes.
        for tree in snap["forest"]:
            for node in walk(tree):
                x, y = pos[id(node)]
                fill = LEAF_FILL if node.is_leaf() else NODE_FILL
                line, width = ACCENT, 2
                if id(node) in picked:
                    fill, line, width = PICK_FILL, PICK_LINE, 3
                elif id(node) == new:
                    fill, line, width = NEW_FILL, NEW_LINE, 3
                elif id(node) in on_path:
                    line, width = ACCENT, 4
                c.create_oval(x - r, y - r, x + r, y + r, fill=fill, outline=line, width=width)
                if node.is_leaf():
                    # The byte inside the circle, its count just below, its code (once known) below that.
                    c.create_text(x, y, text=symbol_label(node.symbol),
                                  font=(FONT, label_size, "bold"), fill=INK)
                    c.create_text(x, y + r + 11, text=f"×{node.freq}", font=(FONT, small + 1), fill=MUTED)
                    code = snap["codes"].get(node.symbol)
                    if code is not None:
                        c.create_text(x, y + r + 11 + (small + 1) * 1.9, text=code,
                                      font=(MONO, small + 1, "bold"), fill=ACCENT)
                else:
                    c.create_text(x, y, text=str(node.freq), font=(FONT, label_size), fill=INK)


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------
def show_tree(freq, title="Huffman tree"):
    """Open the window and play the tree being built. Returns when the window is closed."""
    if not freq:
        print("(Empty file: there is no tree to show.)")
        return
    window = tk.Tk()
    TreeViewer(window, record_steps(freq), title)
    window.mainloop()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python gui.py <file>")
        sys.exit(1)
    with open(sys.argv[1], "rb") as f:
        show_tree(huffman.count_frequencies(f.read()), sys.argv[1])
