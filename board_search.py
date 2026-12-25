"""Search the screenshot's known cards with the actual seven-slot rule."""

from collections import Counter
from dataclasses import dataclass
from heapq import nlargest


@dataclass(frozen=True)
class Decision:
    index: int | None
    mode: str
    route: tuple[int, ...] = ()
    clear_in: int | None = None


def _indices(bits):
    while bits:
        bit = bits & -bits
        yield bit.bit_length() - 1
        bits ^= bit


class Search:
    def __init__(self, view, scores=(), reveals=()):
        self.cards = view.cards
        self.full = (1 << len(self.cards)) - 1
        self.tray = tuple(sorted(view.tray))
        self.parent_masks = tuple(sum(1 << p for p in set(c.parents)) for c in self.cards)
        self.unlocks = [0] * len(self.cards)
        for index, mask in enumerate(self.parent_masks):
            for parent in _indices(mask):
                self.unlocks[parent] |= 1 << index
        self.faces = tuple(c.face for c in self.cards)
        self.face_masks = {}
        for index, face in enumerate(self.faces):
            self.face_masks[face] = self.face_masks.get(face, 0) | (1 << index)
        self.tray_ranks = {}
        self.needed_masks = {}
        self.no_clear = set()
        margin = (view.pitch or 81) * .23 if reveals else 0
        self.blind_pressure = []
        for card in self.cards:
            depth = max((count for x, y, count in reveals
                         if abs(card.x - x) < margin and abs(card.y - y) < margin), default=0)
            stack = max((getattr(card, 'stack', None) or {}).get('remaining', 1),
                        (getattr(card, 'rim', None) or {}).get('count', 1))
            measured = .8 + min(8, stack) * .16 if card.blind else 0
            repeated = .9 + min(depth, 5) * .24 if depth and not card.parents else 0
            self.blind_pressure.append(max(measured, repeated))
        self.preference = tuple(
            scores[i] if i < len(scores) and scores[i] is not None else float('-inf')
            for i in range(len(self.cards))
        )
        self.ready = sum(1 << i for i, mask in enumerate(self.parent_masks) if not mask)

    def advance(self, removed, ready, tray, index):
        bit = 1 << index
        removed |= bit
        ready ^= bit
        for child in _indices(self.unlocks[index] & ~removed):
            if not self.parent_masks[child] & ~removed:
                ready |= 1 << child
        face = self.faces[index]
        if tray.count(face) == 2:
            return removed, ready, tuple(f for f in tray if f != face)
        return removed, ready, tuple(sorted((*tray, face)))

    def legal(self, ready, tray):
        return [i for i in _indices(ready)
                if len(tray) < 6 or tray.count(self.faces[i]) == 2]

    def closed(self):
        totals = Counter((*self.tray, *self.faces))
        return (not any(c.blind or c.marked or c.face == 17 for c in self.cards)
                and 17 not in self.tray and all(n % 3 == 0 for n in totals.values()))

    def visible_clear(self, legal):
        """Clear a currently exposed set, opening the most useful covers first."""
        room = 7-len(self.tray)
        def benefit(i):
            direct = sum(self.parent_masks[j] == 1 << i for j in _indices(self.unlocks[i]))
            return (self.blind_pressure[i] + direct + .2*self.unlocks[i].bit_count(),
                    self.preference[i], -i)

        best = route = None
        for face, mask in self.face_masks.items():
            need = 3-self.tray.count(face)
            available = self.ready & mask
            if need > room or available.bit_count() < need:
                continue
            group = tuple(sorted(_indices(available), key=benefit, reverse=True)[:need])
            if group[0] not in legal:
                continue
            key = (-need, sum(benefit(i)[0] for i in group), benefit(group[0]))
            if best is None or key > best:
                best, route = key, group
        return route

    def exact(self, limit=24000):
        """Return a witness on the observed graph, with a cap on failed states."""
        seen = set()

        def visit(removed, ready, tray):
            if removed == self.full:
                return () if not tray else None
            if removed in seen or len(seen) >= limit:
                return None
            seen.add(removed)
            for index in sorted(self.legal(ready, tray), key=lambda i: (
                tray.count(self.faces[i]), self.unlocks[i].bit_count(), self.preference[i]
            ), reverse=True):
                child = visit(*self.advance(removed, ready, tray, index))
                if child is not None:
                    return (index, *child)
            return None

        return visit(0, self.ready, self.tray)

    def exits(self):
        """Find an observed path to the next triple for each viable first pick."""
        def first_clear(removed, ready, tray, room):
            legal = self.legal(ready, tray)
            triples = [i for i in legal if tray.count(self.faces[i]) == 2]
            open_triples = [i for i in triples if self.ready & (1 << i)]
            if open_triples:
                return (open_triples[0],)
            best = (triples[0],) if triples else None
            if room <= 1:
                return best
            for i in legal:
                if i in triples:
                    continue
                tail = first_clear(*self.advance(removed, ready, tray, i), room - 1)
                if tail is not None:
                    path = (i, *tail)
                    if best is None or self.exit_rank(path) < self.exit_rank(best):
                        best = path
                    if self.exit_rank(best) == (0, 2):
                        break
            return best

        room = 7 - len(self.tray)
        routes = {}
        for i in self.legal(self.ready, self.tray):
            state = self.advance(0, self.ready, self.tray, i)
            if len(state[2]) < len(self.tray):
                routes[i] = (i,)
            elif room > 1:
                tail = first_clear(*state, room - 1)
                if tail is not None:
                    routes[i] = (i, *tail)
        return routes

    def exit_rank(self, route):
        covered = sum(not self.ready & (1 << i) for i in route)
        return covered, len(route)

    def rank(self, ready, tray, depth, revealed, pressure):
        key = ready, tray
        if key not in self.tray_ranks:
            # Many distinct boards have the same (sorted) tray. Cache the
            # feasible face requirements independently of the exposed mask.
            if tray not in self.needed_masks:
                room = 7 - len(tray)
                self.needed_masks[tray] = tuple(
                    (mask, need) for face,mask in self.face_masks.items()
                    if (need := 3 - tray.count(face)) <= room
                )
            quick = paired = 0
            for mask,needed in self.needed_masks[tray]:
                if (ready & mask).bit_count() >= needed:
                    quick += needed
                    paired += 3 - needed
            danger = (0, 0, 0, 0, 1, 3, 7)[len(tray)] if not quick else 0
            if not quick:
                self.no_clear.add(key)
            self.tray_ranks[key] = min(quick, 9) * .23 + paired * .32 - danger
        clears = (len(self.tray) + depth - len(tray)) // 3
        return (clears * 4 + depth * .85 - len(tray) * .85 + self.tray_ranks[key]
                + revealed * .58 - pressure)

    def beam(self, roots, width=64, horizon=9):
        states = [(0, self.ready, self.tray, (), 0, 0)]
        # The removed set determines the tray and the available moves. Keep
        # the lowest-risk route to each position so equivalent pick orders
        # cannot fill the beam and crowd out genuinely different positions.
        best = None
        for depth in range(1, min(horizon, len(self.cards)) + 1):
            candidates = {}
            for removed, ready, tray, path, revealed, pressure in states:
                for i in self.legal(ready, tray) if path else roots:
                    mask, after, hand = self.advance(removed, ready, tray, i)
                    route = (*path, i)
                    # A hidden face can be anything. A visible unlock carries
                    # much more information than a measured stack edge.
                    reveal = revealed + (after & ~ready).bit_count() + .15*self.blind_pressure[i]
                    risk = pressure + (0, 0, 0, 0, .12, .38, .92)[len(hand)]
                    # Charge a route every time it relies on a partially
                    # visible card to escape. A later clear must not erase
                    # the risk at an earlier tight position.
                    value = self.rank(after, hand, depth, reveal, risk)
                    if len(hand) >= 4 and (after,hand) in self.no_clear:
                        extra = (0, 0, 0, 0, .55, 1.3, 2.6)[len(hand)]
                        risk += extra
                        value -= extra
                    # Reveal a stack while there is room to react. A beam that
                    # only rewards its final state can postpone the same useful
                    # stack move at every receding-horizon decision.
                    if len(self.tray) < 4:
                        value += .15*self.blind_pressure[route[0]]
                    priority = (value, self.preference[route[0]], -route[0])
                    if mask in candidates and candidates[mask][0] >= priority:
                        continue
                    candidates[mask] = priority, (mask, after, hand, route, reveal, risk)
                    if best is None or priority > best[0]:
                        best = priority, route
            if not candidates:
                break
            states = [state for _, state in nlargest(width, candidates.values())]
        return best[1] if best else ()


