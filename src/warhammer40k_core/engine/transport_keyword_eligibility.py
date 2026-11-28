from collections.abc import Callable


def transport_keywords_allow(
    *,
    has_keyword: Callable[[str], bool],
    has_faction_keyword: Callable[[str], bool],
    allowed_keywords: tuple[str, ...],
    required_keywords: tuple[str, ...],
    excluded_keywords: tuple[str, ...],
) -> bool:
    return (
        all(has_keyword(keyword) or has_faction_keyword(keyword) for keyword in required_keywords)
        and (not allowed_keywords or any(has_keyword(keyword) for keyword in allowed_keywords))
        and not any(has_keyword(keyword) for keyword in excluded_keywords)
    )
