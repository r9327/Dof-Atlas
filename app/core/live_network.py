"""What the running network says to the other modules, which never import it.

Startup joins the two sides: the network publishes itself and the ends of quest it
confirmed; whoever follows them registers here.
"""
from __future__ import annotations

from collections.abc import Callable, Collection
from typing import Any, Protocol

ConfirmedQuests = Callable[[str, Collection[int], Any], bool]


class LiveNetwork(Protocol):
    statusChanged: Any
    last_status: Any

    def request_verified_runtime(self) -> bool: ...


_network: LiveNetwork | None = None
_follower: ConfirmedQuests | None = None


def publish_network(network: LiveNetwork | None) -> None:
    global _network
    _network = network


def live_network() -> LiveNetwork | None:
    """The network already running, if any: asking never starts it."""
    return _network


def follow_confirmed_quests(follower: ConfirmedQuests | None) -> None:
    global _follower
    _follower = follower


def quests_confirmed(character_key: str, quest_ids: Collection[int], quest_progress: Any) -> bool:
    """These quests, just saved, are finished in the game; true when the follower saved something."""
    return bool(quest_ids) and _follower is not None and _follower(character_key, quest_ids, quest_progress)


__all__ = ["LiveNetwork", "follow_confirmed_quests", "live_network", "publish_network", "quests_confirmed"]
