"""A small seeded random generator (mulberry32).

The same algorithm lives in ui/retention/retention.js (class Rng), so one seed lays a scene out
the same way in the Python render and in the JS preview."""

M32 = 0xFFFFFFFF


class Rng:
    def __init__(self, seed):
        self.s = int(seed) & M32

    def random(self):
        """A float in [0, 1)."""
        self.s = (self.s + 0x6D2B79F5) & M32
        t = self.s
        t = ((t ^ (t >> 15)) * (t | 1)) & M32
        t ^= (t + (((t ^ (t >> 7)) * (t | 61)) & M32)) & M32
        return ((t ^ (t >> 14)) & M32) / 4294967296.0

    def uniform(self, a, b):
        return a + (b - a) * self.random()

    def randint(self, a, b):
        """An int in [a, b], both ends included."""
        return a + int(self.random() * (b - a + 1))

    def sign(self):
        return 1 if self.random() < 0.5 else -1

    def choice(self, seq):
        return seq[int(self.random() * len(seq))]

    def shuffle(self, seq):
        for i in range(len(seq) - 1, 0, -1):
            j = int(self.random() * (i + 1))
            seq[i], seq[j] = seq[j], seq[i]
        return seq
