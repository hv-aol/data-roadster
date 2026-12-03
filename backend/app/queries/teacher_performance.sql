SELECT
    teacher_code,
    MAX(teacher_name) AS teacher_name,
    MAX(REPLACE(COALESCE(employment_type, ''), ' ', '')) AS employment_type,
    MAX(teacher_status) AS teacher_status,
    MAX(desk_name) AS primary_desk,
    MAX(apex_name) AS apex_name,
    COUNT(DISTINCT global_event_id) AS courses_taught,
    COALESCE(SUM(participants_attended), 0) AS total_participants_attended,
    ROUND(AVG(participants_attended)::numeric, 1) AS avg_participants_per_course,
    MIN(event_start_date) AS first_event_date,
    MAX(event_start_date) AS latest_event_date
FROM v_llm_secure_teacher_performance
WHERE COALESCE(event_status, 'Not Cancelled') != 'Cancelled'
  AND {{WHERE_CLAUSE}}
GROUP BY teacher_code
ORDER BY total_participants_attended DESC, courses_taught DESC, teacher_code ASC
