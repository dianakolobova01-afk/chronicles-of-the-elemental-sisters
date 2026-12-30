import random
from typing import Any

DEFAULT_RITUAL_POOL: list[dict[str, Any]] = [
    {"type": "xp", "weight": 35, "label": "+150 XP", "description": "Прибавка опыта за точный удар.", "art": "assets/rewards/01_sigrid_reward_xp.webp"},
    {"type": "ticket", "weight": 25, "label": "Билет", "description": "Дополнительная попытка ритуала.", "art": "assets/rewards/01_sigrid_reward_ticket.webp"},
    {"type": "whirl", "weight": 15, "label": "Вихрь стихии", "description": "×1.5 XP на 24 часа.", "art": "assets/rewards/01_sigrid_reward_whirl.webp"},
    {"type": "card", "weight": 12, "label": "Фрагмент карты", "description": "Шаг к открытию карты лидера.", "art": "assets/rewards/01_sigrid_reward_card.webp"},
    {"type": "chest", "weight": 8, "label": "Сундук", "description": "Бонусный XP и ресурсы порога.", "art": "assets/rewards/01_sigrid_reward_chest.webp"},
    {"type": "key", "weight": 5, "label": "Ключ Валькирии", "description": "Главный артефакт января.", "art": "assets/rewards/01_sigrid_reward_key.webp"},
]

REWARD_DELTAS: dict[str, dict[str, int]] = {
    "xp": {"xp": 150, "tickets": 0, "fragments": 0, "chests": 0, "whirls": 0, "key": 0},
    "ticket": {"xp": 0, "tickets": 1, "fragments": 0, "chests": 0, "whirls": 0, "key": 0},
    "whirl": {"xp": 0, "tickets": 0, "fragments": 0, "chests": 0, "whirls": 1, "key": 0},
    "card": {"xp": 0, "tickets": 0, "fragments": 1, "chests": 0, "whirls": 0, "key": 0},
    "chest": {"xp": 80, "tickets": 0, "fragments": 0, "chests": 1, "whirls": 0, "key": 0},
    "key": {"xp": 250, "tickets": 0, "fragments": 0, "chests": 0, "whirls": 0, "key": 1},
}


def normalize_pool(pool: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    if not pool:
        return [dict(item) for item in DEFAULT_RITUAL_POOL]
    valid = [dict(item) for item in pool if isinstance(item, dict) and max(0, int(item.get("weight", 0))) > 0]
    return valid or [dict(item) for item in DEFAULT_RITUAL_POOL]


def pick_weighted_reward(
    pool: list[dict[str, Any]] | None = None,
    *,
    rng: random.Random | None = None,
    already_has_key: bool = False,
) -> dict[str, Any]:
    items = normalize_pool(pool)
    if already_has_key:
        filtered = [item for item in items if item.get("type") != "key"]
        if filtered:
            items = filtered
    weights = [max(0, int(item.get("weight", 0))) for item in items]
    total = sum(weights)
    if total <= 0:
        return dict(items[0])
    random_source = rng or random
    roll = random_source.uniform(0, total)
    for item, weight in zip(items, weights):
        roll -= weight
        if roll <= 0:
            return dict(item)
    return dict(items[-1])


def deal_three_slots(
    picked_slot: int,
    pool: list[dict[str, Any]] | None = None,
    *,
    rng: random.Random | None = None,
    already_has_key: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if picked_slot not in (0, 1, 2):
        raise ValueError("picked_slot must be 0, 1, or 2")
    slots = [pick_weighted_reward(pool, rng=rng, already_has_key=already_has_key) for _ in range(3)]
    return slots, slots[picked_slot]


def get_reward_deltas(reward_type: str) -> dict[str, int]:
    return dict(REWARD_DELTAS.get(reward_type, REWARD_DELTAS["xp"]))
