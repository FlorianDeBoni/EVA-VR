from collections.abc import Iterable, Iterator
from itertools import chain


def prime[T](items: Iterable[T]) -> Iterator[T]:
    """Pull the first item of `items` now and return an iterator over all of them.

    A generator runs nothing until it is iterated. Priming it makes the work that precedes the
    first item (validation, connecting to OpenAI, loading a session...) raise here, so a route
    can still answer with a proper HTTP error before it starts streaming a response.
    """
    iterator = iter(items)
    try:
        first = next(iterator)
    except StopIteration:
        return iter(())
    return chain([first], iterator)
