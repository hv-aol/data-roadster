SELECT
    teacher_code,
    teacher_name,
    teacher_apex,
    teacher_state,
    "full_time/part_time" AS employment_type,
    "active/inactive" AS teacher_status
FROM view_teacher
WHERE teacher_code IS NOT NULL
  AND (
    LOWER(COALESCE(teacher_name, '')) LIKE LOWER(:contains_q)
    OR LOWER(COALESCE(teacher_code, '')) LIKE LOWER(:contains_q)
  )
ORDER BY
    CASE
        WHEN LOWER(teacher_code) = LOWER(:exact_q) THEN 0
        WHEN LOWER(COALESCE(teacher_name, '')) LIKE LOWER(:prefix_q) THEN 1
        ELSE 2
    END,
    teacher_name ASC,
    teacher_code ASC
LIMIT :limit
