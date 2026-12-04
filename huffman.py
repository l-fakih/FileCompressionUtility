"""
Huffman file compressor / decompressor.

Usage:
    python huffman.py compress   input.txt   output.huf
    python huffman.py decompress output.huf  restored.txt

Add --show to open a window that animates the Huffman tree being built:
    python huffman.py compress   input.txt   output.huf   --show
    python huffman.py decompress output.huf  restored.txt --show
"""

import heapq
import sys

import integrity  # parity byte + checksum (error detection)

MAGIC = b"HUF"  # first 3 bytes of every compressed file, so we can recognise it


# ---------------------------------------------------------------------------
# STEP 1: Count how often each byte appears
# ---------------------------------------------------------------------------
def count_frequencies(data):
    """Return a dict {byte_value: count}. Example for b"aab": {97: 2, 98: 1}"""
    freq = {}
    for byte in data:
        freq[byte] = freq.get(byte, 0) + 1
    return freq


# ---------------------------------------------------------------------------
# STEP 2: Build the Huffman tree
# ---------------------------------------------------------------------------
class Node:
    def __init__(self, freq, symbol=None, left=None, right=None):
        self.freq = freq      # how many times this symbol (or subtree) appears
        self.symbol = symbol  # the byte value; None for internal nodes
        self.left = left      # child on the "0" side
        self.right = right    # child on the "1" side

    def is_leaf(self):
        return self.symbol is not None


def build_tree_steps(freq):
    """
    Build the Huffman tree, reporting ("yielding") each step as it happens.
    The GUI uses these steps to animate the tree; build_tree() below just
    runs them silently. Either way it is the SAME algorithm, written once.

    Repeatedly take the TWO least frequent nodes and join them under a new
    parent, until only one node (the root) is left.
    A min-heap (priority queue) gives us the smallest node quickly.

    Steps reported:
        ("start", forest)              every byte starts as its own one-node tree
        ("pick",  left, right, forest) the two smallest trees were found
        ("merge", parent, forest)      they were joined under a new parent
        ("done",  root)                one tree is left: the Huffman tree
    'forest' is the list of trees in the heap, smallest first.
    """
    heap = []
    order = 0  # tie-breaker so equal frequencies always come out in the same order
    for symbol in sorted(freq):
        heapq.heappush(heap, (freq[symbol], order, Node(freq[symbol], symbol)))
        order += 1
    yield ("start", forest_of(heap))

    while len(heap) > 1:
        before = forest_of(heap)
        f1, _, left = heapq.heappop(heap)   # smallest
        f2, _, right = heapq.heappop(heap)  # second smallest
        yield ("pick", left, right, before)
        parent = Node(f1 + f2, left=left, right=right)
        heapq.heappush(heap, (parent.freq, order, parent))
        order += 1
        yield ("merge", parent, forest_of(heap))

    yield ("done", heap[0][2])  # the root


def forest_of(heap):
    """The trees currently in the heap, smallest first (for showing them in order)."""
    return [node for _, _, node in sorted(heap, key=lambda item: item[:2])]


def build_tree(freq):
    """Build the tree without showing anything: run every step and keep the root."""
    for step in build_tree_steps(freq):
        pass
    return step[1]  # the last step is ("done", root)


# ---------------------------------------------------------------------------
# STEP 3: Walk the tree to give each byte its code (left = 0, right = 1)
# ---------------------------------------------------------------------------
def build_codes(node, prefix="", codes=None):
    if codes is None:
        codes = {}
    if node.is_leaf():
        # Special case: a file with only one distinct byte, e.g. "aaaa".
        codes[node.symbol] = prefix or "0"
    else:
        build_codes(node.left, prefix + "0", codes)
        build_codes(node.right, prefix + "1", codes)
    return codes


# ---------------------------------------------------------------------------
# STEP 4: Bit helpers (turn a string of '0'/'1' into real bytes and back)
# ---------------------------------------------------------------------------
def bits_to_bytes(bits):
    """'0100000101' -> bytes. Pads the end with 0s to fill the last byte."""
    padding = (8 - len(bits) % 8) % 8
    bits += "0" * padding
    out = bytearray()
    for i in range(0, len(bits), 8):
        out.append(int(bits[i:i + 8], 2))  # '01000001' -> 65
    return bytes(out), padding


