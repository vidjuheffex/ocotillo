EXPECTED = 333383335000
NUMBERS = list(range(1, 10001))


def run():
    squares = list(map(lambda x: x * x, NUMBERS))
    total = 0
    for x in squares:
        total += x
    return total
