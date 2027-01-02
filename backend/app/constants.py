from __future__ import annotations

CHILD_TEEN_DESK_ID = 1
HP_DESK_ID = 22
DESK_27_ID = 27

IP_GENERAL_COURSE_IDS: tuple[str, ...] = ("900", "903")
IP_VACATION_COURSE_IDS: tuple[str, ...] = ("913", "914")
IP_2_COURSE_IDS: tuple[str, ...] = ("925",)
IP_COMBINED_COURSE_IDS: tuple[str, ...] = IP_GENERAL_COURSE_IDS + IP_VACATION_COURSE_IDS
IP_ALL_COURSE_IDS: tuple[str, ...] = IP_COMBINED_COURSE_IDS + IP_2_COURSE_IDS


def sql_string_list(values: tuple[str, ...] | list[str]) -> str:
    """Format static internal string constants as a SQL IN-list."""
    return ", ".join(f"'{v}'" for v in values)