def bytes_to_bits(data):
    """bytes -> '0100000101...' (8 characters per byte)."""
    return "".join(format(byte, "08b") for byte in data)  # 65 -> '01000001'


# ---------------------------------------------------------------------------
# COMPRESS
# ---------------------------------------------------------------------------
def compress(input_path, output_path):
    with open(input_path, "rb") as f:  # "rb" = read raw bytes, works for any file
        data = f.read()

    freq = count_frequencies(data)

    with open(output_path, "wb") as out:
        out.write(MAGIC)
        out.write(integrity.make_check(data))  # 5 bytes: parity + checksum of the original
        # Header: the frequency table, so the decompressor can rebuild the same tree.
        out.write(len(freq).to_bytes(2, "big"))          # number of distinct bytes (0-256)
        for symbol in sorted(freq):
            out.write(bytes([symbol]))                    # 1 byte: the symbol
            out.write(freq[symbol].to_bytes(4, "big"))    # 4 bytes: its count

        if not data:  # empty file: header only
            out.write(bytes([0]))
            return

        codes = build_codes(build_tree(freq))
        bits = "".join(codes[byte] for byte in data)
        packed, padding = bits_to_bytes(bits)

        out.write(bytes([padding]))  # how many fake 0s we added at the end
        out.write(packed)


# ---------------------------------------------------------------------------
# DECOMPRESS
# ---------------------------------------------------------------------------
def decompress(input_path, output_path):
    with open(input_path, "rb") as f:
        data = f.read()

    if data[:3] != MAGIC:
        raise ValueError("Not a .huf file")
    stored_check = data[3:3 + integrity.CHECK_SIZE]

    try:
        out = decode(data[3 + integrity.CHECK_SIZE:])
    except (IndexError, ValueError):
        # A damaged header can make us read past the end of the file.
        raise ValueError("File is corrupted: could not decode it")

    integrity.verify(out, stored_check)  # stops here if the data was damaged

    with open(output_path, "wb") as f:
        f.write(out)


def read_header(data):
    """Read the frequency table and padding count. Returns (freq, padding, where the bits start)."""
    pos = 0
    count = int.from_bytes(data[pos:pos + 2], "big")
    pos += 2
    freq = {}
    for _ in range(count):
        symbol = data[pos]
        freq[symbol] = int.from_bytes(data[pos + 1:pos + 5], "big")
        pos += 5

    padding = data[pos]
    pos += 1
    return freq, padding, pos


def decode(data):
    """Turn the part after the check bytes back into the original bytes."""
    freq, padding, pos = read_header(data)

    if not freq:  # it was an empty file
        return b""

    root = build_tree(freq)  # same table + same rules = exactly the same tree
    total = sum(freq.values())  # how many bytes the original file had

    bits = bytes_to_bits(data[pos:])
    if padding:
        bits = bits[:-padding]

    out = bytearray()
    if root.is_leaf():  # only one distinct byte in the original file
        out.extend([root.symbol] * total)
    else:
        node = root
        for bit in bits:
            node = node.left if bit == "0" else node.right  # walk down the tree
            if node.is_leaf():                              # reached a symbol
                out.append(node.symbol)
                node = root                                 # start again from the top

    return bytes(out)


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import os

    args = sys.argv[1:]
    show = "--show" in args
    if show:
        args.remove("--show")
    if len(args) != 3 or args[0] not in ("compress", "decompress"):
        print(__doc__)
        sys.exit(1)

    mode, src, dst = args

    if show:
        import gui  # only needed for --show, so the normal command never loads Tkinter

        with open(src, "rb") as f:
            data = f.read()
        if mode == "compress":
            gui.show_tree(count_frequencies(data), f"compressing {os.path.basename(src)}")
        else:
            if data[:3] != MAGIC:
                raise ValueError("Not a .huf file")
            freq, _, _ = read_header(data[3 + integrity.CHECK_SIZE:])
            gui.show_tree(freq, f"rebuilt from {os.path.basename(src)} to decompress it")

    if mode == "compress":
        compress(src, dst)
    else:
        decompress(src, dst)

    before, after = os.path.getsize(src), os.path.getsize(dst)
    print(f"{mode}: {before} bytes -> {after} bytes")
    if mode == "compress" and before:
        print(f"Compressed size is {after / before:.1%} of the original")
