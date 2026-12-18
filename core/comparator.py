"""O(n + m) comparison of two columns."""
from collections import Counter
from dataclasses import dataclass

from .normalizer import Options, normalize


@dataclass(frozen=True)
class Cell:
    row: int
    value: object
    error: str | None = None  # set for cells that cannot be compared


@dataclass
class Item:
    row: int
    value: object
    key: tuple | None
    status: str  # common | only | empty | invalid
    duplicate: bool = False


@dataclass
class Column:
    items: list[Item]
    counts: Counter

    def total(self, status: str) -> int:
        return sum(1 for i in self.items if i.status == status)

    @property
    def data_cells(self) -> int:
        return sum(self.counts.values())

    @property
    def duplicate_values(self) -> int:
        return sum(1 for n in self.counts.values() if n > 1)

    @property
    def duplicate_cells(self) -> int:
        return sum(n for n in self.counts.values() if n > 1)


@dataclass
class Result:
    a: Column
    b: Column

    @property
    def common(self) -> list:
        return [k for k in self.a.counts if k in self.b.counts]

    @property
    def only_a(self) -> list:
        return [k for k in self.a.counts if k not in self.b.counts]

    @property
    def only_b(self) -> list:
        return [k for k in self.b.counts if k not in self.a.counts]

    def summary(self) -> dict[str, int]:
        data = {
            "unique_common": len(self.common),
            "unique_only_a": len(self.only_a),
            "unique_only_b": len(self.only_b),
        }
        for name, col in (("a", self.a), ("b", self.b)):
            data.update({
                f"data_cells_{name}": col.data_cells,
                f"matched_cells_{name}": col.total("common"),
                f"unmatched_cells_{name}": col.total("only"),
                f"duplicate_values_{name}": col.duplicate_values,
                f"duplicate_cells_{name}": col.duplicate_cells,
                f"empty_cells_{name}": col.total("empty"),
                f"invalid_cells_{name}": col.total("invalid"),
            })
        return data


def _prepare(cells, options: Options) -> Column:
    items = []
    for cell in cells:
        if cell.error:
            items.append(Item(cell.row, cell.error, None, "invalid"))
            continue
        key = normalize(cell.value, options)
        items.append(Item(cell.row, cell.value, key, "only" if key else "empty"))
    return Column(items, Counter(i.key for i in items if i.key))


def compare(cells_a, cells_b, options: Options = Options()) -> Result:
    a, b = _prepare(cells_a, options), _prepare(cells_b, options)
    for column, other in ((a, b), (b, a)):
        for item in column.items:
            if item.key:
                item.duplicate = column.counts[item.key] > 1
                if item.key in other.counts:
                    item.status = "common"
    return Result(a, b)
