"""A stdin/stdout entry point for offline replay of an admitted evidence packet."""

import sys

from .blind import DecisionStore, arbitrate

if __name__ == "__main__":
    print(
        arbitrate(
            DecisionStore.model_validate_json(sys.stdin.buffer.read())
        ).model_dump_json()
    )