def revival_pick(view):
    """Rank an unavoidable overflow by the clear options after a transfer."""
    assert len(view.tray) == 6
    tops = [i for i,c in enumerate(view.cards) if not c.parents]
    assert all(view.tray.count(view.cards[i].face) < 2 for i in tops)
    def recovery(i):
        card = view.cards[i]
        row = list(view.tray)
        row.insert(row.index(card.face)+1 if card.face in row else len(row), card.face)
        held = Counter(row[3:])
        # The three moved tiles may cover an old reserve. Only count
        # freestanding tops and the newly moved tiles as reliable.
        open_faces = Counter(row[:3])
        open_faces.update(view.cards[j].face for j in tops
                          if j != i and not view.cards[j].reserve)
        clear = [3-held[f] for f,n in open_faces.items() if n+held[f] >= 3]
        exposed = [c.face for c in view.cards if c.parents == (i,)]
        inferred = sum(held[f]+open_faces[f] >= 2 for f in exposed)
        return (bool(clear), -min(clear,default=4), len(clear), inferred,
                len(exposed), card.blind, not card.reserve)
    return max(tops,key=recovery)


def choose(view, scores=(), upstream=None, special=False, *, reveals=()):
    if len(view.tray) >= 7 or any(n >= 3 for n in Counter(view.tray).values()):
        return Decision(None, 'wait-for-tray')
    search = Search(view, scores, reveals)
    legal = search.legal(search.ready, search.tray)
    if not legal:
        return Decision(None, 'no-safe-pick')
    if special and len(view.tray) < 4 and upstream in legal:
        return Decision(upstream, 'special-rule', (upstream,))
    if not special and len(view.cards) <= 25 and search.closed():
        exact = search.exact()
        if exact:
            return Decision(exact[0], 'exact-observed', exact)
    if not special and (direct := search.visible_clear(legal)):
        return Decision(direct[0], 'visible-clear', direct, len(direct))
    routes = search.exits() if len(view.tray) >= 4 else {}
    if routes:
        # Hidden icons and their overlaps are less certain than current tops.
        # Use the least-dependent clear, then prefer getting slots back sooner.
        exits = {i: search.exit_rank(route) for i, route in routes.items()}
        best = min(exits.values())
        mode = 'covered-clear' if best[0] else 'known-clear'
        roots = [i for i, quality in exits.items() if quality[0] == best[0]
                 and (len(view.tray) == 4 and not special or quality[1] == best[1])]
        if special:
            index = upstream if upstream in roots else max(roots, key=search.preference.__getitem__)
            return Decision(index, mode, routes[index], len(routes[index]))
        route = search.beam(roots)
        return Decision(route[0], mode, route, len(routes[route[0]]))
    if len(view.tray) >= 5:
        # With one usable slot, only a blind or known reveal can plausibly
        # create a matching seventh tile. Spend an item first if one exists.
        def reveal_value(i):
            _, ready, tray = search.advance(0, search.ready, search.tray, i)
            unlocked = ready & ~search.ready
            matching = sum(tray.count(search.faces[j]) for j in _indices(unlocked))
            pairs = sum(count == 2 for count in Counter(tray).values())
            return (bool(search.blind_pressure[i]), pairs, matching,
                    unlocked.bit_count() + search.blind_pressure[i], search.preference[i])

        index = max(legal, key=reveal_value)
        return Decision(index, 'speculative', (index,))
    route = search.beam(legal)
    return Decision(route[0], 'beam', route)
