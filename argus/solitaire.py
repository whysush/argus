"""Play Klondike in AisleRiot. Pixels give the layout, the vision model names each card once, and fixed rules pick the move.
After every move the board is read again, and only a move that shows on the board counts as valid."""
from __future__ import annotations

import base64
import io
import json
import re
import subprocess
import time
from dataclasses import dataclass, field
from typing import Any, NamedTuple, TYPE_CHECKING

if TYPE_CHECKING:
    from argus.hands import Hands
    from argus.session import Session

RANKS = ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"]
SUITS = {"hearts": "♥", "diamonds": "♦", "clubs": "♣", "spades": "♠"}
COLUMNS = 7


class BoardError(RuntimeError):
    """The board could not be read."""


class Card(NamedTuple):
    rank: int  # 1 is the ace, 13 is the king.
    suit: str

    @property
    def red(self) -> bool:
        return self.suit in ("hearts", "diamonds")

    def __str__(self) -> str:
        return RANKS[self.rank - 1] + SUITS[self.suit]


class Move(NamedTuple):
    kind: str          # "foundation", "tableau" or "deal"
    source: int        # Column 0 to 6, or -1 for the waste.
    index: int = 0     # Position of the moved card in its column.
    target: int = 0    # Column 0 to 6, or foundation 0 to 3.


@dataclass
class Board:
    """`columns` holds None for a face-down card. Positions are in screen pixels."""
    columns: list[list[Card | None]]
    foundations: list[Card | None]
    waste: Card | None
    stock: bool
    tops: list[list[int]] = field(default_factory=list, compare=False)
    lefts: list[int] = field(default_factory=list, compare=False)
    row: int = field(default=0, compare=False)      # Top of the stock row.
    tableau: int = field(default=0, compare=False)  # Top of the seven columns.
    size: tuple[int, int] = field(default=(0, 0), compare=False)
    waste_left: int = field(default=0, compare=False)  # The playable card of the waste. It lies further right in a fan of three.

    def slot(self, number: int) -> tuple[int, int]:
        """Top left corner of a place in the stock row: 0 stock, 1 waste, 3 to 6 foundations."""
        return self.waste_left if number == 1 and self.waste_left else self.lefts[number], self.row


# ---- rules --------------------------------------------------------------------------------------------------------
def fits_foundation(card: Card, board: Board) -> int | None:
    """The foundation that takes this card, or None."""
    for number, top in enumerate(board.foundations):
        if top is None and card.rank == 1 or top is not None and top.suit == card.suit and card.rank == top.rank + 1:
            return number
    return None


def fits_column(card: Card, column: list[Card | None]) -> bool:
    if not column:
        return card.rank == 13
    last = column[-1]
    return last is not None and last.red != card.red and last.rank == card.rank + 1


def is_safe(card: Card, board: Board) -> bool:
    """A card may leave early when no card of the other colour can still need it in a column."""
    other = [top.rank for top in board.foundations if top and top.red != card.red]
    return card.rank <= 2 or card.rank <= (min(other) if len(other) == 2 else 0) + 2


def choose_move(board: Board) -> Move | None:
    """The most useful legal move, or None when only dealing is left."""
    ends = [(number, len(column) - 1, column[-1]) for number, column in enumerate(board.columns) if column and column[-1]]
    if board.waste:
        ends.append((-1, 0, board.waste))
    to_foundation = [(card, Move("foundation", number, index, place)) for number, index, card in ends
                     if card and (place := fits_foundation(card, board)) is not None]
    for card, move in to_foundation:
        if is_safe(card, board):
            return move
    # Uncover a face-down card. The column with the most face-down cards comes first.
    runs = []
    for number, column in enumerate(board.columns):
        hidden = sum(card is None for card in column)
        if hidden < len(column):
            runs.append((hidden, number, column[hidden]))
    kings = [card for hidden, _, card in runs if hidden and card and card.rank == 13]
    king_waits = bool(kings) or bool(board.waste and board.waste.rank == 13)
    for hidden, number, card in sorted(runs, key=lambda run: -run[0]):
        for target, column in enumerate(board.columns):
            if target == number or not card or not fits_column(card, column):
                continue
            if hidden or (column and king_waits and all(board.columns)):
                return Move("tableau", number, hidden, target)
    # Move part of a run when that frees a card for a foundation.
    for number, column in enumerate(board.columns):
        for index in range(1, len(column)):
            above, card = column[index - 1], column[index]
            if above and card and fits_foundation(above, board) is not None:
                for target, other in enumerate(board.columns):
                    if target != number and fits_column(card, other):
                        return Move("tableau", number, index, target)
    if board.waste:
        for target, column in enumerate(board.columns):
            if fits_column(board.waste, column):
                return Move("tableau", -1, 0, target)
    return to_foundation[0][1] if to_foundation else None


