def parse_page_spec(raw_value: str, max_page: int) -> list[int]:
    if not raw_value or not raw_value.strip():
        raise ValueError("Enter page numbers like 1, 3, 5-7.")

    pages: set[int] = set()
    for part in raw_value.split(","):
        token = part.strip()
        if not token:
            continue
        if "-" in token:
            start_text, end_text = [item.strip() for item in token.split("-", 1)]
            start = int(start_text)
            end = int(end_text)
            if start > end:
                raise ValueError(f"Invalid range '{token}'. Use the smaller page number first.")
            pages.update(range(start, end + 1))
        else:
            pages.add(int(token))

    if not pages:
        raise ValueError("No valid pages were detected.")

    ordered = sorted(pages)
    if ordered[0] < 1 or ordered[-1] > max_page:
        raise ValueError(f"Pages must stay between 1 and {max_page}.")
    return ordered


def parse_range_groups(raw_value: str, max_page: int) -> list[list[int]]:
    if not raw_value or not raw_value.strip():
        raise ValueError("Enter one or more ranges like 1-3, 4-7.")

    groups: list[list[int]] = []
    for part in raw_value.split(","):
        token = part.strip()
        if not token:
            continue
        if "-" in token:
            start_text, end_text = [item.strip() for item in token.split("-", 1)]
            start = int(start_text)
            end = int(end_text)
            if start > end:
                raise ValueError(f"Invalid range '{token}'. Use the smaller page number first.")
            group = list(range(start, end + 1))
        else:
            number = int(token)
            group = [number]

        if group[0] < 1 or group[-1] > max_page:
            raise ValueError(f"Ranges must stay between 1 and {max_page}.")
        groups.append(group)

    if not groups:
        raise ValueError("No custom ranges were detected.")
    return groups


def parse_positive_float(value):
    if value in (None, "", 0):
        return None

    parsed = float(value)
    if parsed <= 0:
        raise ValueError("Target size must be greater than zero.")
    return parsed
