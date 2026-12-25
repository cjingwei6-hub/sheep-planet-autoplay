"""Replay anonymized observations, on any OS, with only Python 3.10+."""
import argparse
import json
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

from board_search import Search, choose


def cases():
    path = Path(__file__).parent / "examples" / "boards.json"
    for row in json.loads(path.read_text(encoding="utf8")):
        cards = []
        for item in row["cards"]:
            fields = dict(reserve=False, blind=False, marked=False, parents=())
            fields.update(item)
            fields["parents"] = tuple(fields["parents"])
            cards.append(SimpleNamespace(**fields))
        yield row["case"], SimpleNamespace(cards=tuple(cards), tray=tuple(row["tray"]),
                                           pitch=row["pitch"])


def verify(view, decision):
    """Check every edge of the proposed route against the observed graph."""
    graph = Search(view)
    state = (0, graph.ready, graph.tray)
    if not decision.route or decision.index != decision.route[0]:
        raise ValueError("Missing or inconsistent first move")
    for move in decision.route:
        if move not in graph.legal(state[1], state[2]):
            raise ValueError(f"Illegal move {move} at {state}")
        state = graph.advance(*state, move)
    if decision.mode == 'exact-observed' and state != (graph.full, 0, ()):
        raise ValueError("Incomplete exact solution")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=[name for name, _ in cases()])
    args = parser.parse_args()
    for name, view in cases():
        if args.case and name != args.case:
            continue
        start = perf_counter()
        action = choose(view)
        elapsed = (perf_counter() - start)*1000
        verify(view, action)
        card = view.cards[action.index]
        print(f"{name} tray={view.tray} face={card.face} canvas=({card.x},{card.y}) "
              f"mode={action.mode} route={action.route} search_ms={elapsed:.2f}")


if __name__ == "__main__":
    main()