def expected(before: Board, move: Move) -> Board:
    """The board that the move must lead to. A card that gets turned over is still None here."""
    columns = [list(column) for column in before.columns]
    foundations, waste = list(before.foundations), before.waste
    if move.source < 0:
        moved = [before.waste]
        waste = None
    else:
        moved = columns[move.source][move.index:]
        del columns[move.source][move.index:]
    if move.kind == "foundation":
        foundations[move.target] = moved[0]
    else:
        columns[move.target] += moved
    return Board(columns, foundations, waste, before.stock)


def shows(before: Board, move: Move, after: Board) -> bool:
    """Whether `after` is exactly what the move must lead to. A rejected card springs back and fails this check."""
    want = expected(before, move)
    if move.source >= 0 and want.columns[move.source] and want.columns[move.source][-1] is None:
        turned = after.columns[move.source]
        if len(turned) != len(want.columns[move.source]) or turned[-1] is None:
            return False
        want.columns[move.source][-1] = turned[-1]
    if move.source < 0:
        want.waste = after.waste  # The card below it is not known in advance.
    return want == after


# ---- reading the board ---------------------------------------------------------------------------------------------
def groups(mask: Any) -> list[tuple[int, int]]:
    """Start and end of every run of True values."""
    found, start = [], None
    for position, value in enumerate([*mask, False]):
        if value and start is None:
            start = position
        elif not value and start is not None:
            found.append((start, position))
            start = None
    return found


