WITH taught_pairs AS (
    SELECT DISTINCT
        m.global_teacher_id,
        m.course_type_id,
        m.desk_id
    FROM mv_teacher_course_last_taught m
    WHERE {{MV_DESK_FILTER}}
      AND m.course_type_id IN ({{SELECTED_COURSE_IDS}})
      AND m.last_taught_date >= :date_from
      AND m.last_taught_date <= :date_to
),
eligibility AS (
    SELECT
        e.global_teacher_id,
        e.course_type_id,
        e.course_name,
        CASE WHEN tp.global_teacher_id IS NOT NULL THEN 1 ELSE 0 END AS taught_in_window
    FROM mv_teacher_eligibility e
    LEFT JOIN taught_pairs tp
      ON e.global_teacher_id = tp.global_teacher_id
     AND e.course_type_id = tp.course_type_id
     AND e.desk_id = tp.desk_id
    WHERE {{WHERE_CLAUSE}}
)
SELECT
    course_type_id,
    course_name,
    COUNT(DISTINCT global_teacher_id) AS eligible_teachers,
    COUNT(DISTINCT CASE WHEN taught_in_window = 0 THEN global_teacher_id END) AS not_taught_count,
    COUNT(DISTINCT CASE WHEN taught_in_window = 1 THEN global_teacher_id END) AS taught_count,
    ROUND(
        (
            COUNT(DISTINCT CASE WHEN taught_in_window = 0 THEN global_teacher_id END)::numeric * 100.0
            / NULLIF(COUNT(DISTINCT global_teacher_id), 0)
        ),
        1
    ) AS inactive_pct
FROM eligibility
GROUP BY course_type_id, course_name
ORDER BY not_taught_count DESC, eligible_teachers DESC
