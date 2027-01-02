#!/usr/bin/env python3
# Writes the .lyr cases: text.table.aligned and markdown over rows of several shapes.
import pathlib
d = pathlib.Path(__file__).parent
T = '''// {what}
let env.core.(
  effect.(fail, state),
  failure.(oom),
  mem.(alloc, ref),
  num.(u32, u64),
  text.(str, string),
)
let env.std.(list, list.(cons, list, nil), text.table)

let row : u32 -> list string / alloc, fail oom :=
  | _ -> {row}

let rows : u32 -> list (list string) -> list (list string) / alloc, fail oom :=
  | 0 made -> made
  | n made -> rows (n - 1) (cons (row n, made))

let once : () -> string / {effects} :=
  | () -> {call}

let turns : u32 -> u64 -> u64 / {effects} :=
  | 0 sum -> sum
  | n sum -> turns (n - 1) (sum * 31 + u64 (str.len (string.view (once ()))))

let main :=
  | () -> "${{turns {turns} 0}} ${{once ()}}"
'''
# Turns chosen for about 150 ms a run (native arm64, each turn builds the rows again).
TURNS = {'plain-2x': 4400, 'plain-8x': 2400, 'plain-long': 2200, 'plain-wide-chars': 740, 'empty-cells': 3000, 'multi-line': 1000, 'final-lf': 1800, 'crlf-lone-cr': 2000, 'markdown-plain': 3600}

def cells(width, body):
    out = "nil"
    for i in reversed(range(width)):
        out = f"cons ({body(i)}, {out})"
    return out
def case(name, what, width, body, nrows, turns, fn="aligned"):
    turns = TURNS[name]
    grid = f"(rows {nrows} nil)"
    call = (f'table.aligned " | " (cons (table.left, cons (table.right, cons (table.middle, nil)))) {grid}' if fn == "aligned"
            else f'table.markdown (cons (table.left, cons (table.right, cons (table.middle, nil)))) {grid}')
    (d / f"{name}.lyr").write_text(T.format(effects="alloc, fail oom" if fn == "aligned" else "alloc, state, fail oom", 
        what=what, row=cells(width, body), turns=turns, call=call))
case("plain-2x", "aligned, 2 short cells per row", 2, lambda i: ['"a"', '"100"'][i], 300, 35)
case("plain-8x", "aligned, 8 short cells per row", 8, lambda i: f'"c{i}"', 200, 40)
case("plain-long", "aligned, 3 cells of 48 bytes", 3, lambda i: '"' + "abcdefghij" * 4 + "abcdefgh" + '"', 200, 40)
case("plain-wide-chars", "aligned, cells with wide characters", 3, lambda i: '"\u6771\u4eac\u90fd\u306e\u5929\u6c17"', 200, 22)
case("empty-cells", "aligned, empty and one-byte cells", 4, lambda i: ['""', '"x"', '""', '"yy"'][i], 300, 60)
case("multi-line", "aligned, each row has a cell of three lines", 3,
     lambda i: ['"one"', '"a\\nbb\\nccc"', '"end"'][i], 200, 32)
case("final-lf", "aligned, cells that end in a line feed", 3, lambda i: '"word\\n"', 300, 28)
case("crlf-lone-cr", "aligned, cells with CR LF and a lone CR", 3,
     lambda i: ['"a\\r\\nb"', '"c\\rd"', '"e"'][i], 200, 40)
case("markdown-plain", "markdown, short cells (not the changed path)", 3, lambda i: f'"m{i}"', 200, 40, "markdown")
