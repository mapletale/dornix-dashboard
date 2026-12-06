def families(*a, **k):
    return ("DejaVu Sans", "DejaVu Sans Mono")


class Font:
    def __init__(self, *a, **k):
        pass

    def measure(self, t):
        return 7 * len(t)

    def metrics(self, *a):
        return 14
