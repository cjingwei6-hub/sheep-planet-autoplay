"""Compare the same solvable positions, without any capture or input."""
import argparse
from collections import Counter
from dataclasses import dataclass
from random import Random
from time import perf_counter
from types import SimpleNamespace

from board_search import choose
from baseline_dec24 import Search, choose as baseline


@dataclass(frozen=True)
class Card:
    face: int
    parents: tuple = ()
    blind: bool = False
    marked: bool = False


def play(cards, glimpses, picker):
    remaining = set(range(len(cards)))
    tray = Counter()
    high = 0
    start = perf_counter()
    while remaining:
        ready = {i for i in remaining if not remaining.intersection(cards[i].parents)}
        visible = sorted(ready | {i for i in remaining if i in glimpses
                         and set(cards[i].parents).intersection(remaining) <= ready})
        slots = {i: j for j, i in enumerate(visible)}
        observed = []
        for i in visible:
            children = [j for j in remaining if i in cards[j].parents]
            face = cards[i].face if i in ready else glimpses[i]
            blockers = tuple(slots[j] for j in cards[i].parents if j in remaining)
            observed.append(Card(face, blockers, i in ready and any(j not in slots for j in children)))
        result = picker(SimpleNamespace(tray=tuple(tray.elements()), cards=tuple(observed)))
        if result.index is None:
            break
        card = visible[result.index]
        assert card in ready
        face = cards[card].face
        tray[face] += 1
        if tray[face] == 3:
            del tray[face]
        elif tray.total() == 7:
            break
        high = max(high, tray.total())
        remaining.remove(card)
    return len(remaining), high, perf_counter() - start


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--offset", type=int, default=0, help="shift all seeds for validation")
offset = parser.parse_args().offset

for seed, kinds in ((25731,7),(25732,8),(25733,9),(25734,8)):
    seed += offset
    random = Random(seed)
    results = {"previous": [], "updated": []}
    for _ in range(350):
        faces = list(range(1, kinds + 1)) * 3
        random.shuffle(faces)
        cards = tuple(Card(f, tuple(j for j in range(max(0, i - 9), i) if random.random() < .21))
                      for i, f in enumerate(faces))
        if not Search(SimpleNamespace(tray=(), cards=cards)).exact():
            continue
        glimpses = {i: (random.randint(1, kinds) if random.random() < .10 else c.face)
                    for i, c in enumerate(cards) if c.parents and random.random() < .68}
        for name, picker in (("previous", baseline), ("updated", choose)):
            results[name].append(play(cards, glimpses, picker))
        if len(results["previous"]) == 80:
            break
    for name, rows in results.items():
        print(seed, name, "solved", sum(r[0] == 0 for r in rows), "/", len(rows),
              "remaining", round(sum(r[0] for r in rows) / len(rows), 2),
              "peak", round(sum(r[1] for r in rows) / len(rows), 2),
              "seconds", round(sum(r[2] for r in rows), 2), flush=True)

for seed, columns in ((25741,7),(25742,8)):
    seed += offset
    rng=Random(seed)
    results={'previous':[],'updated':[]}
    for trial in range(300):
        bag=list(range(1,10))*3
        rng.shuffle(bag)
        cards=tuple(Card(face, () if j<columns else (j-columns,)) for j,face in enumerate(bag))
        if not Search(SimpleNamespace(tray=(),cards=cards)).exact():
            continue
        for name,picker in [('previous',baseline), ('updated',choose)]:
            results[name].append(play(cards,{},picker))
        if len(results['previous'])==60:break
    for name, rows in results.items():
        print(seed,name,'stacks solved',sum(r[0]==0 for r in rows),'/',len(rows),'remaining',round(sum(r[0] for r in rows)/len(rows),2),'peak',round(sum(r[1] for r in rows)/len(rows),2),'seconds',round(sum(r[2] for r in rows),2),flush=True)
