"""Format rows as a plain aligned text table."""
import shutil


def format_table(rows, columns, max_width=None, headers=True):
    """rows: list of dicts; columns: list of (key, header) pairs. Returns lines.
    With headers=False, only the aligned data rows are returned."""
    if not rows:
        return ["  (none)"]
    max_width = max_width or max(60, shutil.get_terminal_size((160, 40)).columns // 2)
    cells = [[str(r.get(k) or "") for k, _ in columns] for r in rows]
    cells = [[c if len(c) <= max_width else c[: max_width - 1] + "…" for c in row] for row in cells]
    names = [h for _, h in columns]
    widths = [max(len(h) if headers else 0, *(len(row[i]) for row in cells))
              for i, h in enumerate(names)]
    line = lambda vals: "  " + "  ".join(v.ljust(w) for v, w in zip(vals, widths)).rstrip()
    head = [line(names), "  " + "  ".join("-" * w for w in widths)] if headers else []
    return head + [line(row) for row in cells]


def print_table(rows, columns, max_width=None, headers=True):
    print("\n".join(format_table(rows, columns, max_width, headers)))
