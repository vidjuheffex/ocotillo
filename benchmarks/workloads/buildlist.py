EXPECTED = 1600


def range_list(start, stop):
    items = []
    while start != stop:
        items.append(start)
        start += 1
    return items


def run():
    total = 0
    for i in range(40):
        items = range_list(i, i + 500)
        total += items[0] + items[1]
    return total