class Reader:
    """Names cards with the vision model. Every card is asked about once, then recognised by its corner's pixels."""

    def __init__(self, session: "Session") -> None:
        self.session = session
        self.known: dict[Card, Any] = {}
        self.questions = 0

    def _ask(self, image: Any, question: str) -> Card:
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
        schema = {"type": "object", "required": ["rank", "suit"],
                  "properties": {"rank": {"enum": RANKS}, "suit": {"enum": list(SUITS)}}}
        self.questions += 1
        raw = self.session.client.complete(
            [{"role": "user", "content": question, "images": [base64.b64encode(buffer.getvalue()).decode()]}],
            schema=schema, max_tokens=40, temperature=0.0, stop=self.session.stop_token,
            timeout=self.session.cfg["limits"]["step_timeout"])
        try:
            answer = json.loads(raw)
            return Card(RANKS.index(answer["rank"]) + 1, answer["suit"])
        except (ValueError, KeyError) as error:
            raise BoardError("the model did not name the card") from error

    def name(self, image: Any, x: int, y: int, w: int, h: int, visible: int, hints: list[Card | None]) -> Card:
        """The card at this place. `visible` is how many pixel rows the next card leaves uncovered. `hints` are the cards
        that were here before or that should be here now. They decide only when the next card hides the suit symbol."""
        import numpy
        box = (x + round(w * .02), y + round(h * .015), x + round(w * .23), y + min(visible, round(h * .255)))
        corner = image.crop(box)
        pixels = numpy.asarray(corner, dtype=numpy.int16)
        close: dict[Card, float] = {}
        for card, seen in self.known.items():
            rows, wide = min(len(seen), len(pixels)) - 1, min(seen.shape[1], pixels.shape[1]) - 1
            for dx, dy in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):  # Columns can start between two pixels.
                a = seen[max(dy, 0):rows + min(dy, 0), max(dx, 0):wide + min(dx, 0)]
                b = pixels[max(-dy, 0):rows + min(-dy, 0), max(-dx, 0):wide + min(-dx, 0)]
                value = float(numpy.abs(a - b).mean())
                if value < 6:
                    close[card] = min(value, close.get(card, value))
        if close:
            likely = [card for card in hints if card in close] if visible < h * .24 else []
            return likely[0] if likely else min(close, key=lambda card: close[card])
        full = visible >= h
        card = self._ask(corner.resize((corner.width * 12, corner.height * 12), 3),
                         "This is the corner of a playing card: the rank above the suit symbol. Which card is it?")
        red = bool(((pixels[..., 0] > 180) & (pixels[..., 1] < 60)).any())
        if card in self.known or card.red != red:  # Two cards cannot be equal, and the colour must agree.
            if not full:
                raise BoardError(f"a card was read as {card}, which cannot be right")
            whole = image.crop((x, y, x + w, y + h))
            first_reading = card
            card = self._ask(whole.resize((whole.width * 3, whole.height * 3), 3), "Which playing card is this?")
            # A known card may look slightly different in a new place. Two equal readings settle that.
            if card.red != red or (card in self.known and card != first_reading):
                raise BoardError(f"a card was read as {card}, which cannot be right")
        if full:
            self.known[card] = pixels
        return card

    def read(self, image: Any, origin: tuple[int, int] = (0, 0), hints: tuple[Board, ...] = ()) -> Board:
        """Find the layout on the green cloth, then name the visible cards. `hints` are the boards before and after a move."""
        import numpy
        pixels = numpy.asarray(image, dtype=numpy.int16)
        red, green, blue = pixels[..., 0], pixels[..., 1], pixels[..., 2]
        cloth = (red < 12) & (green > 55) & (green < 95) & (blue < 30)
        rows = numpy.flatnonzero(cloth.mean(axis=1) > .08)
        if len(rows) < 100:
            raise BoardError("the card table is not visible")
        first, last = int(rows[0]), int(rows[-1]) + 1
        inside = numpy.flatnonzero(cloth[first:last].mean(axis=0) > .02)
        left, right = int(inside[0]), int(inside[-1]) + 1
        table = ~cloth[first:last, left:right]
        bands = [band for band in groups(table.mean(axis=1) > .05) if band[1] - band[0] > 40]
        if len(bands) < 2:
            raise BoardError("the two rows of cards were not found")
        row, tableau = first + bands[0][0], first + bands[1][0]
        lefts = [(a, b) for a, b in groups(table[bands[1][0] + 4:bands[1][0] + 60].mean(axis=0) > .5) if b - a > 30]
        if len(lefts) != COLUMNS:
            raise BoardError(f"{len(lefts)} columns were found instead of seven")
        w = max(b - a for a, b in lefts)
        # An empty place is drawn a few pixels smaller than a card, with the same centre.
        xs = [left + a - round((w - (b - a)) / 2) for a, b in lefts]
        dark = (red < 60) & (green < 60) & (blue < 60)

        def lines(x: int, top: int, bottom: int) -> list[int]:
            """Rows where a black card edge runs over the whole card."""
            part = dark[top:bottom, x + round(w * .08):x + round(w * .92)]
            return [top + a for a, _ in groups(part.mean(axis=1) > .97)]

        def face_up(x: int, y: int) -> bool:
            strip = pixels[y + 6:y + 14, x + round(w * .3):x + round(w * .7)]
            return not bool(((strip[..., 2] - strip[..., 0]) > 50).mean() > .3)

        edges = [line for x in (xs[0], xs[1], *xs[3:]) for line in [lines(x, row, tableau - 2)] if len(line) >= 2]
        if not edges:
            raise BoardError("no card was found in the top row")
        h = edges[0][-1] - edges[0][0] + 2

        # In games that deal three cards, the waste is a fan. Only the last card, at the right end, can be played.
        fan = numpy.flatnonzero((~cloth[row:row + h, xs[1]:xs[3] - 4]).mean(axis=0) > .5)
        waste_x = max(xs[1], xs[1] + int(fan[-1]) + 1 - w) if len(fan) else xs[1]

        def single(number: int) -> Card | None:
            x = waste_x if number == 1 else xs[number]
            found = lines(x, row, tableau - 2)
            if len(found) < 2 or not face_up(x, found[0]):
                return None
            return self.name(image, x, found[0], w, h, h, [])

        columns: list[list[Card | None]] = []
        tops: list[list[int]] = []
        for place, x in enumerate(xs):
            found = lines(x, tableau, last)
            # The last line is the lower edge of the last card, unless the table's lower border cuts that card off.
            if len(found) >= 2 and found[-1] - found[-2] > h * .7:
                found.pop()
            column: list[Card | None] = []
            for number, y in enumerate(found):
                visible = h if number == len(found) - 1 else found[number + 1] - y
                likely = [hint.columns[place][number] for hint in hints if number < len(hint.columns[place])]
                column.append(self.name(image, x, y, w, h, visible, likely) if face_up(x, y) else None)
            columns.append(column)
            tops.append([origin[1] + y for y in found])
        stock = len(lines(xs[0], row, tableau - 2)) >= 2
        foundations, waste = [single(number) for number in range(3, 7)], single(1)
        visible_cards = [card for card in [*sum(columns, []), *foundations, waste] if card]
        if len(visible_cards) != len(set(visible_cards)):
            raise BoardError("the same card was read twice")
        return Board(columns, foundations, waste, stock, tops,
                     [origin[0] + x for x in xs], origin[1] + row, origin[1] + tableau, (w, h), origin[0] + waste_x)


# ---- playing -------------------------------------------------------------------------------------------------------
class Table:
    """The AisleRiot window: screenshots, clicks and drags."""

    def __init__(self, hands: "Hands", reader: Reader) -> None:
        self.hands, self.reader = hands, reader
        self.window = self.find() or self.open()
        subprocess.run(["xdotool", "windowactivate", self.window], capture_output=True, timeout=5)
        hands.stop.wait(0.3)

    @staticmethod
    def find() -> str:
        out = subprocess.run(["xdotool", "search", "--onlyvisible", "--name", "^Klondike$"], capture_output=True, text=True)
        return (out.stdout.split() or [""])[0]

    def open(self) -> str:
        subprocess.Popen(["/usr/games/sol", "--variation=klondike"], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            self.hands.stop.wait(0.2)
            if window := self.find():
                self.hands.stop.wait(1.2)
                return window
        raise BoardError("AisleRiot did not open a Klondike game")

    def area(self) -> tuple[int, int, int, int]:
        out = subprocess.run(["xdotool", "getwindowgeometry", "--shell", self.window], capture_output=True, text=True).stdout
        found = dict(re.findall(r"^(X|Y|WIDTH|HEIGHT)=(-?\d+)$", out, re.M))
        if len(found) < 4:
            raise BoardError("the game window was closed")
        return int(found["X"]), int(found["Y"]), int(found["WIDTH"]), int(found["HEIGHT"])

    def image(self) -> tuple[Any, tuple[int, int]]:
        import mss
        from PIL import Image
        x, y, w, h = self.area()
        with mss.MSS() as shot:
            raw = shot.grab({"left": x, "top": y, "width": w, "height": h})
        return Image.frombytes("RGB", raw.size, raw.rgb), (x, y)

    def settled(self, *hints: Board) -> Board:
        """Read the board once the picture stays the same for a moment. A failed read is tried again twice."""
        x, y, w, _ = self.area()
        self.hands.move(x + w // 2, y + 6, 0.05)  # Keeps the pointer and its ARGUS tag away from the cards.
        problem: BoardError | None = None
        for _ in range(3):
            last, origin = self.image()
            for _ in range(20):
                self.hands.stop.wait(0.08)
                now, origin = self.image()
                same = now.crop((0, 60, now.width, now.height - 45)).tobytes() == \
                    last.crop((0, 60, last.width, last.height - 45)).tobytes()
                last = now
                if same:
                    break
            try:
                return self.reader.read(last, origin, hints)
            except BoardError as error:
                problem = error
                self.hands.stop.wait(0.4)
        assert problem is not None
        raise problem

    def play(self, board: Board, move: Move) -> None:
        w, h = board.size
        if move.kind == "deal":
            x, y = board.slot(0)
            self.hands.click(x + w // 2, y + h // 2)
            return
        if move.source < 0:
            x, y = board.slot(1)
        else:
            x, y = board.lefts[move.source], board.tops[move.source][move.index]
        if move.kind == "foundation":
            to_x, to_y = board.slot(3 + move.target)
        else:
            column = board.tops[move.target]
            to_x, to_y = board.lefts[move.target], column[-1] + round(h * .15) if column else board.tableau
        grip = (w // 2, round(h * .08))
        self.hands.drag(x + grip[0], y + grip[1], to_x + grip[0], to_y + grip[1])

    def new_game(self) -> None:
        subprocess.run(["xdotool", "windowfocus", self.window], capture_output=True, timeout=5)
        self.hands.keys("ctrl+n")
        self.hands.stop.wait(1.0)


def describe(board: Board, move: Move) -> str:
    if move.kind == "deal":
        return "deal from the stock"
    card = board.waste if move.source < 0 else board.columns[move.source][move.index]
    if move.kind == "foundation":
        return f"{card} to the foundation"
    target = board.columns[move.target]
    return f"{card} onto {target[-1]}" if target else f"{card} to the empty column"


def play(session: "Session", hands: "Hands", task: str, games: int = 3) -> dict[str, int]:
    """Play until the game is won or stuck, or the step budget is used. When a game is stuck before 20 moves, a new one is
    dealt, up to `games` in total. Returns the counts."""
    reader = Reader(session)
    started, steps = time.time(), []
    session.show("control", task=task, detail="aisleriot · klondike · reading the cards", steps=steps, started=started)
    table = Table(hands, reader)
    session.update(window=list(table.area()))
    count = {"valid": 0, "rejected": 0, "deals": 0, "games": 1, "won": 0, "questions": 0}
    board, idle, rejected = table.settled(), 0, 0
    while count["valid"] + count["rejected"] < session.cfg["limits"]["control_steps"]:
        session.stop_token.check()
        if all(top and top.rank == 13 for top in board.foundations):
            count["won"] += 1
            break
        move = choose_move(board)
        if move is None or rejected >= 2:
            # Deal. The game is stuck after a full round without a move, or when dealing changes nothing.
            move = Move("deal", 0)
        steps.append({"text": describe(board, move), "done": False})
        session.update(steps=steps[-12:], detail=f"aisleriot · klondike · move {count['valid'] + 1}")
        table.play(board, move)
        after = table.settled(board) if move.kind == "deal" else table.settled(expected(board, move), board)
        steps[-1]["done"] = True
        if move.kind == "deal":
            count["deals"] += 1
            idle += 1
            if after == board or idle > 50:
                if count["games"] >= games or count["valid"] >= 20:
                    break
                count["games"] += 1
                idle = 0
                table.new_game()
                after = table.settled()
            rejected = 0
        elif shows(board, move, after):
            count["valid"] += 1
            idle = rejected = 0
        else:
            count["rejected"] += 1
            rejected += 1
            steps[-1]["text"] += " (not accepted)"
            session.log.warning("solitaire: %s failed. before %s after %s", move, board, after)
        board = after
    count["questions"] = reader.questions
    session.update(steps=steps[-12:], detail=f"aisleriot · klondike · {count['valid']} moves")
    return count
